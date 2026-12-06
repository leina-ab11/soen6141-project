#!/usr/bin/env python3
"""
Validate mined C# bug-fix PRs against the fail-to-pass oracle.

Mirrors src/validation/validate_candidates_python.py, but for .NET:

  1. Check out the commit BEFORE the fix.
  2. Copy in the PR's test files from the merged commit.
  3. restore -> build -> run those tests   ->  tests should FAIL
  4. Check out the merged commit.
  5. restore -> build -> run those tests   ->  tests should PASS

Two C#-specific wrinkles this handles:

  * `dotnet test` filters by test NAME, not file path, so the PR's test
    files are parsed for [Fact]/[Theory]/[Test]/[TestMethod] method names
    and a --filter expression is built from them.

  * Test projects usually MULTI-TARGET (net8.0;net9.0;net10.0). Running all
    of them is slow, needs every runtime installed, and makes results
    ambiguous when a test passes on one framework and fails on another.
    So the script reads the project's TargetFrameworks, picks the highest
    one with an installed runtime, pins build and test to it, and records
    which one it used.

The build step is recorded SEPARATELY from the test step. That middle tier
is the thing C# gives you that Python does not, and the whole cross-language
comparison rests on it, so it is captured from the very first run.

Outputs:
  data/validation/validated_csharp_pass1.csv   instances that passed the oracle
  data/validation/drops_csharp_pass1.csv       everything else, with a reason
  logs/validation_csharp.log  full command output

Usage:
  python src/validation/validate_candidates_csharp.py --limit 2      # do this first
  python src/validation/validate_candidates_csharp.py --framework net10.0
  python src/validation/validate_candidates_csharp.py --repo App-vNext/Polly
  python src/validation/validate_candidates_csharp.py
"""

import argparse
import csv
import re
import subprocess
import sys
import time
from pathlib import Path

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


CANDIDATES = Path(str(ROOT / "data/candidates/candidates_csharp_pass1.csv"))
VALIDATED = Path(str(ROOT / "data/validation/validated_csharp_pass1.csv"))
DROPS = Path(str(ROOT / "data/validation/drops_csharp_pass1.csv"))
LOGFILE = Path(str(ROOT / "logs/validation_csharp.log"))
WORKDIR = Path("work_csharp")

RESTORE_TIMEOUT = 900
BUILD_TIMEOUT = 900
TEST_TIMEOUT = 600

# MSBuild properties forced on every restore/build/test.
#
# NuGetAudit=false
#   Several repos treat warnings as errors AND enable NuGet's vulnerability
#   audit. The audit consults a LIVE advisory database, so a commit that
#   restored cleanly when it was merged fails today because an advisory was
#   published since. That makes the oracle depend on the date you run it,
#   which is unacceptable for a benchmark. Disabling the audit is a
#   deliberate reproducibility decision and belongs in threats to validity.
#
# CollectCoverage=false
#   Polly's test projects run coverlet on every `dotnet test`. Coverage
#   collection is irrelevant to whether a patch works, and coverlet 6.0.4
#   crashes under .NET 10, so it is switched off.
MSBUILD_PROPS = [
    "-p:NuGetAudit=false",
    "-p:CollectCoverage=false",
]

TEST_ATTR_RE = re.compile(
    r"\[\s*(Fact|Theory|Test|TestCase|TestMethod)\b", re.IGNORECASE
)
METHOD_RE = re.compile(r"\b(\w+)\s*\(")
TFM_ELEM_RE = re.compile(
    r"<TargetFrameworks?>([^<]+)</TargetFrameworks?>", re.IGNORECASE
)
NET_TFM_RE = re.compile(r"^net(\d+)\.(\d+)$", re.IGNORECASE)

NOT_METHOD_NAMES = {"if", "while", "for", "foreach", "switch",
                    "catch", "using", "lock", "return", "new"}


# --------------------------------------------------------------------------
# helpers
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


def ensure_clone(repo):
    name = repo.replace("/", "__")
    path = WORKDIR / name
    if path.exists():
        return path
    log(f"  cloning {repo} (one time)")
    code, out = run(["git", "clone", f"https://github.com/{repo}.git", str(path)],
                    timeout=900)
    if code != 0:
        log(f"  CLONE FAILED: {out[:400]}")
        return None
    return path


def git_reset(repo_path, ref):
    run(["git", "checkout", "--", "."], cwd=repo_path, timeout=120)
    run(["git", "clean", "-fdq", "-e", "obj/", "-e", "bin/"],
        cwd=repo_path, timeout=180)
    code, out = run(["git", "checkout", "--force", ref], cwd=repo_path, timeout=180)
    return code == 0, out


# --------------------------------------------------------------------------
# target framework selection
# --------------------------------------------------------------------------

def installed_runtime_majors():
    """Major versions of Microsoft.NETCore.App installed on this machine."""
    code, out = run(["dotnet", "--list-runtimes"], timeout=60)
    majors = set()
    if code != 0:
        return majors
    for line in out.splitlines():
        if line.startswith("Microsoft.NETCore.App"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    majors.add(int(parts[1].split(".")[0]))
                except ValueError:
                    pass
    return majors


def project_frameworks(proj):
    """TargetFramework(s) declared by a .csproj, as a list of strings."""
    try:
        text = proj.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    tfms = []
    for m in TFM_ELEM_RE.finditer(text):
        tfms += [t.strip() for t in m.group(1).split(";") if t.strip()]
    return tfms


def pick_framework(proj, majors, override=None):
    """
    Choose one TFM to build and test against: the highest net*.0 the project
    targets that also has an installed runtime. Returns None when the project
    is single-targeted or nothing matches, in which case we don't pass -f.
    """
    if override:
        return override
    tfms = project_frameworks(proj)
    if len(tfms) <= 1:
        return None                       # single target: let the SDK decide
    runnable = []
    for t in tfms:
        m = NET_TFM_RE.match(t)
        if m and int(m.group(1)) in majors:
            runnable.append((int(m.group(1)), int(m.group(2)), t))
    if not runnable:
        return None
    runnable.sort(reverse=True)
    return runnable[0][2]


# --------------------------------------------------------------------------
# test project and test method discovery
# --------------------------------------------------------------------------

def find_test_project(repo_path, test_files):
    """Walk up from the first test file until a .csproj is found."""
    for rel in test_files:
        d = (repo_path / rel).parent
        while d != repo_path and d != d.parent:
            projs = list(d.glob("*.csproj"))
            if projs:
                return projs[0]
            d = d.parent
    return None


def test_method_names(repo_path, test_files):
    """Parse test method names out of the PR's test files."""
    names = []
    for rel in test_files:
        f = repo_path / rel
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
                if m and m.group(1) not in NOT_METHOD_NAMES:
                    names.append(m.group(1))
                    break
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def build_filter(names):
    return "|".join(f"FullyQualifiedName~{n}" for n in names)


# --------------------------------------------------------------------------
# restore / build / test
# --------------------------------------------------------------------------

def restore_and_build(proj, tfm):
    """Returns (stage, ok, output). Stages are kept separate on purpose."""
    code, out = run(["dotnet", "restore", str(proj)] + MSBUILD_PROPS,
                    timeout=RESTORE_TIMEOUT)
    if code != 0:
        return "restore", False, out[-600:]

    cmd = ["dotnet", "build", str(proj), "--no-restore",
           "-c", "Debug", "-v", "quiet"] + MSBUILD_PROPS
    if tfm:
        cmd += ["-f", tfm]
    code, out = run(cmd, timeout=BUILD_TIMEOUT)
    if code != 0:
        return "build", False, out[-600:]

    return "build", True, ""


def run_tests(proj, filter_expr, tfm):
    """
    Returns (status, output):
      'pass' | 'fail' | 'notests' | 'error'
    """
    cmd = ["dotnet", "test", str(proj), "--no-build", "--no-restore",
           "--filter", filter_expr, "-v", "quiet"] + MSBUILD_PROPS
    if tfm:
        cmd += ["-f", tfm]
    code, out = run(cmd, timeout=TEST_TIMEOUT)

    if "TIMEOUT" in out and code == -1:
        return "error", out
    low = out.lower()
    if ("no test matches the given testcasefilter" in low
            or "no test is available" in low):
        return "notests", out
    if "app-launch-failed" in low or "you must install or update .net" in low:
        return "error", "MISSING RUNTIME: " + out[-500:]
    if code == 0:
        return "pass", out
    if "failed!" in low or re.search(r"failed:\s*[1-9]", low):
        return "fail", out
    return "error", out


# --------------------------------------------------------------------------
# the oracle
# --------------------------------------------------------------------------

def validate(row, repo_path, majors, override_tfm):
    """Returns (verdict, reason, detail, built_prefix, framework)."""
    merge = row["merge_commit"]
    tests = [t.strip() for t in row["test_files"].split(";") if t.strip()]
    if not tests:
        return "dropped", "no_test_files", "", "", ""

    # ---- step 1: pre-fix source + the PR's new tests -> expect FAIL ----
    ok, out = git_reset(repo_path, f"{merge}~1")
    if not ok:
        return "dropped", "checkout_failed_prefix", out[:300], "", ""

    code, out = run(["git", "checkout", merge, "--", *tests],
                    cwd=repo_path, timeout=120)
    if code != 0:
        return "dropped", "could_not_copy_tests", out[:300], "", ""

    proj = find_test_project(repo_path, tests)
    if proj is None:
        return "dropped", "no_test_csproj_found", "", "", ""

    tfm = pick_framework(proj, majors, override_tfm)
    log(f"  project: {proj.name}  framework: {tfm or '(project default)'}")

    names = test_method_names(repo_path, tests)
    if not names:
        return "dropped", "no_test_methods_parsed", "", "", tfm or ""
    filt = build_filter(names)

    stage, ok, out = restore_and_build(proj, tfm)
    if not ok:
        return "dropped", f"{stage}_failed_prefix", out, "no", tfm or ""

    status_pre, out_pre = run_tests(proj, filt, tfm)

    if status_pre == "pass":
        return "dropped", "tests_pass_before_fix", "", "yes", tfm or ""
    if status_pre == "notests":
        return ("dropped", "filter_matched_no_tests",
                f"filter: {filt[:200]}", "yes", tfm or "")
    if status_pre == "error":
        return ("dropped", "error_running_tests_prefix",
                out_pre[-500:], "yes", tfm or "")

    # ---- step 2: fixed code -> expect PASS ----
    ok, out = git_reset(repo_path, merge)
    if not ok:
        return "dropped", "checkout_failed_postfix", out[:300], "yes", tfm or ""

    stage, ok, out = restore_and_build(proj, tfm)
    if not ok:
        return "dropped", f"{stage}_failed_postfix", out, "yes", tfm or ""

    status_post, out_post = run_tests(proj, filt, tfm)
    if status_post != "pass":
        return ("dropped", f"tests_not_passing_after_fix({status_post})",
                out_post[-500:], "yes", tfm or "")

    return "validated", "fail_to_pass", f"filter: {filt[:200]}", "yes", tfm or ""


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--repo")
    ap.add_argument("--framework",
                    help="force one TFM for every instance, e.g. net10.0")
    ap.add_argument("--in", dest="infile", default=str(CANDIDATES),
                    help="candidates CSV to read (default data/candidates/candidates_csharp_pass1.csv)")
    ap.add_argument("--out", default=str(VALIDATED),
                    help="where to write validated instances")
    ap.add_argument("--drops", default=str(DROPS),
                    help="where to write dropped candidates")
    ap.add_argument("--per-repo", type=int,
                    help="validate at most N candidates from each repository - "
                         "use this to probe several repos cheaply before "
                         "committing to a full run")
    args = ap.parse_args()

    globals()["CANDIDATES"] = Path(args.infile)
    globals()["VALIDATED"] = Path(args.out)
    globals()["DROPS"] = Path(args.drops)

    if not CANDIDATES.exists():
        sys.exit(f"{CANDIDATES} not found - run the C# miner first.")

    code, out = run(["dotnet", "--version"], timeout=60)
    if code != 0:
        sys.exit("`dotnet` not found on PATH. Install the .NET SDK first.")
    majors = installed_runtime_majors()
    log(f".NET SDK {out.strip()}   runtimes installed: "
        f"{', '.join(str(m) for m in sorted(majors)) or 'none detected'}")

    WORKDIR.mkdir(exist_ok=True)

    with CANDIDATES.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if args.repo:
        rows = [r for r in rows if r["repo"] == args.repo]
    if args.per_repo:
        import collections as _c
        seen = _c.Counter()
        kept = []
        for r in rows:
            if seen[r['repo']] < args.per_repo:
                seen[r['repo']] += 1
                kept.append(r)
        rows = kept
    if args.limit:
        rows = rows[: args.limit]

    done = set()
    for path in (VALIDATED, DROPS):
        if path.exists():
            with path.open(newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    done.add((r["repo"], r["pr_number"]))

    validated, drops = [], []
    started = time.time()

    for i, row in enumerate(rows, 1):
        if (row["repo"], row["pr_number"]) in done:
            continue

        log(f"\n[{i}/{len(rows)}] {row['repo']} #{row['pr_number']}: "
            f"{row['title'][:60]}")

        repo_path = ensure_clone(row["repo"])
        if repo_path is None:
            drops.append({**row, "reason": "clone_failed", "detail": "",
                          "built_prefix": "", "framework": ""})
            continue

        verdict, reason, detail, built, tfm = validate(
            row, repo_path, majors, args.framework)
        log(f"  -> {verdict}: {reason}")

        record = {**row, "reason": reason,
                  "detail": detail.replace("\n", " ")[:300],
                  "built_prefix": built, "framework": tfm}
        (validated if verdict == "validated" else drops).append(record)

        write_csv(VALIDATED, validated)
        write_csv(DROPS, drops)

    log(f"\n{'=' * 60}")
    log(f"Done in {(time.time() - started) / 60:.1f} min")
    log(f"Validated: {len(validated)}")
    log(f"Dropped:   {len(drops)}")

    if drops:
        log("\nDrop reasons:")
        counts = {}
        for d in drops:
            counts[d["reason"]] = counts.get(d["reason"], 0) + 1
        for reason, n in sorted(counts.items(), key=lambda x: -x[1]):
            log(f"  {n:3d}  {reason}")

    if validated:
        log("\nValidated per repo:")
        counts = {}
        for v in validated:
            counts[v["repo"]] = counts.get(v["repo"], 0) + 1
        for repo, n in sorted(counts.items()):
            log(f"  {n:3d}  {repo}")


def write_csv(path, rows):
    if not rows:
        return
    existing = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as fh:
            existing = list(csv.DictReader(fh))
    seen, merged = set(), []
    for r in existing + rows:
        key = (r["repo"], r["pr_number"])
        if key not in seen:
            seen.add(key)
            merged.append(r)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=merged[0].keys())
        w.writeheader()
        w.writerows(merged)


if __name__ == "__main__":
    main()