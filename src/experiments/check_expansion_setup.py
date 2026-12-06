#!/usr/bin/env python3
"""
Preflight for the expanded C# replication run.

Checks everything that has silently gone wrong at least once in this
project: a stale script, a missing benchmark, a results file that would
make the run resume over bad rows, a token with a space after the '='.

Exits non-zero if anything is wrong, so the batch file can stop before
spending hours. Run it from the project folder:

    python src/experiments/check_expansion_setup.py
"""

import csv
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


ok, bad, warn = [], [], []


def check(cond, good, why):
    (ok if cond else bad).append(good if cond else why)
    return cond


# ---- the benchmark -------------------------------------------------------
B = Path(str(ROOT / "data/screening/benchmark_expansion_draft.csv"))
if check(B.exists(), f"{B} present", f"{B} MISSING - run: python src/screening/build_expansion_benchmark.py"):
    rows = list(csv.DictReader(B.open(newline="", encoding="utf-8")))
    cs = [r for r in rows if r.get("lang") == "csharp"]
    check(len(rows) == 74, f"{B}: {len(rows)} instances (44 Python + 30 C#)",
          f"{B} has {len(rows)} instances, expected 74 - wrong or truncated file")
    check(len(cs) == 30, f"{B}: 30 C# instances",
          f"{B} has {len(cs)} C# instances, expected 30")
    repos = sorted({r["repo"] for r in cs})
    check(len(repos) == 8, f"C# arm spans {len(repos)} projects",
          f"C# arm spans {len(repos)} projects, expected 8")
    missing = [r["repo"] for r in cs if not (r.get("merge_commit") or "").strip()]
    check(not missing, "every C# instance has a merge_commit",
          f"{len(missing)} C# instance(s) have no merge_commit - the runner "
          "will skip them")

# ---- the scripts are the patched ones ------------------------------------
R = ROOT / "src/experiments/run_experiments.py"
if check(R.exists(), f"{R} present", f"{R} MISSING"):
    src = R.read_text(encoding="utf-8", errors="replace")
    check("--benchmark" in src, "run_experiments.py has --benchmark",
          "run_experiments.py is STALE (no --benchmark flag) - overwrite it")
    check("SUITE_TIMEOUT" in src, "run_experiments.py has the timeout fix",
          "run_experiments.py is STALE (no SUITE_TIMEOUT) - overwrite it, or a "
          "slow test suite gets recorded as 'regression_in_suite'")
    check("def timed_out" in src, "run_experiments.py distinguishes timeouts",
          "run_experiments.py is STALE (no timed_out helper) - overwrite it")

A = Path("analyze_results.py")
if check(A.exists(), f"{A} present", f"{A} MISSING"):
    src = A.read_text(encoding="utf-8", errors="replace")
    check("glob.glob" in src, "analyze_results.py globs validated*.csv for fix sizes",
          "analyze_results.py is STALE (load_sizes hard-codes two filenames) - "
          "overwrite it, or sections 4 and 5 silently drop 21 instances")
    check("--benchmark" in src, "analyze_results.py has --benchmark",
          "analyze_results.py is STALE (no --benchmark flag) - overwrite it")

# ---- a clean start -------------------------------------------------------
RES = Path(str(ROOT / "data/results/results_csharp_replication.csv"))
if RES.exists():
    n = sum(1 for _ in csv.DictReader(RES.open(newline="", encoding="utf-8")))
    bad.append(f"{RES} still exists with {n} row(s). Those were written by the "
               f"OLD script and the run would resume over them. Delete it: "
               f"del {RES}")
else:
    ok.append(f"{RES} absent - clean start")

# ---- the cache must SURVIVE ----------------------------------------------
C = Path("cache")
if C.exists():
    n = len(list(C.glob("*.json")))
    ok.append(f"cache/ present with {n} cached response(s) - DO NOT DELETE, "
              "this is what makes reruns nearly free")
else:
    warn.append("cache/ is absent. Not fatal, but every model call will be "
                "paid for again. If you deleted it, that is where the money "
                "went.")

# ---- credentials ---------------------------------------------------------
E = Path(".env")
if check(E.exists(), ".env present", ".env MISSING"):
    env = E.read_text(encoding="utf-8", errors="replace")
    for key in ("OPENROUTER_API_KEY", "GITHUB_TOKEN"):
        if re.search(rf"^{key}=\S", env, re.M):
            ok.append(f"{key} set")
        elif re.search(rf"^{key}\s*=\s*$|^{key}\s+=|^{key}=\s", env, re.M):
            bad.append(f"{key} has a space around '=' or is empty - the runner "
                       f"will not see it. Write it as {key}=value")
        else:
            (bad if key == "OPENROUTER_API_KEY" else warn).append(
                f"{key} not found in .env"
                + ("" if key == "OPENROUTER_API_KEY" else
                   " (only needed for screening, not this run)"))

# ---- toolchain ----------------------------------------------------------
if check(shutil.which("dotnet") is not None, "dotnet on PATH",
         "dotnet NOT on PATH - every C# instance will be skipped"):
    try:
        v = subprocess.run(["dotnet", "--version"], capture_output=True,
                           text=True, timeout=60).stdout.strip()
        ok.append(f"dotnet SDK {v}")
    except Exception:
        warn.append("could not read the dotnet version")

check(shutil.which("git") is not None, "git on PATH", "git NOT on PATH")

# ---- which clones already exist -----------------------------------------
if B.exists():
    W = Path("work_csharp")
    have, need = [], []
    for repo in sorted({r["repo"] for r in cs}):
        (have if (W / repo.replace("/", "__")).exists() else need).append(repo)
    ok.append(f"{len(have)} of {len(have)+len(need)} C# repos already cloned")
    if need:
        warn.append("will be cloned on first use (slow, especially NLog): "
                    + ", ".join(need))

# ---- report --------------------------------------------------------------
print()
for s in ok:
    print(f"  OK    {s}")
for s in warn:
    print(f"  NOTE  {s}")
for s in bad:
    print(f"  FAIL  {s}")

print()
if bad:
    print(f"{len(bad)} problem(s) must be fixed before the run. Nothing started.")
    sys.exit(1)
print(f"All {len(ok)} checks passed"
      + (f", {len(warn)} note(s) above." if warn else "."))
print("Safe to start the batch.")
