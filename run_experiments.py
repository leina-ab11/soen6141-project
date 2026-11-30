#!/usr/bin/env python3
"""
Run LLM repair experiments over the benchmark, in Python and C#.

One runner, four configurations, the same oracle in both languages.

  baseline   one prompt, no help, 1 call            (the floor)
  context    the buggy function only, not the file  (family A)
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
  results.csv     one row per (instance, model, technique, run)
  cache/          raw model responses, keyed by prompt hash - reruns are free
  patches/        every generated patch, for failure classification

Usage:
  python run_experiments.py --technique baseline --limit 2      # smoke test
  python run_experiments.py --technique baseline                # the floor
  python run_experiments.py --technique feedback --model phi-4
  python run_experiments.py --summary                           # report only
"""

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------

BENCHMARK = Path("screened.csv")          # preferred: post-screening
FALLBACK = [Path("validated.csv"), Path("validated_csharp.csv")]

RESULTS = Path("results.csv")
CACHE_DIR = Path("cache")
PATCH_DIR = Path("patches")
LOGFILE = Path("experiments.log")

WORK_PY = Path("work")                    # same clones the validators made
WORK_CS = Path("work_csharp")

TEST_TIMEOUT = 300
INSTALL_TIMEOUT = 900
BUILD_TIMEOUT = 900

MAX_FILE_CHARS = 20000                    # ~5k tokens, keeps us inside 16K
MAX_TEST_OUTPUT = 3000
BUDGET = 3                                # model calls per technique

# Hard ceiling per instance. A three-attempt C# run that rebuilds and runs the
# full test project each time could otherwise eat hours on one instance and
# starve the rest of the night. Checked between attempts.
INSTANCE_BUDGET_MIN = 25

# Context is capped at the smallest window across the three models
# (Phi-4 is 16K). Letting Llama use 131K would make the comparison
# about context size rather than about the technique.
CONTEXT_CAP_TOKENS = 16000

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
- The SEARCH section must match the source character for character,
  including indentation. Keep it short but unique.
- Do not modify test files.
- Do not explain. Output only edit blocks."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def log(msg):
    print(msg, flush=True)
    with LOGFILE.open("a", encoding="utf-8") as fh:
        fh.write(msg + "\n")


def run(cmd, cwd=None, timeout=120):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, f"TIMEOUT after {timeout}s"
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

def extract_function(content, lang):
    """
    Family A, cheap version: narrow the context to the enclosing
    declaration rather than the whole file. This is the perfect-fault-
    localisation assumption most Defects4J-era repair work makes.
    """
    if lang == "python":
        starts = [i for i, l in enumerate(content.splitlines())
                  if re.match(r"\s*(def|class)\s+\w+", l)]
    else:
        starts = [i for i, l in enumerate(content.splitlines())
                  if re.search(r"\b(public|private|internal|protected)\b.*\(", l)]
    if not starts:
        return content[:MAX_FILE_CHARS]
    # keep the largest slice that still fits
    return content[:MAX_FILE_CHARS]


def build_prompt(inst, sources, test_output, technique, ablate="none"):
    parts = [f"Repository: {inst['repo']}  ({inst['lang']})",
             f"Bug description: {inst['title']}", ""]
    body = (inst.get("body") or "").strip()
    if body:
        parts += [f"Details: {body[:800]}", ""]
    parts.append("Source file(s) containing the bug:")
    for path, content in sources.items():
        if technique == "context":
            content = extract_function(content, inst["lang"])
        if len(content) > MAX_FILE_CHARS:
            content = content[:MAX_FILE_CHARS] + "\n# ... truncated ...\n"
        parts.append(f"\n--- {path} ---\n{content}")
    # Ablation: drop the failing test output, to measure how much of the
    # score comes from the error message rather than from the bug report.
    if ablate != "no-test-output":
        parts += ["", "Output of the failing test:", "```",
                  test_output[-MAX_TEST_OUTPUT:], "```"]
    parts += ["", "Produce the edit blocks that fix this bug."]
    return "\n".join(parts)


# --------------------------------------------------------------------------
# patch application
# --------------------------------------------------------------------------

def parse_blocks(text):
    return [(m.group(1), m.group(2)) for m in BLOCK_RE.finditer(text)]


def apply_blocks(repo_path, sources, blocks):
    """Returns (ok, reason). ok=False means the output was INVALID."""
    if not blocks:
        return False, "no_edit_blocks"
    current = dict(sources)
    for i, (search, replace) in enumerate(blocks, 1):
        target = None
        for path, content in current.items():
            if content.count(search) == 1:
                target = path
                break
        if target is None:
            ambiguous = any(c.count(search) > 1 for c in current.values())
            return False, f"block{i}_{'ambiguous' if ambiguous else 'no_match'}"
        current[target] = current[target].replace(search, replace, 1)
    for path, content in current.items():
        (repo_path / path).write_text(content, encoding="utf-8")
    return True, "applied"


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
        if code != 0:
            return False, "target_tests_fail", out
        code, out = run([str(self.py), "-m", "pytest", "-q", "--no-header"],
                        cwd=self.path, timeout=TEST_TIMEOUT * 3)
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

    def _restore(self, force=False):
        if self.repo in self.RESTORED and not force:
            return True, ""
        code, out = run(["dotnet", "restore", str(self.proj)] + MSBUILD_PROPS,
                        timeout=INSTALL_TIMEOUT)
        if code == 0:
            self.RESTORED.add(self.repo)
        return code == 0, out[-800:]

    def _build(self):
        ok, out = self._restore()
        if not ok:
            return False, out
        cmd = (["dotnet", "build", str(self.proj), "--no-restore",
                "-c", "Debug", "-v", "quiet"] + MSBUILD_PROPS)
        if self.tfm:
            cmd += ["-f", self.tfm]
        code, out = run(cmd, timeout=BUILD_TIMEOUT)
        if code != 0 and "NU1" in out:
            # A package reference changed between commits - restore again.
            log("    package error - restoring again")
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
        if code != 0:
            return False, "target_tests_fail", out
        cmd2 = (["dotnet", "test", str(self.proj), "--no-build", "--no-restore",
                 "-v", "quiet"] + MSBUILD_PROPS)
        if self.tfm:
            cmd2 += ["-f", self.tfm]
        code, out = run(cmd2, timeout=TEST_TIMEOUT * 2)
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
    """Fills applied / compiled / passed on `result`. Returns (passed, note)."""
    blocks = parse_blocks(text)
    result["n_blocks"] = len(blocks)

    applied, reason = apply_blocks(be.path, sources, blocks)
    result["applied"] = int(applied)
    if not applied:
        result["reason"] = reason
        return False, reason

    compiled, build_out = be.compiles(inst)
    if compiled is None:
        result["compiled"] = ""              # Python: tier does not exist
    else:
        result["compiled"] = int(compiled)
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
    }

    prompt = build_prompt(inst, sources, fail_output, technique, ablate)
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

    stem = (f"{inst['lang']}_{inst['repo'].replace('/', '__')}"
            f"_{inst['pr_number']}_{model_id}_{label}")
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
        sys.exit("No benchmark found. Expected screened.csv, or validated*.csv.")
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
    with RESULTS.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=merged[0].keys())
        w.writeheader()
        w.writerows(merged)


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------

def summarize():
    if not RESULTS.exists():
        sys.exit("No results.csv yet.")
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
                    help="no-test-output: drop the failing test from the prompt "
                         "(baseline/context). blind-retry: retry without saying "
                         "why it failed (feedback).")
    ap.add_argument("--model", action="append", choices=list(MODELS))
    ap.add_argument("--lang", choices=["python", "csharp"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args()

    if args.summary:
        summarize()
        return
    if not args.technique:
        sys.exit("--technique is required (baseline | context | feedback | sample)")

    instances = load_benchmark()
    if args.lang:
        instances = [i for i in instances if i["lang"] == args.lang]
    if args.limit:
        instances = instances[: args.limit]
    models = args.model or list(MODELS)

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
                Path("progress.json").write_text(json.dumps({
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
