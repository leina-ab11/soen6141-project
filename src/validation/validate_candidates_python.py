#!/usr/bin/env python3
"""
Validate mined bug-fix PRs against the fail-to-pass oracle.

For each candidate PR:
  1. Check out the commit BEFORE the fix (parent of the merge commit).
  2. Copy in the PR's test files from the merged commit.
  3. Run those tests  -> they should FAIL   (the bug is present).
  4. Check out the merged commit.
  5. Run those tests  -> they should PASS   (the bug is fixed).

A candidate is VALIDATED only if both expectations hold.
Everything else is dropped, with the reason recorded.

Outputs:
  data/validation/validated_python.csv  - instances that passed the oracle
  data/validation/drops_python.csv      - everything else, with a reason column
  logs/validation_python.log - full command output for debugging

Usage:
  python src/validation/validate_candidates_python.py                 # all candidates
  python src/validation/validate_candidates_python.py --limit 5       # try 5 first (do this first!)
  python src/validation/validate_candidates_python.py --repo pallets/click
"""

import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


CANDIDATES = Path(str(ROOT / "data/candidates/candidates_python.csv"))
VALIDATED = Path(str(ROOT / "data/validation/validated_python.csv"))
DROPS = Path(str(ROOT / "data/validation/drops_python.csv"))
LOGFILE = Path(str(ROOT / "logs/validation_python.log"))
WORKDIR = Path("work")          # clones + venvs live here
TEST_TIMEOUT = 300              # seconds per pytest run
INSTALL_TIMEOUT = 900           # seconds per pip install


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def log(msg):
    """Print to screen and append to the log file."""
    print(msg, flush=True)
    with LOGFILE.open("a", encoding="utf-8") as fh:
        fh.write(msg + "\n")


def run(cmd, cwd=None, timeout=120):
    """Run a command. Returns (returncode, combined_output)."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, f"TIMEOUT after {timeout}s"
    except FileNotFoundError as e:
        return -1, f"COMMAND NOT FOUND: {e}"


def venv_python(venv_dir):
    """Path to the python executable inside a venv (OS-dependent)."""
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


# --------------------------------------------------------------------------
# repo setup
# --------------------------------------------------------------------------

def ensure_clone(repo):
    """Clone the repo once; reuse it for every candidate from that repo."""
    name = repo.replace("/", "__")
    path = WORKDIR / name
    if path.exists():
        return path
    log(f"  cloning {repo} (one time)")
    code, out = run(
        ["git", "clone", f"https://github.com/{repo}.git", str(path)],
        timeout=600,
    )
    if code != 0:
        log(f"  CLONE FAILED: {out[:400]}")
        return None
    return path


def ensure_venv(repo):
    """Create one virtualenv per repo."""
    name = repo.replace("/", "__")
    venv = WORKDIR / f"{name}__venv"
    if venv_python(venv).exists():
        return venv
    log(f"  creating venv for {repo}")
    code, out = run([sys.executable, "-m", "venv", str(venv)], timeout=300)
    if code != 0:
        log(f"  VENV FAILED: {out[:400]}")
        return None
    py = venv_python(venv)
    run([str(py), "-m", "pip", "install", "--quiet", "--upgrade", "pip"], timeout=300)
    code, out = run([str(py), "-m", "pip", "install", "--quiet", "pytest"], timeout=300)
    if code != 0:
        log(f"  PYTEST INSTALL FAILED: {out[:400]}")
        return None
    return venv


def git_reset(repo_path, ref):
    """Hard reset the working tree to a given commit, discarding everything."""
    run(["git", "checkout", "--", "."], cwd=repo_path, timeout=120)
    run(["git", "clean", "-fdq"], cwd=repo_path, timeout=120)
    code, out = run(["git", "checkout", "--force", ref], cwd=repo_path, timeout=180)
    return code == 0, out


def install_project(py, repo_path):
    """Install the project itself so its imports resolve."""
    code, out = run(
        [str(py), "-m", "pip", "install", "--quiet", "--no-build-isolation", "-e", "."],
        cwd=repo_path,
        timeout=INSTALL_TIMEOUT,
    )
    if code != 0:
        # fall back to a normal editable install if --no-build-isolation fails
        code, out = run(
            [str(py), "-m", "pip", "install", "--quiet", "-e", "."],
            cwd=repo_path,
            timeout=INSTALL_TIMEOUT,
        )
    return code == 0, out


def run_tests(py, repo_path, test_files):
    """
    Run pytest on just the PR's test files.
    Returns (status, output) where status is one of:
      'pass'       - all tests passed
      'fail'       - at least one test failed (what we want pre-fix)
      'collect'    - pytest could not even import/collect the tests
      'notests'    - no tests were found
      'error'      - something else went wrong
    """
    existing = [f for f in test_files if (repo_path / f).exists()]
    if not existing:
        return "notests", "none of the PR's test files exist at this commit"

    code, out = run(
        [str(py), "-m", "pytest", "-x", "-q", "--no-header", *existing],
        cwd=repo_path,
        timeout=TEST_TIMEOUT,
    )

    if "TIMEOUT" in out and code == -1:
        return "error", out
    if code == 0:
        return "pass", out
    if code == 5:
        return "notests", out
    if "ERROR collecting" in out or "ImportError" in out or "ModuleNotFoundError" in out:
        return "collect", out
    if code == 1:
        return "fail", out
    return "error", out


# --------------------------------------------------------------------------
# the oracle
# --------------------------------------------------------------------------

def validate(row, repo_path, py):
    """
    Apply the fail-to-pass oracle to one candidate.
    Returns (verdict, reason, detail) where verdict is 'validated' or 'dropped'.
    """
    merge = row["merge_commit"]
    tests = [t.strip() for t in row["test_files"].split(";") if t.strip()]
    if not tests:
        return "dropped", "no_test_files", ""

    # ---- step 1: pre-fix code + new tests -> expect FAIL ----
    ok, out = git_reset(repo_path, f"{merge}~1")
    if not ok:
        return "dropped", "checkout_failed_prefix", out[:300]

    ok, out = install_project(py, repo_path)
    if not ok:
        return "dropped", "install_failed_prefix", out[-400:]

    # bring the PR's tests back in, without the source fix
    code, out = run(["git", "checkout", merge, "--", *tests],
                    cwd=repo_path, timeout=120)
    if code != 0:
        return "dropped", "could_not_copy_tests", out[:300]

    status_pre, out_pre = run_tests(py, repo_path, tests)

    if status_pre == "pass":
        # tests pass without the fix -> this PR does not expose a bug
        return "dropped", "tests_pass_before_fix", ""
    if status_pre == "notests":
        return "dropped", "no_tests_collected", ""
    if status_pre == "error":
        return "dropped", "error_running_tests_prefix", out_pre[-400:]
    # 'fail' and 'collect' both continue; 'collect' is flagged below

    # ---- step 2: fixed code -> expect PASS ----
    ok, out = git_reset(repo_path, merge)
    if not ok:
        return "dropped", "checkout_failed_postfix", out[:300]

    ok, out = install_project(py, repo_path)
    if not ok:
        return "dropped", "install_failed_postfix", out[-400:]

    status_post, out_post = run_tests(py, repo_path, tests)

    if status_post != "pass":
        return "dropped", f"tests_not_passing_after_fix({status_post})", out_post[-400:]

    # both expectations held
    reason = "fail_to_pass" if status_pre == "fail" else "fail_to_pass_via_collection_error"
    return "validated", reason, ""


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="only process the first N candidates")
    ap.add_argument("--repo", help="only process one repo, e.g. pallets/click")
    args = ap.parse_args()

    if not CANDIDATES.exists():
        sys.exit(f"{CANDIDATES} not found - run the mining script first.")

    WORKDIR.mkdir(exist_ok=True)

    with CANDIDATES.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    if args.repo:
        rows = [r for r in rows if r["repo"] == args.repo]
    if args.limit:
        rows = rows[: args.limit]

    # resume: skip anything already recorded
    done = set()
    for path in (VALIDATED, DROPS):
        if path.exists():
            with path.open(newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    done.add((r["repo"], r["pr_number"]))

    validated, drops = [], []
    started = time.time()

    for i, row in enumerate(rows, 1):
        key = (row["repo"], row["pr_number"])
        if key in done:
            continue

        log(f"\n[{i}/{len(rows)}] {row['repo']} #{row['pr_number']}: {row['title'][:60]}")

        repo_path = ensure_clone(row["repo"])
        venv = ensure_venv(row["repo"])
        if repo_path is None or venv is None:
            drops.append({**row, "reason": "setup_failed", "detail": ""})
            continue

        py = venv_python(venv)
        verdict, reason, detail = validate(row, repo_path, py)
        log(f"  -> {verdict}: {reason}")

        record = {**row, "reason": reason, "detail": detail.replace("\n", " ")[:300]}
        (validated if verdict == "validated" else drops).append(record)

        # write after every candidate so nothing is lost on a crash
        write_csv(VALIDATED, validated)
        write_csv(DROPS, drops)

    elapsed = (time.time() - started) / 60
    log(f"\n{'='*60}")
    log(f"Done in {elapsed:.1f} min")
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
    # merge, keeping one entry per PR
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