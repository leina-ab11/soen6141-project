#!/usr/bin/env python3
"""
Gather the evidence needed to screen candidates, so the human decision is
made from facts rather than from a vibe.

For each candidate it collects, from GitHub:

  * the changelog entry the PR added, if the project keeps a changelog
  * how that entry is WORDED - projects classify their own changes, and
    "Fix X" / "X no longer Y" means a defect while "Add X" / "X now does Y"
    means a change
  * whether documentation files were touched (features get documented)
  * the linked issue title, if any
  * the shape of the diff

It then prints a SUGGESTED verdict with the evidence behind it. The
suggestion is not the decision. A human reads the evidence and decides,
which is the whole point of the screening stage.

Usage:
    python screen_evidence.py validated_csharp_v2.csv
    python screen_evidence.py validated_csharp_v2.csv --out evidence.md
"""

import argparse
import csv
import os
import re
import sys
import time

import requests

CHANGELOG = re.compile(r"(CHANGES|CHANGELOG|RELEASE[-_]?NOTES)\.(md|rst|txt)$", re.I)
DOCS = re.compile(r"(^|/)docs?/|\.(md|rst)$", re.I)

# How projects word a DEFECT being corrected.
FIX_WORDS = re.compile(
    r"\b(fix(e[sd])?|no longer|incorrect(ly)?|wrong|fail(s|ed)? to|"
    r"crash(es|ed)?|regression|broken|does not work|returned the wrong|"
    r"was not|were not|would not)\b", re.I)

# How projects word a CHANGE or ADDITION.
FEATURE_WORDS = re.compile(
    r"\b(add(s|ed)?|new|support(s|ed)? for|allow(s|ed)?|introduce[sd]?|"
    r"now (returns?|accepts?|lists?|uses?|includes?|reports?|marks?)|"
    r"deprecat(e|es|ed)|expose[sd]?|enable[sd]?|rename[sd]?|refactor)\b", re.I)


def token():
    try:
        env = open(".env", encoding="utf-8").read()
    except OSError:
        sys.exit(".env not found - run this in the project folder")
    m = re.search(r"^GITHUB_TOKEN=(\S+)", env, re.M)
    if not m:
        sys.exit("GITHUB_TOKEN missing or empty in .env (no spaces around '=')")
    return m.group(1)


def get(url, headers, **params):
    for attempt in range(5):
        try:
            r = requests.get(url, headers=headers, params=params, timeout=30)
        except requests.exceptions.RequestException:
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code == 403 and "rate limit" in r.text.lower():
            time.sleep(60)
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"gave up on {url}")


def evidence(repo, number, headers):
    """Collect the facts for one PR."""
    pr = get(f"https://api.github.com/repos/{repo}/pulls/{number}", headers).json()
    files = get(f"https://api.github.com/repos/{repo}/pulls/{number}/files",
                headers, per_page=100).json()

    out = {
        "title": pr.get("title", ""),
        "body": (pr.get("body") or "")[:1500],
        "changelog": [],
        "docs_touched": [],
        "test_only": True,
        "source_files": [],
        "additions": pr.get("additions", 0),
        "deletions": pr.get("deletions", 0),
    }

    for f in files:
        name = f.get("filename", "")
        patch = f.get("patch", "") or ""
        if CHANGELOG.search(name):
            for line in patch.splitlines():
                if line.startswith("+") and not line.startswith("+++"):
                    t = line[1:].strip(" -*")
                    if len(t) > 15:
                        out["changelog"].append(t)
        elif DOCS.search(name):
            out["docs_touched"].append(name)
        elif name.endswith((".py", ".cs")) and "test" not in name.lower():
            out["source_files"].append(name)
            out["test_only"] = False

    # linked issue, from the usual closing keywords
    m = re.search(r"(?:closes|fixes|resolves)\s+#(\d+)", out["body"], re.I)
    out["issue"] = None
    if m:
        try:
            iss = get(f"https://api.github.com/repos/{repo}/issues/{m.group(1)}",
                      headers).json()
            out["issue"] = (m.group(1), iss.get("title", ""))
        except Exception:
            pass
    return out


def suggest(ev):
    """Return (verdict, confidence, reasons[]). A suggestion, not a decision."""
    reasons = []
    fix = feat = 0

    text = " ".join(ev["changelog"])
    if text:
        if FIX_WORDS.search(text):
            fix += 2
            reasons.append(f'changelog is worded as a correction: "{text[:110]}"')
        if FEATURE_WORDS.search(text):
            feat += 2
            reasons.append(f'changelog is worded as an addition/change: "{text[:110]}"')
        if not FIX_WORDS.search(text) and not FEATURE_WORDS.search(text):
            reasons.append(f'changelog entry is ambiguous: "{text[:110]}"')
    else:
        reasons.append("no changelog entry found — decide from the diff and issue")

    if FIX_WORDS.search(ev["title"]):
        fix += 1
        reasons.append(f'title reads as a fix: "{ev["title"][:70]}"')
    if FEATURE_WORDS.search(ev["title"]):
        feat += 1
        reasons.append(f'title reads as an addition: "{ev["title"][:70]}"')

    if ev["docs_touched"]:
        feat += 1
        reasons.append(f"documentation changed ({len(ev['docs_touched'])} file(s)) — "
                       "usually means new capability")

    # The linked issue is written by a REPORTER, before any fix exists, so
    # its wording is good evidence of whether something was actually wrong.
    if ev["issue"]:
        num, itext = ev["issue"]
        reasons.append(f'linked issue #{num}: "{itext[:80]}"')
        if FIX_WORDS.search(itext) or re.search(
                r"\b(is not|isn't|does not|doesn't|should (be|not)|unexpected|"
                r"error|bug|but it|instead of)\b", itext, re.I):
            fix += 1
            reasons.append("  the issue describes something behaving wrongly")
        elif FEATURE_WORDS.search(itext):
            feat += 1
            reasons.append("  the issue asks for something new")

    if ev["test_only"]:
        feat += 2
        reasons.append("no non-test source files changed")

    # Only commit to a verdict when the evidence is clear. A margin of one
    # is a coin toss dressed up as an answer, and these go to a human.
    margin = abs(fix - feat)
    if margin >= 2:
        v, c = ("keep" if fix > feat else "drop"), "clear"
    else:
        v, c = "UNDECIDED", ("evidence is mixed — read the diff"
                             if margin else "no decisive signal")
    return v, c, reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", help="CSV with repo and pr_number columns")
    ap.add_argument("--out", default="screening_evidence.md")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()

    headers = {"Authorization": f"token {token()}",
               "Accept": "application/vnd.github+json"}

    rows = list(csv.DictReader(open(args.candidates, newline="", encoding="utf-8")))
    if args.limit:
        rows = rows[: args.limit]

    md = ["# Screening evidence", "",
          f"{len(rows)} candidates from `{args.candidates}`.", "",
          "The suggestion below is **not the decision**. Each entry shows the",
          "project's own changelog wording, whether docs changed, and the linked",
          "issue. Read those, then record YOUR verdict in the screening sheet.",
          "",
          "Rule used: a project that keeps a changelog has already classified its",
          "own changes. \"Fix X\" and \"X no longer Y\" describe a defect. \"Add X\"",
          "and \"X now does Y\" describe a change. Where the changelog is silent or",
          "ambiguous, the entry is marked UNDECIDED and needs reading.", "", "---", ""]

    counts = {"keep": 0, "drop": 0, "UNDECIDED": 0}
    for n, r in enumerate(rows, 1):
        repo, num = r["repo"], str(r["pr_number"]).strip()
        print(f"[{n}/{len(rows)}] {repo}#{num}", flush=True)
        try:
            ev = evidence(repo, num, headers)
        except Exception as e:
            md += [f"### {n}. {repo}#{num}", "", f"could not fetch: {e}", ""]
            continue
        v, c, reasons = suggest(ev)
        counts[v] = counts.get(v, 0) + 1
        md += [f"### {n}. {repo}#{num} — suggestion: **{v}** ({c})", "",
               f"**{ev['title']}**", ""]
        if ev["changelog"]:
            md.append("changelog entry added by this PR:")
            for c2 in ev["changelog"][:3]:
                md.append(f"> {c2}")
            md.append("")
        md.append("evidence:")
        for why in reasons:
            md.append(f"- {why}")
        md += ["",
               f"`{ev['additions']}+/{ev['deletions']}-` across "
               f"{len(ev['source_files'])} source file(s)"
               + (f", {len(ev['docs_touched'])} doc file(s)" if ev["docs_touched"] else ""),
               "",
               f"https://github.com/{repo}/pull/{num}", "",
               "my verdict: ______    reason: ______________________________", "", "---", ""]
        time.sleep(0.2)

    open(args.out, "w", encoding="utf-8").write("\n".join(md))
    print(f"\n-> {args.out}")
    print(f"   suggestions: {counts['keep']} keep, {counts['drop']} drop, "
          f"{counts['UNDECIDED']} undecided")
    print("   The undecided ones are where your judgement actually matters.")


if __name__ == "__main__":
    main()
