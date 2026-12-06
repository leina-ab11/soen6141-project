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

RECALIBRATED for .NET repositories, and why - the weights below were set
before any result was looked at:

  * NLog, FluentAssertions, MediatR and Dapper keep NO in-repo changelog;
    they publish release notes through GitHub Releases. The changelog
    wording carried weight 2 and is simply absent for all of them, which
    collapsed every instance to a tie. So when there is no changelog the
    tool now gathers the diff and the issue body instead of guessing.

  * A documentation change is now NEUTRAL, not evidence of a feature. In
    these projects the docs cover configuration, so a doc change
    accompanies a fix to configurable behaviour as readily as a new
    capability. Treating it as a feature signal cancelled out explicit
    fix wording like "no longer throws".

  * The linked issue now carries weight 2, not 1. It is written by the
    reporter BEFORE any fix exists, so it is the only pre-fix evidence
    available, and the screening question is exactly "was something
    behaving wrongly".

Usage:
    python src/screening/gather_screening_evidence.py validated_csharp_v2.csv
    python src/screening/gather_screening_evidence.py validated_csharp_v2.csv --out evidence.md
"""

import argparse
import csv
import os
import re
import sys
import time

import requests

CHANGELOG = re.compile(r"(CHANGES|CHANGELOG|RELEASE[-_]?NOTES)\.(md|rst|txt)$", re.I)
# A newly added public/protected member - C# or Python.
NEW_MEMBER = re.compile(
    r"^\s*(?:public|protected)\s+(?!override|partial\s+class)[\w<>\[\],?\s]+?"
    r"\s(\w+)\s*[({=]|^\s*def\s+(?!_)(\w+)\s*\(")
# A test method name, which in these repos reads as a sentence.
TEST_NAME = re.compile(
    r"(?:public\s+(?:async\s+)?(?:Task|void)\s+(\w+)\s*\(|def\s+(test_\w+)\s*\()")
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
        "source_diff": [],
        "new_tests": [],
        "new_members": [],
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
            if patch:
                out["source_diff"].append((name, patch))
            # A PR that ADDS a public member is usually offering something
            # new; one that only rewrites existing lines is usually
            # correcting behaviour. Weak on its own, useful beside the issue.
            for line in patch.splitlines():
                if not line.startswith("+") or line.startswith("+++"):
                    continue
                m = NEW_MEMBER.search(line[1:])
                if m:
                    out["new_members"].append(m.group(0).strip())

    # Test NAMES are unusually informative in these repos - they are written
    # as sentences ("Should_return_unconfigured_license_for_missing_key").
    for f in files:
        name = f.get("filename", "")
        if "test" not in name.lower() and "spec" not in name.lower():
            continue
        for line in (f.get("patch", "") or "").splitlines():
            if not line.startswith("+") or line.startswith("+++"):
                continue
            m = TEST_NAME.search(line[1:])
            if m:
                out["new_tests"].append(m.group(1))

    # linked issue, from the usual closing keywords
    m = re.search(r"(?:closes|fixes|resolves)\s+#(\d+)", out["body"], re.I)
    out["issue"] = None
    if m:
        try:
            iss = get(f"https://api.github.com/repos/{repo}/issues/{m.group(1)}",
                      headers).json()
            out["issue"] = (m.group(1), iss.get("title", ""),
                            (iss.get("body") or "")[:900])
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
        reasons.append("no in-repo changelog in this project — the diff and the "
                       "issue below are the evidence")

    if FIX_WORDS.search(ev["title"]):
        fix += 1
        reasons.append(f'title reads as a fix: "{ev["title"][:70]}"')
    if FEATURE_WORDS.search(ev["title"]):
        feat += 1
        reasons.append(f'title reads as an addition: "{ev["title"][:70]}"')

    if ev["docs_touched"]:
        # NEUTRAL by design: see the recalibration note at the top. In these
        # projects the docs cover configuration, so this tracks a change in
        # user-visible behaviour of either kind.
        reasons.append(f"documentation changed ({len(ev['docs_touched'])} file(s)) "
                       "— neutral in these repos, the docs cover configuration")

    # The linked issue is written by a REPORTER, before any fix exists, so
    # its wording is good evidence of whether something was actually wrong.
    if ev["issue"]:
        num, itext, ibody = ev["issue"]
        reasons.append(f'linked issue #{num}: "{itext[:90]}"')
        both = f"{itext}\n{ibody}"
        if FIX_WORDS.search(both) or re.search(
                r"\b(is not|isn't|does not|doesn't|should (be|not)|unexpected|"
                r"error|bug|but it|instead of|expected|actual|reproduce|throws?)\b",
                both, re.I):
            fix += 2          # weight 2: the only PRE-FIX evidence there is
            reasons.append("  the reporter describes something behaving wrongly "
                           "(weight 2 - written before any fix existed)")
        elif FEATURE_WORDS.search(both):
            feat += 2
            reasons.append("  the reporter asks for something new (weight 2)")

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
               ""]

        # The reporter's own words. With no changelog this is the best
        # evidence there is, so it is quoted rather than merely scored.
        if ev["issue"] and ev["issue"][2].strip():
            md += ["**the reporter wrote** (issue "
                   f"#{ev['issue'][0]}):", ""]
            for line in ev["issue"][2].strip().splitlines()[:14]:
                md.append(f"> {line}")
            md.append("")

        if ev["new_members"]:
            md += ["public members ADDED by this PR "
                   "(a new capability usually adds one; a fix usually does not):", ""]
            for mem in ev["new_members"][:6]:
                md.append(f"- `{mem}`")
            md.append("")

        if ev["new_tests"]:
            md += ["tests added — in these repos the names read as sentences, "
                   "so they say what the author thought they were doing:", ""]
            for t in ev["new_tests"][:8]:
                md.append(f"- `{t}`")
            md.append("")

        # The diff itself. The question "did this correct behaviour or add
        # behaviour" is usually answerable from it in a few seconds.
        if ev["source_diff"]:
            md += ["the change to the source:", ""]
            budget = 2600
            for name, patch in ev["source_diff"][:2]:
                chunk = patch[:budget]
                md += [f"`{name}`", "", "```diff", chunk.rstrip(),
                       ("\n... diff truncated ..." if len(patch) > budget else ""),
                       "```", ""]
                budget -= len(chunk)
                if budget <= 0:
                    break

        md += [f"https://github.com/{repo}/pull/{num}", "",
               "my verdict: ______    reason: ______________________________",
               "", "---", ""]
        time.sleep(0.2)

    open(args.out, "w", encoding="utf-8").write("\n".join(md))
    print(f"\n-> {args.out}")
    print(f"   suggestions: {counts['keep']} keep, {counts['drop']} drop, "
          f"{counts['UNDECIDED']} undecided")
    print("   The undecided ones are where your judgement actually matters.")


if __name__ == "__main__":
    main()
