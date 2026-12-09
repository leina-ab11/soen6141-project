#!/usr/bin/env python3
"""
Run LLM repair experiments over the benchmark, in Python and C#.

One runner, four configurations, the same oracle in both languages.

  baseline   one prompt, no help, 1 call            (the floor)
  context    the same window plus the failing test's source (family A)
  feedback   show the test failure, retry           (family B, 3 calls)
  sample     3 candidates, tests pick the winner    (family C, 3 calls)

Every technique gets 3 model calls. The baseline gets 1, because it is
the floor the techniques are measured against, not a competitor to them.

THREE OUTCOME TIERS are recorded for every run, not two:

  applied    the model's edit blocks parsed and applied to the files
  compiled   the project still builds            (C# only - see below)
  passed     the PR's tests pass and the suite stays green

Python has no compile tier. That asymmetry is the project's finding, so
the column exists for both languages and is simply blank for Python
rather than being collapsed away.

Outputs:
  data/results/results_python.csv     one row per (instance, model, technique, run)
  cache/          raw model responses, keyed by prompt hash - reruns are free
  patches/        every generated patch, for failure classification

Usage:
  python src/experiments/run_experiments.py --technique baseline --limit 2      # smoke test
  python src/experiments/run_experiments.py --technique baseline                # the floor
  python src/experiments/run_experiments.py --technique feedback --model phi-4
  python src/experiments/run_experiments.py --summary                           # report only
"""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


load_dotenv()

# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------

BENCHMARK = Path(str(ROOT / "data/screening/benchmark_frozen.csv"))          # preferred: post-screening
FALLBACK = [Path(str(ROOT / "data/validation/validated_python.csv")), Path(str(ROOT / "data/validation/validated_csharp_pass1.csv"))]

# Default results file follows --lang, so the two arms can never write to
# the same CSV. Override with --results.
RESULTS = Path(str(ROOT / "data/results/results_python.csv"))
CACHE_DIR = ROOT / "cache"
PATCH_DIR = Path(str(ROOT / "data/patches"))
LOGFILE = Path(str(ROOT / "logs/experiments.log"))

WORK_PY = ROOT / "work"                    # same clones the validators made
WORK_CS = ROOT / "work_csharp"

TEST_TIMEOUT = 300
INSTALL_TIMEOUT = 900
BUILD_TIMEOUT = 900

# The regression check runs the WHOLE test project, which on a large repo
# (NLog's unit suite is thousands of tests) takes far longer than the
# handful of targeted tests. Given its own budget, because sharing
# TEST_TIMEOUT made a slow suite indistinguishable from a broken patch.
SUITE_TIMEOUT = 900

MAX_FILE_CHARS = 20000                    # ~5k tokens, floor for a single file
TOTAL_SOURCE_CHARS = 44000                # ~11k tokens of source in total
MAX_TEST_OUTPUT = 3000
BUDGET = 3                                # model calls per technique

# Hard ceiling per instance. A three-attempt C# run that rebuilds and runs the
# full test project each time could otherwise eat hours on one instance and
# starve the rest of the night. Checked between attempts.
INSTANCE_BUDGET_MIN = 25

# The prompt is kept inside the smallest context window across the three
# models (Phi-4, 16K). Letting Llama use its 128K would make the comparison
# about context size rather than about the technique. This is enforced by the
# character budget above (MAX_FILE_CHARS and TOTAL_SOURCE_CHARS) rather than
# by a token guard: the largest prompt the study actually produced was 15,485
# tokens, so the budget held, but nothing here would stop a larger one.

MODELS = {
    "qwen-coder-32b": {"name": "qwen/qwen-2.5-coder-32b-instruct",
                       "price_in": 0.66, "price_out": 1.00},
    "llama-70b":      {"name": "meta-llama/llama-3.3-70b-instruct",
                       "price_in": 0.10, "price_out": 0.32},
    "phi-4":          {"name": "microsoft/phi-4",
                       "price_in": 0.07, "price_out": 0.14},
}

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# C# MSBuild properties, same reasons as in the validator:
# NuGetAudit queries a live advisory database (reproducibility),
# CollectCoverage crashes under .NET 10 and is irrelevant to correctness.
MSBUILD_PROPS = ["-p:NuGetAudit=false", "-p:CollectCoverage=false"]

TEST_ATTR_RE = re.compile(r"\[\s*(Fact|Theory|Test|TestCase|TestMethod)\b", re.I)
METHOD_RE = re.compile(r"\b(\w+)\s*\(")
TFM_ELEM_RE = re.compile(r"<TargetFrameworks?>([^<]+)</TargetFrameworks?>", re.I)
NET_TFM_RE = re.compile(r"^net(\d+)\.(\d+)$", re.I)
NOT_METHOD = {"if", "while", "for", "foreach", "switch", "catch",
              "using", "lock", "return", "new"}

BLOCK_RE = re.compile(
    r"<{5,9}\s*SEARCH\s*\n(.*?)\n={5,9}\s*\n(.*?)\n>{5,9}\s*REPLACE", re.DOTALL)


SYSTEM_PROMPT = """You are an expert developer fixing a bug in an open-source \
library. You are given a bug description, the relevant source, and the output \
of the failing test.

Reply with one or more edit blocks in exactly this format:

<<<<<<< SEARCH
(lines copied verbatim from the source)
=======
(the replacement lines)
>>>>>>> REPLACE

Rules:
- Copy the SEARCH lines VERBATIM from the source shown above, including
  indentation. Do not retype them from memory and do not reformat them.
- Keep SEARCH short: 2 to 6 lines is ideal. Long blocks are more likely
  to contain a transcription error and fail to apply.
- Choose lines that appear exactly once in the file.
- Do not modify test files.
- Do not explain. Output only edit blocks."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def log(msg):
    print(msg, flush=True)
    with LOGFILE.open("a", encoding="utf-8") as fh:
        fh.write(msg + "\n")


TIMEOUT_MARK = "TIMEOUT after "


def timed_out(out):
    """A timeout is not a test failure and must never be scored as one."""
    return (out or "").startswith(TIMEOUT_MARK)


def run(cmd, cwd=None, timeout=120):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, f"{TIMEOUT_MARK}{timeout}s"
    except FileNotFoundError as e:
        return -1, f"COMMAND NOT FOUND: {e}"


def venv_python(venv):
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def repo_dirs(lang, repo):
    name = repo.replace("/", "__")
    base = WORK_CS if lang == "csharp" else WORK_PY
    return base / name, base / f"{name}__venv"


def git_reset(path, ref, keep_build=False):
    run(["git", "checkout", "--", "."], cwd=path, timeout=120)
    clean = ["git", "clean", "-fdq"]
    if keep_build:
        clean += ["-e", "obj/", "-e", "bin/"]
    run(clean, cwd=path, timeout=180)
    code, out = run(["git", "checkout", "--force", ref], cwd=path, timeout=180)
    return code == 0, out


def split_list(s):
    return [x.strip() for x in (s or "").split(";") if x.strip()]


# --------------------------------------------------------------------------
# model calls (cached)
# --------------------------------------------------------------------------

def call_model(model_id, messages, run_index, temperature):
    cfg = MODELS[model_id]
    CACHE_DIR.mkdir(exist_ok=True)
    h = hashlib.sha256()
    h.update(cfg["name"].encode())
    h.update(json.dumps(messages, sort_keys=True).encode())
    h.update(f"{run_index}|{temperature}".encode())
    cache_file = CACHE_DIR / f"{h.hexdigest()[:32]}.json"

    if cache_file.exists():
        d = json.loads(cache_file.read_text(encoding="utf-8"))
        d["cached"] = True
        return d

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY not set (check .env, no spaces around =)")

    # Retry transient failures with backoff. An unattended overnight run must
    # survive a 429 or a 502 - without this, one rate-limit reply ends the night.
    started = time.time()
    body = None
    last = ""
    for attempt in range(6):
        try:
            r = requests.post(
                OPENROUTER_URL,
                headers={"Authorization": f"Bearer {key}"},
                json={"model": cfg["name"], "messages": messages,
                      "temperature": temperature, "max_tokens": 2048},
                timeout=300)
            if r.status_code == 429 or r.status_code >= 500:
                last = f"HTTP {r.status_code}"
            elif r.status_code == 401:
                raise SystemExit("401 from OpenRouter - check OPENROUTER_API_KEY "
                                 "in .env (no spaces around =)")
            elif r.status_code >= 400:
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                log(f"    API {last} - not retrying")
                break
            else:
                candidate = r.json()
                # OpenRouter can return an error object with a 200 status.
                if candidate.get("choices"):
                    body = candidate
                    break
                last = f"no choices: {str(candidate)[:200]}"
        except requests.RequestException as e:
            last = f"{type(e).__name__}: {e}"

        if attempt < 5:
            wait = min(90, 5 * 2 ** attempt)
            log(f"    API {last} - retry {attempt + 1}/5 in {wait}s")
            time.sleep(wait)

    if body is None:
        raise RuntimeError(f"model call failed after retries ({last})")

    usage = body.get("usage", {}) or {}
    tin = usage.get("prompt_tokens", 0)
    tout = usage.get("completion_tokens", 0)
    d = {
        "text": body["choices"][0]["message"]["content"],
        "tokens_in": tin, "tokens_out": tout,
        "seconds": round(time.time() - started, 2),
        "cost_usd": round(tin / 1e6 * cfg["price_in"] + tout / 1e6 * cfg["price_out"], 6),
        "price_in": cfg["price_in"], "price_out": cfg["price_out"],
        "model": cfg["name"], "cached": False,
    }
    cache_file.write_text(json.dumps(d, indent=2), encoding="utf-8")
    return d


# --------------------------------------------------------------------------
# prompts
# --------------------------------------------------------------------------

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+")
DECL_RE = {
    "python": re.compile(r"^(\s*)(?:@|def\s|class\s|async\s+def\s)"),
    "csharp": re.compile(r"^(\s*)(?:\[|public\s|private\s|internal\s|protected\s|class\s|struct\s)"),
}


def changed_lines(repo_path, merge, path):
    """
    Line ranges in the PRE-FIX file that the developer's patch touched.

    Read straight from git, so no network call and no guessing. This is
    the perfect-fault-localisation assumption: the model is told WHERE
    the bug is and only has to work out WHAT is wrong with it. It is the
    standard convention in Defects4J-era repair work and it is disclosed
    as an assumption, not hidden.
    """
    code, out = run(["git", "diff", "-U0", f"{merge}~1", merge, "--", path],
                    cwd=repo_path, timeout=120)
    if code != 0:
        return []
    spans = []
    for line in out.splitlines():
        m = HUNK_RE.match(line)
        if m:
            a, b = int(m.group(1)), int(m.group(2) or 1)
            spans.append((a, a + max(b, 1)))
    return spans


def localize(content, spans, lang, pad=70):
    """
    Cut windows around the changed regions, each grown out to the enclosing
    declaration. A fix often touches two distant places in one file, so this
    emits one window per cluster rather than one span covering both.

    Returns (excerpt, whole_file_was_sent).
    """
    lines = content.splitlines(keepends=True)
    if not spans or len(content) <= MAX_FILE_CHARS:
        return content, len(content) <= MAX_FILE_CHARS

    decl = DECL_RE.get(lang, DECL_RE["python"])

    def grow(a, b):
        lo = max(0, a - 1 - pad)
        hi = min(len(lines), b + pad)
        for i in range(lo, max(-1, lo - 250), -1):          # up to its declaration
            if i < len(lines) and decl.match(lines[i]):
                lo = i
                break
        base = len(lines[lo]) - len(lines[lo].lstrip()) if lo < len(lines) else 0
        for i in range(hi, min(len(lines), hi + 250)):      # down to the next one
            m = decl.match(lines[i])
            if m and len(m.group(1)) <= base:
                hi = i
                break
        return lo, hi

    windows = sorted(grow(a, b) for a, b in spans)

    merged = []
    for lo, hi in windows:
        if merged and lo <= merged[-1][1] + 10:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])

    # if the windows add up to more than the file, just send the file
    total = sum(sum(len(x) for x in lines[lo:hi]) for lo, hi in merged)
    if total >= len(content):
        return content, True

    out, prev = [], 0
    for lo, hi in merged:
        out.append(f"# ... lines {prev + 1}-{lo} omitted ...\n" if lo > prev else "")
        out.append("".join(lines[lo:hi]))
        prev = hi
    if prev < len(lines):
        out.append(f"# ... lines {prev + 1}-{len(lines)} omitted ...\n")

    excerpt = "".join(out)
    if len(excerpt) > TOTAL_SOURCE_CHARS:
        excerpt = excerpt[:TOTAL_SOURCE_CHARS] + "\n# ... cut ...\n"
    return excerpt, False


def build_prompt(inst, views, test_output, technique, ablate="none", extra=None):
    parts = [f"Repository: {inst['repo']}  ({inst['lang']})",
             f"Bug description: {inst['title']}", ""]
    # The linked issue is included; the pull request body is NOT.
    #
    # An issue is written by the reporter before any fix exists, so it can
    # only describe symptoms. A PR body is written by the person who just
    # wrote the fix and routinely describes it - an audit of these 53
    # instances found bodies naming the exact method added ("I added a
    # private _default_map_has utility method"), the exact function to call
    # ("the fix uses get_help_option_names()"), and the exact approach
    # ("lazily resolving the default value at the time of use").
    #
    # Including those would leak the answer on roughly a quarter of the
    # benchmark and inflate every success rate. Excluded by rule rather
    # than case by case, so the criterion is reproducible.
    issue = (inst.get("issue_title") or "").strip()
    if issue:
        closes = (inst.get("closes_issue") or "").strip()
        parts += [f"Linked issue{f' #{closes}' if closes else ''}: {issue}", ""]
    parts.append("The code containing the bug. Where a file is long you are "
                 "shown the region the bug is in, not the whole file:")
    localized = False
    for path, (excerpt, whole) in views.items():
        if not whole:
            localized = True
        parts.append(f"\n--- {path} ---\n{excerpt}")

    # Family A: the same window, plus the source of the test that is failing.
    if technique == "context" and extra:
        parts.append("\nThe test that is failing, for reference. Do not edit it:")
        for path, content in extra.items():
            parts.append(f"\n--- {path} ---\n{content}")
    # Ablation: drop the failing test output, to measure how much of the
    # score comes from the error message rather than from the bug report.
    if ablate != "no-test-output":
        parts += ["", "Output of the failing test:", "```",
                  test_output[-MAX_TEST_OUTPUT:], "```"]
    parts += ["", "Produce the edit blocks that fix this bug."]
    return "\n".join(parts), localized


# --------------------------------------------------------------------------
# patch application
# --------------------------------------------------------------------------

OPEN_RE = re.compile(r"^\s*<{5,9}\s*(SEARCH)?\s*$")
SEP_RE = re.compile(r"^\s*={5,9}\s*$")
CLOSE_RE = re.compile(r"^\s*>{5,9}\s*(REPLACE|SEARCH)?\s*$")


def parse_blocks(text):
    """
    Pull SEARCH/REPLACE pairs out of a model response.

    Returns (blocks, strict) where `strict` is True only if the response
    obeyed the exact format asked for. Small models get the idea right and
    the punctuation wrong: they drop the word SEARCH, write >>>>>>> where a
    ======= belongs, or swap the separator and the closing marker. Rejecting
    those measures markup compliance rather than repair ability, so they are
    accepted - and counted separately, so both numbers can be reported.
    """
    def has_marker(s):
        return any(OPEN_RE.match(l) or SEP_RE.match(l) or CLOSE_RE.match(l)
                   for l in s.splitlines())

    strict = [(m.group(1), m.group(2)) for m in BLOCK_RE.finditer(text)]
    # A stray marker swallowed into the body means the response was not
    # really well-formed, however well the regex coped.
    if strict and not any(has_marker(s) or has_marker(r) for s, r in strict):
        return strict, True

    blocks, lines = [], text.splitlines()
    i, n = 0, len(lines)
    while i < n:
        if not OPEN_RE.match(lines[i]):
            i += 1
            continue
        i += 1
        search = []
        while i < n and not (SEP_RE.match(lines[i]) or CLOSE_RE.match(lines[i])):
            if OPEN_RE.match(lines[i]):
                break
            search.append(lines[i])
            i += 1
        if i >= n or OPEN_RE.match(lines[i]):
            continue
        # Consume the divider. Models sometimes emit two markers back to
        # back (">>>>>>> REPLACE" then "======="); treat the run as one.
        while i < n and (SEP_RE.match(lines[i]) or CLOSE_RE.match(lines[i])):
            i += 1
        replace = []
        while i < n and not (SEP_RE.match(lines[i]) or CLOSE_RE.match(lines[i])
                             or OPEN_RE.match(lines[i])):
            replace.append(lines[i])
            i += 1
        if i < n and not OPEN_RE.match(lines[i]):
            i += 1                                 # consume the closing marker
        s = "\n".join(search).strip("\n")
        r = "\n".join(replace).strip("\n")
        if s.strip():
            blocks.append((s, r))
    return blocks, False


def locate(content, search):
    """
    Find `search` in `content`, trying progressively looser matches.

    Small models reproduce code almost-but-not-exactly: a trailing space
    dropped, a tab turned into spaces, a block re-indented. Scoring those
    as repair failures would measure the model's transcription accuracy
    rather than its ability to fix bugs, so the matcher tolerates them.

    How each patch matched is recorded in the results as `match_mode`, so
    the proportion needing loose matching is reportable rather than hidden.

    Returns (start, end, mode) or (None, None, reason).
    """
    if not search.strip():
        return None, None, "empty_search"

    # 1. exact
    n_exact = content.count(search)
    if n_exact == 1:
        i = content.find(search)
        return i, i + len(search), "exact"
    if n_exact > 1:
        return None, None, "ambiguous"

    lines = content.splitlines(keepends=True)
    slines = search.splitlines()
    k = len(slines)
    if k == 0 or k > len(lines):
        return None, None, "no_match"

    def span(i):
        start = sum(len(x) for x in lines[:i])
        return start, start + sum(len(x) for x in lines[i:i + k])

    def scan(f):
        want = [f(x) for x in slines]
        return [i for i in range(len(lines) - k + 1)
                if [f(x) for x in lines[i:i + k]] == want]

    # 2. ignore trailing whitespace
    hits = scan(lambda s: s.rstrip())
    if len(hits) == 1:
        return (*span(hits[0]), "trailing_ws")
    if len(hits) > 1:
        return None, None, "ambiguous"

    # 3. ignore indentation and tab/space differences
    hits = scan(lambda s: s.strip().replace("\t", " "))
    if len(hits) == 1:
        return (*span(hits[0]), "reindent")
    if len(hits) > 1:
        return None, None, "ambiguous"

    # 4. ignore all internal whitespace (last resort, needs >= 2 real lines)
    if len([s for s in slines if s.strip()]) >= 2:
        squash = lambda s: re.sub(r"\s+", "", s)
        hits = scan(squash)
        if len(hits) == 1:
            return (*span(hits[0]), "whitespace_only")
        if len(hits) > 1:
            return None, None, "ambiguous"

    return None, None, "no_match"


def reindent(replace, old_text):
    """Shift `replace` to the indentation the file actually uses."""
    def lead(block):
        for ln in block.splitlines():
            if ln.strip():
                return ln[: len(ln) - len(ln.lstrip())]
        return ""
    want, have = lead(old_text), lead(replace)
    if want == have:
        return replace
    out = []
    for ln in replace.splitlines():
        if not ln.strip():
            out.append(ln)
        elif have and ln.startswith(have):
            out.append(want + ln[len(have):])
        else:
            out.append(want + ln.lstrip())
    return "\n".join(out)


def apply_blocks(repo_path, sources, blocks):
    """Returns (ok, reason, mode). ok=False means the output was INVALID."""
    if not blocks:
        return False, "no_edit_blocks", ""
    current = dict(sources)
    modes = []
    for i, (search, replace) in enumerate(blocks, 1):
        hit = None
        for path, content in current.items():
            s, e, mode = locate(content, search)
            if s is not None:
                hit = (path, s, e, mode)
                break
            if mode == "ambiguous":
                hit = ("", 0, 0, "ambiguous")
        if hit is None or hit[3] == "ambiguous":
            why = "ambiguous" if hit else "no_match"
            return False, f"block{i}_{why}", ""
        path, s, e, mode = hit
        text = current[path]
        old = text[s:e]
        body = replace if mode in ("exact", "trailing_ws") else reindent(replace, old)
        # A line-based span swallows the final newline; the model's
        # replacement rarely ends with one. Without this the next line
        # gets welded onto the last replaced line.
        if old.endswith("\n") and not body.endswith("\n"):
            body += "\n"
        current[path] = text[:s] + body + text[e:]
        modes.append(mode)
    for path, content in current.items():
        (repo_path / path).write_text(content, encoding="utf-8")
    worst = ("exact", "trailing_ws", "reindent", "whitespace_only")
    mode = max(modes, key=worst.index) if modes else ""
    return True, "applied", mode


# --------------------------------------------------------------------------
# language back-ends
# --------------------------------------------------------------------------

class PythonBackend:
    lang = "python"

    # An editable install points at the source tree, so after a git checkout
    # the new code is already live and reinstalling is wasted time. Install
    # once per repo per process; fall back to a fresh install only if the
    # tests fail to import, which is what a dependency change looks like.
    INSTALLED = set()

    def __init__(self, repo):
        self.repo = repo
        self.path, self.venv = repo_dirs("python", repo)
        self.py = venv_python(self.venv)

    def ready(self):
        """Clone and build the venv if this machine has not got them yet,
        so a second computer can bootstrap itself from the CSV alone."""
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            log(f"  cloning {self.repo} ...")
            code, out = run(["git", "clone", "--quiet",
                             f"https://github.com/{self.repo}.git", str(self.path)],
                            timeout=900)
            if code != 0:
                log(f"  clone failed: {out[-300:]}")
                return False
        if not self.py.exists():
            log("  creating venv ...")
            code, out = run([sys.executable, "-m", "venv", str(self.venv)], timeout=600)
            if code != 0:
                log(f"  venv failed: {out[-300:]}")
                return False
            run([str(self.py), "-m", "pip", "install", "--quiet", "--upgrade",
                 "pip", "pytest"], timeout=INSTALL_TIMEOUT)
        return self.path.exists() and self.py.exists()

    def setup(self, inst):
        """Pre-fix source + the PR's tests. Returns (ok, failing_output)."""
        merge, tests = inst["merge_commit"], split_list(inst["test_files"])
        ok, _ = git_reset(self.path, f"{merge}~1")
        if not ok:
            return False, "checkout failed"
        code, _ = run(["git", "checkout", merge, "--", *tests],
                      cwd=self.path, timeout=120)
        if code != 0:
            return False, "could not copy tests"
        self._ensure_install()
        _, out = run([str(self.py), "-m", "pytest", "-x", "-q", "--no-header", *tests],
                     cwd=self.path, timeout=TEST_TIMEOUT)
        if self._import_broken(out):
            log("    import error - reinstalling dependencies")
            self._ensure_install(force=True)
            _, out = run([str(self.py), "-m", "pytest", "-x", "-q", "--no-header", *tests],
                         cwd=self.path, timeout=TEST_TIMEOUT)
        if timed_out(out):
            # The failing-test output IS the prompt's error message.
            # Feeding the model the literal string "TIMEOUT after 300s"
            # would run a degraded experiment that still counts as a fair
            # attempt. Skip the instance visibly instead.
            return False, "pre-fix test run timed out"
        return True, out

    @staticmethod
    def _import_broken(out):
        return any(s in out for s in ("ModuleNotFoundError", "ImportError",
                                      "error during collection",
                                      "errors during collection"))

    def _ensure_install(self, force=False):
        if self.repo in self.INSTALLED and not force:
            return
        code, _ = run([str(self.py), "-m", "pip", "install", "--quiet",
                       "--no-build-isolation", "-e", "."],
                      cwd=self.path, timeout=INSTALL_TIMEOUT)
        if code != 0:
            run([str(self.py), "-m", "pip", "install", "--quiet", "-e", "."],
                cwd=self.path, timeout=INSTALL_TIMEOUT)
        self.INSTALLED.add(self.repo)

    def compiles(self, inst):
        """Python has no compile tier. Reported as blank, never as a pass."""
        return None, ""

    def passes(self, inst):
        tests = split_list(inst["test_files"])
        code, out = run([str(self.py), "-m", "pytest", "-x", "-q", "--no-header", *tests],
                        cwd=self.path, timeout=TEST_TIMEOUT)
        if timed_out(out):
            return False, "target_tests_timeout", out
        if code != 0:
            return False, "target_tests_fail", out
        code, out = run([str(self.py), "-m", "pytest", "-q", "--no-header"],
                        cwd=self.path, timeout=SUITE_TIMEOUT)
        if timed_out(out):
            # Reported separately: the patch may well be correct, we simply
            # could not finish checking. Scoring it as a regression would
            # understate the pass rate of whichever repo has a slow suite.
            return False, "suite_timeout", out
        if code != 0:
            return False, "regression_in_suite", out
        return True, "fixed", out


class CSharpBackend:
    lang = "csharp"

    # Same idea as the Python editable install: restore once per repo per
    # process, and only restore again if a build reports a package error.
    RESTORED = set()

    def __init__(self, repo):
        self.repo = repo
        self.path, _ = repo_dirs("csharp", repo)
        self.proj = None
        self.tfm = None
        self.filt = None

    def ready(self):
        code, _ = run(["dotnet", "--version"], timeout=60)
        if code != 0:
            log("  SKIP: dotnet not on PATH - install the .NET SDK on this machine")
            return False
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            log(f"  cloning {self.repo} ...")
            code, out = run(["git", "clone", "--quiet",
                             f"https://github.com/{self.repo}.git", str(self.path)],
                            timeout=900)
            if code != 0:
                log(f"  clone failed: {out[-300:]}")
                return False
        return self.path.exists()

    def _find_proj(self, tests):
        for rel in tests:
            d = (self.path / rel).parent
            while d != self.path and d != d.parent:
                projs = list(d.glob("*.csproj"))
                if projs:
                    return projs[0]
                d = d.parent
        return None

    def _pick_tfm(self):
        code, out = run(["dotnet", "--list-runtimes"], timeout=60)
        majors = set()
        for line in out.splitlines():
            if line.startswith("Microsoft.NETCore.App"):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        majors.add(int(parts[1].split(".")[0]))
                    except ValueError:
                        pass
        text = self.proj.read_text(encoding="utf-8", errors="replace")
        tfms = []
        for m in TFM_ELEM_RE.finditer(text):
            tfms += [t.strip() for t in m.group(1).split(";") if t.strip()]
        if len(tfms) <= 1:
            return None
        runnable = []
        for t in tfms:
            m = NET_TFM_RE.match(t)
            if m and int(m.group(1)) in majors:
                runnable.append((int(m.group(1)), int(m.group(2)), t))
        runnable.sort(reverse=True)
        return runnable[0][2] if runnable else None

    def _filter(self, tests):
        names = []
        for rel in tests:
            f = self.path / rel
            if not f.exists():
                continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            for i, line in enumerate(lines):
                if not TEST_ATTR_RE.search(line):
                    continue
                for j in range(i + 1, min(i + 12, len(lines))):
                    nxt = lines[j].strip()
                    if nxt.startswith("[") or not nxt:
                        continue
                    m = METHOD_RE.search(nxt)
                    if m and m.group(1) not in NOT_METHOD:
                        names.append(m.group(1))
                        break
        seen, out = set(), []
        for n in names:
            if n not in seen:
                seen.add(n)
                out.append(n)
        return "|".join(f"FullyQualifiedName~{n}" for n in out)

    # Restore results depend on BOTH the repo and the target framework we
    # pin, and obj/ survives git clean. Caching on the repo alone leaves a
    # stale project.assets.json whenever a later instance needs a different
    # framework, and every such instance dies with NETSDK1005.
    def _restore(self, force=False):
        key = (self.repo, self.tfm or "")
        if key in self.RESTORED and not force:
            return True, ""
        code, out = run(["dotnet", "restore", str(self.proj)] + MSBUILD_PROPS,
                        timeout=INSTALL_TIMEOUT)
        if code == 0:
            self.RESTORED.add(key)
        return code == 0, out[-800:]

    STALE = ("NU1", "NETSDK1005", "project.assets.json",
             "doesn't have a target for", "assets file")

    def _build(self):
        ok, out = self._restore()
        if not ok:
            return False, out
        cmd = (["dotnet", "build", str(self.proj), "--no-restore",
                "-c", "Debug", "-v", "quiet"] + MSBUILD_PROPS)
        if self.tfm:
            cmd += ["-f", self.tfm]
        code, out = run(cmd, timeout=BUILD_TIMEOUT)

        if code != 0 and any(s in out for s in self.STALE):
            # Stale restore artefacts from a different commit or framework.
            log("    stale restore - restoring again")
            ok, rout = self._restore(force=True)
            if not ok:
                return False, rout
            code, out = run(cmd, timeout=BUILD_TIMEOUT)

        if code != 0 and any(s in out for s in self.STALE):
            # Still stale: obj/ itself is poisoned. Clear it and start over.
            log("    clearing obj/ and restoring from scratch")
            for d in self.path.rglob("obj"):
                if d.is_dir():
                    shutil.rmtree(d, ignore_errors=True)
            ok, rout = self._restore(force=True)
            if not ok:
                return False, rout
            code, out = run(cmd, timeout=BUILD_TIMEOUT)

        return code == 0, out[-800:]

    def setup(self, inst):
        merge, tests = inst["merge_commit"], split_list(inst["test_files"])
        ok, _ = git_reset(self.path, f"{merge}~1", keep_build=True)
        if not ok:
            return False, "checkout failed"
        code, _ = run(["git", "checkout", merge, "--", *tests],
                      cwd=self.path, timeout=120)
        if code != 0:
            return False, "could not copy tests"
        self.proj = self._find_proj(tests)
        if self.proj is None:
            return False, "no test csproj"
        self.tfm = self._pick_tfm()
        self.filt = self._filter(tests)
        if not self.filt:
            return False, "no test methods parsed"
        ok, out = self._build()
        if not ok:
            return False, "pre-fix build failed: " + out[-400:]
        cmd = (["dotnet", "test", str(self.proj), "--no-build", "--no-restore",
                "--filter", self.filt, "-v", "quiet"] + MSBUILD_PROPS)
        if self.tfm:
            cmd += ["-f", self.tfm]
        _, out = run(cmd, timeout=TEST_TIMEOUT)
        if timed_out(out):
            # The failing-test output IS the prompt's error message.
            # Feeding the model the literal string "TIMEOUT after 300s"
            # would run a degraded experiment that still counts as a fair
            # attempt. Skip the instance visibly instead.
            return False, "pre-fix test run timed out"
        return True, out

    def compiles(self, inst):
        """The middle tier Python cannot provide."""
        ok, out = self._build()
        return ok, ("" if ok else out[-600:])

    def passes(self, inst):
        cmd = (["dotnet", "test", str(self.proj), "--no-build", "--no-restore",
                "--filter", self.filt, "-v", "quiet"] + MSBUILD_PROPS)
        if self.tfm:
            cmd += ["-f", self.tfm]
        code, out = run(cmd, timeout=TEST_TIMEOUT)
        if timed_out(out):
            return False, "target_tests_timeout", out
        if code != 0:
            return False, "target_tests_fail", out
        cmd2 = (["dotnet", "test", str(self.proj), "--no-build", "--no-restore",
                 "-v", "quiet"] + MSBUILD_PROPS)
        if self.tfm:
            cmd2 += ["-f", self.tfm]
        code, out = run(cmd2, timeout=SUITE_TIMEOUT)
        if timed_out(out):
            # See the Python backend: a suite we could not finish is not a
            # regression. NLog's unit suite is thousands of tests, so this
            # distinction decides whether that repo's pass rate is real.
            return False, "suite_timeout", out
        if code != 0:
            return False, "regression_in_suite", out
        return True, "fixed", out


def backend_for(inst):
    return CSharpBackend(inst["repo"]) if inst["lang"] == "csharp" \
        else PythonBackend(inst["repo"])


# --------------------------------------------------------------------------
# one attempt: apply a response and judge it through the three tiers
# --------------------------------------------------------------------------

def judge(be, inst, sources, text, result):
    """
    Fills applied / compiled / passed on `result`. Returns (passed, note).

    For a multi-attempt technique the tiers are recorded as "did ANY attempt
    reach this tier", not "did the last one". Otherwise a technique that
    produces a usable patch on attempt 1 and a broken one on attempt 3 is
    logged as invalid, and three attempts can score below one - which makes
    validity incomparable across techniques of different budgets.
    """
    blocks, strict = parse_blocks(text)
    result["n_blocks"] = len(blocks)
    result["format_strict"] = max(int(result.get("format_strict") or 0), int(strict))

    applied, reason, mode = apply_blocks(be.path, sources, blocks)
    if applied:
        result["applied"] = 1
        result["match_mode"] = mode
    elif not result.get("applied"):
        result["match_mode"] = result.get("match_mode") or mode
    if not applied:
        result["reason"] = reason
        return False, reason

    compiled, build_out = be.compiles(inst)
    if compiled is None:
        result["compiled"] = ""              # Python: tier does not exist
    else:
        result["compiled"] = max(int(result["compiled"] or 0), int(compiled))
        if not compiled:
            result["reason"] = "compile_failed"
            return False, "compile_failed"

    ok, reason, _ = be.passes(inst)
    result["passed"] = int(ok)
    result["reason"] = reason
    return ok, reason


# --------------------------------------------------------------------------
# techniques
# --------------------------------------------------------------------------

def run_one(inst, model_id, technique, be, sources, fail_output, ablate="none"):
    """Returns a result dict for one (instance, model, technique)."""
    label = technique if ablate == "none" else f"{technique}+{ablate}"
    base = {
        "lang": inst["lang"], "repo": inst["repo"], "pr_number": inst["pr_number"],
        "model": model_id, "technique": label,
        "applied": 0, "compiled": "", "passed": 0, "reason": "",
        "calls": 0, "tokens_in": 0, "tokens_out": 0,
        "seconds": 0.0, "cost_usd": 0.0, "cached": 1, "n_blocks": 0,
        "match_mode": "", "localized": 0, "format_strict": 0,
    }

    # Perfect fault localisation: show the region the developer's patch
    # touched, grown out to the enclosing declaration, rather than a file
    # that may be 100,000 characters long.
    views, extra = {}, {}
    for path, content in sources.items():
        spans = changed_lines(be.path, inst["merge_commit"], path)
        views[path] = localize(content, spans, inst["lang"])
    if technique == "context":
        for rel in split_list(inst["test_files"]):
            f = be.path / rel
            if f.exists():
                t = f.read_text(encoding="utf-8", errors="replace")
                extra[rel] = t[:MAX_FILE_CHARS]

    prompt, truncated = build_prompt(inst, views, fail_output, technique,
                                     ablate, extra)
    base["localized"] = int(truncated)
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt}]

    def account(resp):
        base["calls"] += 1
        base["tokens_in"] += resp["tokens_in"]
        base["tokens_out"] += resp["tokens_out"]
        base["seconds"] += resp["seconds"]
        base["cost_usd"] = round(base["cost_usd"] + resp["cost_usd"], 6)
        if not resp["cached"]:
            base["cached"] = 0

    # Model ids can hold "/" and ":" (an --extra-model slug), which would be
    # read as a directory. Repo keeps its existing "__" convention so the
    # patches already on disk stay consistently named.
    safe = lambda s: re.sub(r"[^A-Za-z0-9._-]", "_", str(s))
    stem = (f"{inst['lang']}_{inst['repo'].replace('/', '__')}"
            f"_{inst['pr_number']}_{safe(model_id)}_{safe(label)}")
    PATCH_DIR.mkdir(exist_ok=True)

    inst_started = time.time()

    def out_of_time():
        if (time.time() - inst_started) / 60 > INSTANCE_BUDGET_MIN:
            log(f"    instance budget of {INSTANCE_BUDGET_MIN} min reached, "
                f"stopping after {base['calls']} call(s)")
            return True
        return False

    # ---- baseline / context: one shot -------------------------------------
    if technique in ("baseline", "context"):
        resp = call_model(model_id, messages, 0, 0.0)
        account(resp)
        (PATCH_DIR / f"{stem}.txt").write_text(resp["text"], encoding="utf-8")
        judge(be, inst, sources, resp["text"], base)
        return base

    # ---- feedback: up to BUDGET attempts, each told why it failed ---------
    if technique == "feedback":
        convo = list(messages)
        for attempt in range(BUDGET):
            resp = call_model(model_id, convo, attempt, 0.0)
            account(resp)
            (PATCH_DIR / f"{stem}_a{attempt}.txt").write_text(
                resp["text"], encoding="utf-8")
            ok, reason = judge(be, inst, sources, resp["text"], base)
            if ok:
                base["reason"] = f"fixed_on_attempt_{attempt + 1}"
                return base
            if attempt == BUDGET - 1 or out_of_time():
                break
            # restore and tell it what happened
            be.setup(inst)
            # Ablation: retry without saying why it failed, to separate the
            # value of the feedback itself from the value of extra attempts.
            nudge = ("That did not work. Try a different fix."
                     if ablate == "blind-retry"
                     else f"That did not work ({reason}). Try a different fix.")
            convo = convo + [
                {"role": "assistant", "content": resp["text"]},
                {"role": "user", "content": nudge},
            ]
        return base

    # ---- sample: BUDGET independent candidates, tests pick the winner -----
    if technique == "sample":
        for k in range(BUDGET):
            resp = call_model(model_id, messages, k, 0.8)
            account(resp)
            (PATCH_DIR / f"{stem}_s{k}.txt").write_text(resp["text"], encoding="utf-8")
            ok, _ = judge(be, inst, sources, resp["text"], base)
            if ok:
                base["reason"] = f"fixed_by_sample_{k + 1}"
                return base
            if out_of_time():
                break
            if k < BUDGET - 1:
                be.setup(inst)
        return base

    raise ValueError(technique)


# --------------------------------------------------------------------------
# benchmark loading
# --------------------------------------------------------------------------

def load_benchmark():
    if BENCHMARK.exists():
        with BENCHMARK.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        log(f"benchmark: {BENCHMARK} ({len(rows)} instances)")
        return rows

    rows = []
    for p in FALLBACK:
        if p.exists():
            with p.open(newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    r.setdefault("lang", "csharp" if "csharp" in p.name else "python")
                    rows.append(r)
    if not rows:
        sys.exit("No benchmark found. Expected data/screening/benchmark_frozen.csv, or validated*.csv.")
    log(f"benchmark: {' + '.join(p.name for p in FALLBACK)} "
        f"({len(rows)} instances) - NOT SCREENED")
    return rows


def write_results(rows):
    if not rows:
        return
    existing = []
    if RESULTS.exists():
        with RESULTS.open(newline="", encoding="utf-8") as fh:
            existing = list(csv.DictReader(fh))
    seen, merged = set(), []
    for r in existing + [{k: str(v) for k, v in row.items()} for row in rows]:
        key = (r["lang"], r["repo"], r["pr_number"], r["model"], r["technique"])
        if key not in seen:
            seen.add(key)
            merged.append(r)
    # Union of keys, so a data/results/results_python.csv written before a column was added
    # does not crash the writer halfway through a night.
    fields = []
    for r in merged:
        for k in r:
            if k not in fields:
                fields.append(k)
    for r in merged:
        for k in fields:
            r.setdefault(k, "")
    with RESULTS.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(merged)


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------

def summarize():
    if not RESULTS.exists():
        sys.exit("No data/results/results_python.csv yet.")
    with RESULTS.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    def pct(n, d):
        return f"{n / d:.0%}" if d else "-"

    print(f"\n{'technique':<10} {'model':<16} {'lang':<8} {'n':>4} "
          f"{'applied':>8} {'compiled':>9} {'passed':>7} {'cost':>9} {'$/fix':>9}")
    print("-" * 88)
    keys = sorted({(r["technique"], r["model"], r["lang"]) for r in rows})
    for tech, model, lang in keys:
        sub = [r for r in rows if r["technique"] == tech
               and r["model"] == model and r["lang"] == lang]
        n = len(sub)
        ap = sum(int(r["applied"]) for r in sub)
        co = [r for r in sub if r["compiled"] not in ("", None)]
        cn = sum(int(r["compiled"]) for r in co)
        pa = sum(int(r["passed"]) for r in sub)
        cost = sum(float(r["cost_usd"]) for r in sub)
        print(f"{tech:<10} {model:<16} {lang:<8} {n:>4} "
              f"{pct(ap, n):>8} {pct(cn, len(co)) if co else '  n/a':>9} "
              f"{pct(pa, n):>7} ${cost:>8.4f} "
              f"{('$' + format(cost / pa, '.4f')) if pa else '-':>9}")

    print("\nFailure reasons by language:")
    for lang in sorted({r["lang"] for r in rows}):
        counts = {}
        for r in rows:
            if r["lang"] == lang and not int(r["passed"]):
                counts[r["reason"]] = counts.get(r["reason"], 0) + 1
        print(f"\n  {lang}:")
        for reason, c in sorted(counts.items(), key=lambda x: -x[1]):
            print(f"    {c:3d}  {reason}")

    total = sum(float(r["cost_usd"]) for r in rows)
    print(f"\nTotal spend so far: ${total:.4f}")
    print("\nNote: a vanilla success rate above 80% means the instances are too "
          "easy;\nbelow 10% means too hard. Either way, say so and adjust.")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--technique", choices=["baseline", "context", "feedback", "sample"])
    ap.add_argument("--ablate", default="none",
                    choices=["none", "no-test-output", "blind-retry"],
                    help="no-test-output: drop the failing test output from the "
                         "prompt (baseline/context). blind-retry: retry without "
                         "saying why it failed (feedback).")
    ap.add_argument("--model", action="append", choices=list(MODELS))
    ap.add_argument("--extra-model", metavar="SLUG[:IN:OUT]",
                    help="Register an extra OpenRouter model for a one-off "
                         "validity probe, e.g. deepseek/deepseek-chat. "
                         "Optionally append input and output prices per "
                         "million tokens. Results are tagged 'probe:<slug>' so "
                         "they stay out of the three-model comparison.")
    ap.add_argument("--lang", choices=["python", "csharp"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--benchmark", metavar="CSV",
                    help="Instance file to use instead of data/screening/benchmark_frozen.csv. Used "
                         "for the expanded-benchmark replication, so the "
                         "frozen data/screening/benchmark_frozen.csv stays untouched.")
    ap.add_argument("--results", metavar="CSV",
                    help="Results file to append to instead of data/results/results_python.csv. "
                         "Keeps a replication run out of the finished results.")
    args = ap.parse_args()

    # Rebind the module-level paths BEFORE anything reads them. Both the
    # benchmark loader and write_results/resume read these globals, so a
    # replication run on a different instance set writes to its own file
    # and cannot overwrite or resume against the finished results.
    global BENCHMARK, RESULTS
    if args.benchmark:
        BENCHMARK = Path(args.benchmark)
        if not BENCHMARK.exists():
            sys.exit(f"--benchmark {BENCHMARK} not found")
    if args.results:
        RESULTS = Path(args.results)
    elif args.lang:
        RESULTS = ROOT / f"data/results/results_{args.lang}.csv"

    if args.summary:
        summarize()
        return
    if not args.technique:
        sys.exit("--technique is required (baseline | context | feedback | sample)")

    probe = None
    if args.extra_model:
        bits = args.extra_model.split(":")
        slug = bits[0]
        pin = float(bits[1]) if len(bits) > 1 else 0.0
        pout = float(bits[2]) if len(bits) > 2 else 0.0
        probe = f"probe:{slug}"
        MODELS[probe] = {"name": slug, "price_in": pin, "price_out": pout}
        log(f"probe model registered: {slug}")
        if not pin and not pout:
            log("  (no prices given - cost will report as $0 for this model)")

    instances = load_benchmark()
    if args.lang:
        instances = [i for i in instances if i["lang"] == args.lang]
    if args.limit:
        instances = instances[: args.limit]
    if probe:
        models = [probe]                     # a probe runs alone, never mixed in
    else:
        models = args.model or [m for m in MODELS if not m.startswith("probe:")]

    label = args.technique if args.ablate == "none" \
        else f"{args.technique}+{args.ablate}"

    done = set()
    if RESULTS.exists():
        with RESULTS.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                done.add((r["lang"], r["repo"], r["pr_number"],
                          r["model"], r["technique"]))

    results = []
    started = time.time()
    total = len(instances) * len(models)
    n = 0

    for model_id in models:
        for inst in instances:
            n += 1
            key = (inst["lang"], inst["repo"], inst["pr_number"],
                   model_id, label)
            if key in done:
                continue

            log(f"\n[{n}/{total}] {label} | {model_id} | "
                f"{inst['lang']} {inst['repo']}#{inst['pr_number']}")

            be = backend_for(inst)
            if not be.ready():
                log("  SKIP: could not prepare this repo on this machine")
                continue

            ok, fail_output = be.setup(inst)
            if not ok:
                log(f"  SKIP: setup failed - {fail_output}")
                continue

            sources = {}
            for s in split_list(inst["source_files"]):
                f = be.path / s
                if f.exists():
                    sources[s] = f.read_text(encoding="utf-8", errors="replace")
            if not sources:
                log("  SKIP: no source files present")
                continue

            try:
                r = run_one(inst, model_id, args.technique, be, sources,
                            fail_output, args.ablate)
            except Exception as e:
                log(f"  ERROR: {type(e).__name__}: {e}")
                continue

            tier = ("PASSED" if r["passed"] else
                    "compiled" if r["compiled"] == 1 else
                    "applied" if r["applied"] else "INVALID")
            log(f"  -> {tier}: {r['reason']}  "
                f"({r['calls']} calls, {r['tokens_in']}+{r['tokens_out']} tok, "
                f"${r['cost_usd']:.4f})")

            results.append(r)
            write_results(results)

            # Progress and ETA, so an unattended run can be checked on from
            # another window and a hang is obvious rather than silent.
            elapsed = time.time() - started
            rate = elapsed / len(results)
            left = total - n
            eta_min = rate * left / 60
            log(f"  [{len(results)} done, {left} left, "
                f"{rate / 60:.1f} min each, ETA {eta_min / 60:.1f} h, "
                f"${sum(x['cost_usd'] for x in results):.3f} spent]")
            try:
                (ROOT / "progress.json").write_text(json.dumps({
                    "technique": label,
                    "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "completed": len(results), "remaining": left,
                    "minutes_each": round(rate / 60, 2),
                    "eta_hours": round(eta_min / 60, 2),
                    "cost_usd": round(sum(x["cost_usd"] for x in results), 4),
                    "last": f"{inst['repo']}#{inst['pr_number']} {model_id} -> {tier}",
                }, indent=2), encoding="utf-8")
            except OSError:
                pass

    log(f"\nElapsed: {(time.time() - started) / 60:.1f} min")
    summarize()


if __name__ == "__main__":
    main()
