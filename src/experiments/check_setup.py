#!/usr/bin/env python3
"""
Verify this machine is set up to run the final experiments.
Run it in the project folder and paste the output.

    python src/experiments/check_setup.py
"""

import csv
import os
import re
import shutil
import subprocess
import sys

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


ok_count = 0
bad_count = 0


def check(label, condition, detail=""):
    global ok_count, bad_count
    mark = "PASS" if condition else "FAIL"
    if condition:
        ok_count += 1
    else:
        bad_count += 1
    print(f"  [{mark}] {label}" + (f"  —  {detail}" if detail else ""))
    return condition


print("=" * 66)
print("SETUP CHECK")
print("=" * 66)
print(f"  folder : {os.getcwd()}")
print(f"  python : {sys.version.split()[0]}")
print()

# ---- files -----------------------------------------------------------------
print("Files")
for f in ("run_experiments.py", "analyze_results.py", "apply_screening.py",
          str(ROOT / "data/screening/benchmark_frozen.csv"), ".env"):
    check(f, os.path.exists(f))
print()

# ---- is src/experiments/run_experiments.py the current version? ----------------------------
print("run_experiments.py version")
if os.path.exists("run_experiments.py"):
    src = open("run_experiments.py", encoding="utf-8").read()
    check("fault localization (localize/changed_lines)",
          "def localize" in src and "def changed_lines" in src)
    check("lenient parser + format_strict column",
          "format_strict" in src and "whitespace_only" in src)
    check("PR BODY REMOVED from prompt  <-- the important one",
          'inst.get("body")' not in src,
          "an old copy still leaks solutions" if 'inst.get("body")' in src else "")
    check("linked issue included in prompt", 'inst.get("issue_title")' in src)
    check("--extra-model probe option", "extra-model" in src)
else:
    check("run_experiments.py present", False)
print()

# ---- benchmark -------------------------------------------------------------
print("Frozen benchmark")
if os.path.exists(str(ROOT / "data/screening/benchmark_frozen.csv")):
    rows = list(csv.DictReader(open(str(ROOT / "data/screening/benchmark_frozen.csv"), newline="", encoding="utf-8")))
    check("53 instances", len(rows) == 53, f"found {len(rows)}")
    langs = {}
    for r in rows:
        langs[r.get("lang", "?")] = langs.get(r.get("lang", "?"), 0) + 1
    check("44 Python / 9 C#",
          langs.get("python") == 44 and langs.get("csharp") == 9, str(langs))
    cols = rows[0].keys() if rows else []
    for need in ("merge_commit", "test_files", "source_files", "issue_title"):
        check(f"column: {need}", need in cols)
    missing = [r for r in rows if not (r.get("merge_commit") or "").strip()]
    check("every instance has a merge commit", not missing,
          f"{len(missing)} missing" if missing else "")
    has_2827 = any(r["pr_number"].strip() in ("2827", "2827.0") for r in rows)
    check("Polly#2827 is back in (the flipped verdict)", has_2827)
else:
    check("benchmark_frozen.csv present", False)
print()

# ---- credentials -----------------------------------------------------------
print("Credentials (names only, never values)")
if os.path.exists(".env"):
    env = open(".env", encoding="utf-8").read()
    check("OPENROUTER_API_KEY set", bool(re.search(r"^OPENROUTER_API_KEY=\S", env, re.M)))
    check("GITHUB_TOKEN set", bool(re.search(r"^GITHUB_TOKEN=\S", env, re.M)))
    check("no spaces around '=' (a space breaks it)",
          not re.search(r"^\w+\s+=|^\w+=\s", env, re.M))
else:
    check(".env present", False)
print()

# ---- toolchain -------------------------------------------------------------
print("Toolchain")
for mod in ("requests", "dotenv"):
    try:
        __import__(mod)
        check(f"python package: {mod}", True)
    except ImportError:
        check(f"python package: {mod}", False, "python -m pip install requests python-dotenv")

dotnet = shutil.which("dotnet")
if check("dotnet on PATH", bool(dotnet)):
    try:
        v = subprocess.run(["dotnet", "--version"], capture_output=True,
                           text=True, timeout=60).stdout.strip()
        check("SDK is 10.x (Polly pins the 10.0.4xx band)",
              v.startswith("10."), f"found {v}")
    except Exception as e:
        check("dotnet --version runs", False, str(e))
print()

# ---- clones ----------------------------------------------------------------
print("Repository clones")
for d, label in (("work_csharp", "C# clones"), ("work", "Python clones")):
    if os.path.isdir(d):
        subs = [x for x in os.listdir(d) if os.path.isdir(os.path.join(d, x))
                and not x.endswith("__venv")]
        check(f"{label} ({d}/)", bool(subs), f"{len(subs)}: {', '.join(sorted(subs)[:6])}")
    else:
        print(f"  [ -- ] {label} ({d}/) — absent; the runner will clone on first use")
print()

# ---- results ---------------------------------------------------------------
print("Results files present")
for f in sorted(x for x in os.listdir(".") if x.startswith("results") and x.endswith(".csv")):
    n = sum(1 for _ in open(f, encoding="utf-8")) - 1
    print(f"       {f}  ({n} runs)")
if not any(x.startswith("results") for x in os.listdir(".")):
    print("       none yet")
print()

print("=" * 66)
print(f"  {ok_count} passed, {bad_count} failed")
if bad_count:
    print("  Fix the FAIL lines above before running the final experiments.")
else:
    print("  Ready. Run the C# chain.")
print("=" * 66)