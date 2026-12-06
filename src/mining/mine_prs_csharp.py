#!/usr/bin/env python3
"""
Mine candidate bug-fix PRs from C# (.NET) repositories.

Same logic as the Python miner, adapted for C#:
  - source files are .cs outside test projects
  - test files are .cs inside test projects (xUnit / NUnit / MSTest)
  - also records whether the repo pins an SDK via global.json, which
    matters for whether an old commit will still build

Writes data/candidates/candidates_csharp_pass1.csv with the same columns as the Python
data/candidates/candidates_python.csv, plus `lang`, so the two stay separate but parallel.

Usage:
  python src/mining/mine_prs_csharp.py
  python src/mining/mine_prs_csharp.py --since 2025-06-01     # widen if counts are thin
"""

import argparse
import csv
import os
import sys
import re
import time
from datetime import datetime

import requests
from dotenv import load_dotenv

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


load_dotenv()

TOKEN = os.environ.get("GITHUB_TOKEN")
if not TOKEN:
    sys.exit("GITHUB_TOKEN not set. Put it in .env as GITHUB_TOKEN=... (no spaces); see .env.example.")
HEADERS = {"Authorization": f"token {TOKEN}",
           "Accept": "application/vnd.github+json"}

REPOS = [
    "FluentValidation/FluentValidation",   # validation library, xUnit
    "App-vNext/Polly",                     # resilience library, xUnit
    "serilog/serilog",                     # logging, xUnit
    "AutoMapper/AutoMapper",               # object mapping, xUnit
]

MAX_SOURCE_LINES = 50
OUTFILE = str(ROOT / "data/candidates/candidates_csharp_pass1.csv")   # default; --out overrides

# A .cs file is a test file if its path looks like a test project.
# .NET convention is strong here: Foo.Tests/ , FooTests.cs , *.Test.cs
TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|specs?)(/|$)"          # a tests/ or test/ directory
    r"|\.(tests?|specs?)(/|\.)"           # Foo.Tests/ or Foo.Test.cs
    r"|tests?\.cs$"                       # FooTests.cs / FooTest.cs
    r"|spec\.cs$",
    re.IGNORECASE,
)

# Generated or non-behavioral files we never want to treat as source.
SKIP_SOURCE_RE = re.compile(
    r"(^|/)(obj|bin)/"
    r"|\.designer\.cs$"
    r"|assemblyinfo\.cs$"
    r"|globalusings?\.cs$",
    re.IGNORECASE,
)


def get(url, **params):
    """
    GET with rate-limit backoff AND a request timeout.

    Without a timeout, requests waits forever on a stalled connection -
    which is what made earlier mining runs appear to hang indefinitely.
    A stalled request is retried rather than killing the whole run.
    """
    attempt = 0
    while True:
        try:
            r = requests.get(url, headers=HEADERS, params=params, timeout=30)
        except requests.exceptions.RequestException as e:
            attempt += 1
            if attempt > 5:
                raise
            wait = min(60, 5 * attempt)
            print(f"  network issue ({type(e).__name__}), retry {attempt}/5 in {wait}s",
                  flush=True)
            time.sleep(wait)
            continue
        attempt = 0
        if r.status_code == 403 and "rate limit" in r.text.lower():
            print("  rate limited, sleeping 60s", flush=True)
            time.sleep(60)
            continue
        r.raise_for_status()
        return r


def merged_prs(repo, since):
    """Yield merged PRs newer than `since`, newest first."""
    page = 1
    while True:
        r = get(f"https://api.github.com/repos/{repo}/pulls",
                state="closed", sort="updated", direction="desc",
                per_page=100, page=page)
        prs = r.json()
        if not prs:
            return
        print(f"  ...page {page}, {len(prs)} PRs", flush=True)
        for pr in prs:
            updated = datetime.strptime(pr["updated_at"], "%Y-%m-%dT%H:%M:%SZ")
            if updated < since:
                return                      # everything after this is older
            if not pr.get("merged_at"):
                continue
            merged = datetime.strptime(pr["merged_at"], "%Y-%m-%dT%H:%M:%SZ")
            if merged < since:
                continue                    # old PR with recent comments
            yield pr
        page += 1


def classify(repo, pr):
    """Split the PR's .cs files into tests and source, and count source churn."""
    files = get(f"https://api.github.com/repos/{repo}/pulls/{pr['number']}/files",
                per_page=100).json()
    tests, sources, lines = [], [], 0
    for f in files:
        name = f["filename"]
        if not name.endswith(".cs"):
            continue
        if TEST_PATH_RE.search(name):
            tests.append(name)
        elif not SKIP_SOURCE_RE.search(name):
            sources.append(name)
            lines += f.get("additions", 0) + f.get("deletions", 0)
    return tests, sources, lines


def has_global_json(repo):
    """
    A global.json pins the .NET SDK version. Repos that have one are much
    more likely to build at an old commit, which is worth knowing before
    committing to a repo.
    """
    r = requests.get(f"https://api.github.com/repos/{repo}/contents/global.json",
                     headers=HEADERS)
    return r.status_code == 200


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-01-01",
                    help="earliest merge date, YYYY-MM-DD (default 2026-01-01)")
    ap.add_argument("--repo", action="append", metavar="OWNER/NAME",
                    help="mine this repository instead of the built-in list; "
                         "repeat for several")
    ap.add_argument("--out", default=OUTFILE,
                    help="where to write the candidates (default "
                         "candidates_csharp_pass1.csv). Use a different file to "
                         "extend the benchmark without touching the frozen one.")
    args = ap.parse_args()
    since = datetime.strptime(args.since, "%Y-%m-%d")

    repos = args.repo or REPOS
    rows = []
    for repo in repos:
        repo = repo.strip().lstrip("~")
        pinned = has_global_json(repo)
        print(f"\n{repo}  (global.json: {'yes' if pinned else 'no'})")
        kept = 0
        try:
            for pr in merged_prs(repo, since):
                try:
                    tests, sources, lines = classify(repo, pr)
                except requests.exceptions.HTTPError as e:
                    print(f"  skipping PR #{pr['number']}: {e}")
                    continue
                if not tests or not sources or lines > MAX_SOURCE_LINES:
                    continue
                rows.append({
                    "lang": "csharp",
                    "repo": repo,
                    "pr_number": pr["number"],
                    "title": pr["title"][:120],
                    "merged_at": pr["merged_at"],
                    "merge_commit": pr["merge_commit_sha"],
                    "test_files": "; ".join(tests),
                    "source_files": "; ".join(sources),
                    "source_lines_changed": lines,
                    "sdk_pinned": "yes" if pinned else "no",
                    "url": pr["html_url"],
                })
                kept += 1
        except requests.exceptions.HTTPError as e:
            print(f"  ERROR, skipping repo: {e}")
        print(f"  kept {kept}")

    if not rows:
        print("\nNo candidates found. Try --since 2025-06-01 to widen the window.")
        return

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    print(f"\nTotal: {len(rows)} candidates -> {OUTFILE}")
    for repo in sorted({r["repo"] for r in rows}):
        n = sum(1 for r in rows if r["repo"] == repo)
        pinned = next(r["sdk_pinned"] for r in rows if r["repo"] == repo)
        print(f"  {n:3d}  {repo}  (sdk pinned: {pinned})")


if __name__ == "__main__":
    main()
