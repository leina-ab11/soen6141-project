#!/usr/bin/env python3
"""
Mine candidate bug-fix pull requests for the Python arm of the benchmark.

Queries the GitHub API for merged pull requests in the configured
repositories and keeps those that touch at least one test file and at least
one non-test source file, with no more than 50 source lines changed. The
output is a list of CANDIDATES: each is a possible bug, not a confirmed one.
Validation against the fail-to-pass oracle happens next, in
src/validation/validate_candidates_python.py, and manual screening after that.

Needs GITHUB_TOKEN in .env (see .env.example).

    python src/mining/mine_prs_python.py
    python src/mining/mine_prs_python.py --help

Writes data/candidates/candidates_python.csv by default. Run with no
arguments to reproduce the committed candidate file; the options exist so the
arm can be extended without touching it.
"""

import argparse
import os, csv, time, requests
import sys
from datetime import datetime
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

REPOS = ["pallets/click", "arrow-py/arrow", "encode/httpx",
         "Textualize/rich", "psf/requests"]

SINCE = datetime(2026, 1, 1)
OUTFILE = "data/candidates/candidates_python.csv"
MAX_SOURCE_LINES = 50


def get(url, **params):
    while True:
        r = requests.get(url, headers=HEADERS, params=params)
        if r.status_code == 403 and "rate limit" in r.text.lower():
            print("  rate limited, sleeping 60s")
            time.sleep(60)
            continue
        r.raise_for_status()
        return r

def merged_prs(repo):
    page = 1
    while True:
        r = get(f"https://api.github.com/repos/{repo}/pulls",
                state="closed", sort="updated", direction="desc",
                per_page=100, page=page)
        prs = r.json()
        if not prs:
            return
        for pr in prs:
            updated = datetime.strptime(pr["updated_at"], "%Y-%m-%dT%H:%M:%SZ")
            if updated < SINCE:
                return  # everything after this is older too
            if not pr.get("merged_at"):
                continue
            merged = datetime.strptime(pr["merged_at"], "%Y-%m-%dT%H:%M:%SZ")
            if merged < SINCE:
                continue  # old PR with recent activity; skip it, keep going
            yield pr
        page += 1

def classify(repo, pr):
    files = get(f"https://api.github.com/repos/{repo}/pulls/{pr['number']}/files",
                per_page=100).json()
    test_files, src_files, src_lines = [], [], 0
    for f in files:
        name = f["filename"]
        if not name.endswith(".py"):
            continue
        if "test" in name.lower():
            test_files.append(name)
        else:
            src_files.append(name)
            src_lines += f.get("additions", 0) + f.get("deletions", 0)
    return test_files, src_files, src_lines

def main():
    global SINCE
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n")[0])
    ap.add_argument("--since", default=SINCE.strftime("%Y-%m-%d"),
                    help="earliest merge date, YYYY-MM-DD (default 2026-01-01)")
    ap.add_argument("--repo", action="append", metavar="OWNER/NAME",
                    help="mine this repository instead of the built-in list; "
                         "repeat for several")
    ap.add_argument("--out", default=OUTFILE,
                    help=f"where to write the candidates (default {OUTFILE}). "
                         "Use a different file to extend the arm without "
                         "touching the frozen one.")
    args = ap.parse_args()
    SINCE = datetime.strptime(args.since, "%Y-%m-%d")
    repos = args.repo or REPOS

    rows = []
    for repo in repos:
        repo = repo.strip().lstrip("~")  # cleans stray characters
        print(f"\n{repo}")
        kept = 0
        try:
            for pr in merged_prs(repo):
                try:
                    tests, src, lines = classify(repo, pr)
                except requests.exceptions.HTTPError as e:
                    print(f"  skipping PR #{pr['number']}: {e}")
                    continue
                if not tests or not src or lines > MAX_SOURCE_LINES:
                    continue
                rows.append({
                    "repo": repo,
                    "pr_number": pr["number"],
                    "title": pr["title"][:120],
                    "merged_at": pr["merged_at"],
                    "merge_commit": pr["merge_commit_sha"],
                    "test_files": "; ".join(tests),
                    "source_files": "; ".join(src),
                    "source_lines_changed": lines,
                    "url": pr["html_url"],
                })
                kept += 1
        except requests.exceptions.HTTPError as e:
            print(f"  ERROR, skipping repo: {e}")
        print(f"  kept {kept}")

    if not rows:
        print("No candidates found.")
        return

    out_path = args.out if os.path.isabs(args.out) else str(ROOT / args.out)
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    print(f"\nTotal: {len(rows)} candidates -> {args.out}")
    for repo in sorted({r["repo"] for r in rows}):
        print(f"  {repo}: {sum(1 for r in rows if r['repo'] == repo)}")


if __name__ == "__main__":
    main()