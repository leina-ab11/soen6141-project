#!/usr/bin/env python3
"""
Build a screening worksheet from the validated instances.

Screening is selection rule (4): keep only pull requests that fix
incorrect behaviour, and drop features, refactors, dependency bumps,
test-only changes and merges. The oracle cannot do this for us — in
Python it silently accepts non-bug PRs — so it is done by hand.

This script does the fetching so the judgement can happen in a
spreadsheet instead of 60-odd browser tabs. For every validated
instance it pulls the PR body and the title of any issue the body
closes, and writes one row per instance with two blank columns for
you to fill in:

    verdict   keep | drop
    why       a short reason, required for every drop

Output: data/screening/screening_verdicts_frozen.csv

Usage:
  python src/screening/build_screening_worksheet.py
  python src/screening/build_screening_worksheet.py --lang python
"""

import argparse
import csv
import os
import re
import sys
import time

import requests
from dotenv import load_dotenv

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


load_dotenv()

TOKEN = os.environ.get("GITHUB_TOKEN")
if not TOKEN:
    sys.exit("GITHUB_TOKEN not set. Put it in .env as GITHUB_TOKEN=... (no spaces).")

HEADERS = {"Authorization": f"token {TOKEN}",
           "Accept": "application/vnd.github+json"}

SOURCES = [("python", str(ROOT / "data/validation/validated_python.csv")), ("csharp", str(ROOT / "data/validation/validated_csharp_pass1.csv"))]
OUTFILE = str(ROOT / "data/screening/screening_verdicts_frozen.csv")
BODY_CHARS = 1200

# "Fixes #123", "closes #45", "resolves gh-7"
CLOSES_RE = re.compile(
    r"\b(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)\b[:\s]*#(\d+)", re.IGNORECASE
)
# any bare #123 reference, as a fallback
REF_RE = re.compile(r"#(\d+)")


def get(url):
    """GET with rate-limit backoff. Returns the decoded body, or None."""
    while True:
        r = requests.get(url, headers=HEADERS)
        if r.status_code == 403 and "rate limit" in r.text.lower():
            print("  rate limited, sleeping 60s", flush=True)
            time.sleep(60)
            continue
        if r.status_code != 200:
            return None
        return r.json()


def clean(text, limit):
    """Flatten a PR body to one line of plain-ish text."""
    if not text:
        return ""
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)   # html comments
    text = re.sub(r"```.*?```", " [code] ", text, flags=re.DOTALL)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def linked_issue(repo, body):
    """Title of the issue this PR closes, if the body names one."""
    m = CLOSES_RE.search(body or "") or REF_RE.search(body or "")
    if not m:
        return "", ""
    num = m.group(1)
    data = get(f"https://api.github.com/repos/{repo}/issues/{num}")
    if not data:
        return num, ""
    return num, clean(data.get("title", ""), 160)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["python", "csharp"],
                    help="only one language")
    args = ap.parse_args()

    rows = []
    for lang, path in SOURCES:
        if args.lang and lang != args.lang:
            continue
        if not os.path.exists(path):
            print(f"skipping {path} (not found)")
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            instances = list(csv.DictReader(fh))
        print(f"\n{lang}: {len(instances)} instances from {path}")

        for i, inst in enumerate(instances, 1):
            repo, num = inst["repo"], inst["pr_number"]
            print(f"  [{i}/{len(instances)}] {repo} #{num}   ", end="\r", flush=True)

            pr = get(f"https://api.github.com/repos/{repo}/pulls/{num}")
            body = clean(pr.get("body") if pr else "", BODY_CHARS)
            issue_num, issue_title = linked_issue(repo, pr.get("body") if pr else "")

            rows.append({
                "lang": lang,
                "repo": repo,
                "pr_number": num,
                "title": inst["title"],
                "body": body,
                "closes_issue": issue_num,
                "issue_title": issue_title,
                "source_files": inst.get("source_files", ""),
                "lines_changed": inst.get("source_lines_changed", ""),
                "url": inst.get("url", ""),
                "verdict": "",          # keep | drop  <- you fill this
                "why": "",              # required for every drop
            })
        print(f"  done{' ' * 40}")

    if not rows:
        print("Nothing to screen.")
        return

    # group by language then repo, so similar PRs are judged together
    rows.sort(key=lambda r: (r["lang"], r["repo"], int(r["pr_number"])))

    with open(OUTFILE, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    print(f"\n{len(rows)} rows -> {OUTFILE}")
    print("\nFill in 'verdict' (keep/drop) and 'why' for each row.")
    print("Drop: features, refactors, dependency bumps, test-only changes,")
    print("      merges, backports, docs. Keep: fixes to wrong behaviour.")
    print("Then run:  python src/screening/apply_screening.py")


if __name__ == "__main__":
    main()
