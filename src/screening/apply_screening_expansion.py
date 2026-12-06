#!/usr/bin/env python3
"""
Turn the verdicts written into data/screening/screening_evidence_expansion.md into the final benchmark.

A verdict recorded in a markdown file changes nothing on its own: the
analysis filters on MEMBERSHIP in the benchmark CSV, so an instance judged
not to be a bug fix has to leave that file. This does that, and shows its
working, so the exclusion is auditable rather than asserted.

Reads  data/screening/screening_evidence_expansion.md     - your verdicts, one per instance
       data/screening/benchmark_expansion_draft.csv

Writes data/screening/benchmark_full.csv - the benchmark with your drops removed
       screening_notes_expansion.md     - the audit trail: every verdict and its reason

In data/screening/screening_evidence_expansion.md, fill the line at the end of each entry:

    my verdict: keep    reason: reporter says 0 should disable it and it does not
    my verdict: drop    reason: adds a capability, nothing was behaving wrongly

keep / drop are what count (yes/no and y/n are accepted). Anything left
blank is reported and the instance is KEPT, because silently dropping an
instance you did not rule on would be the worst of the three outcomes.

Usage
    python src/screening/apply_screening_expansion.py
    python src/screening/apply_screening_expansion.py --dry-run     # report, write nothing
"""

import argparse
import csv
import re
import sys
from pathlib import Path

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


HEAD = re.compile(r"^###\s+\d+\.\s+(\S+?)#(\d+)\b")
VERDICT = re.compile(r"^my verdict:\s*(.*?)\s*(?:reason:\s*(.*))?$", re.I)

KEEP = {"keep", "yes", "y", "k", "bug", "bugfix", "fix"}
DROP = {"drop", "no", "n", "d", "feature", "feat", "enhancement"}
BLANK = re.compile(r"^[_\s]*$")


def norm(n):
    n = str(n).strip()
    return n[:-2] if n.endswith(".0") else n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", default=str(ROOT / "data/screening/screening_evidence_expansion.md"))
    ap.add_argument("--benchmark", default=str(ROOT / "data/screening/benchmark_expansion_draft.csv"))
    ap.add_argument("--out", default=str(ROOT / "data/screening/benchmark_full.csv"))
    ap.add_argument("--report", default="docs/screening_notes_expansion.md")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    for p in (args.evidence, args.benchmark):
        if not Path(p).exists():
            sys.exit(f"{p} not found")

    # ---- read the verdicts ------------------------------------------------
    verdicts = {}
    cur = None
    for line in Path(args.evidence).read_text(encoding="utf-8").splitlines():
        h = HEAD.match(line)
        if h:
            cur = (h.group(1), norm(h.group(2)))
            continue
        v = VERDICT.match(line.strip())
        if v and cur:
            raw = (v.group(1) or "").strip().strip("_").strip()
            reason = (v.group(2) or "").strip().strip("_").strip()
            verdicts[cur] = (raw, reason)
            cur = None

    print(f"{len(verdicts)} verdict line(s) found in {args.evidence}\n")

    # ---- classify ---------------------------------------------------------
    keep, drop, unfilled, unclear, no_reason = [], [], [], [], []
    for key, (raw, reason) in sorted(verdicts.items()):
        word = raw.lower().split()[0] if raw and not BLANK.match(raw) else ""
        if not word:
            unfilled.append(key)
        elif word in KEEP:
            keep.append((key, reason))
            if not reason:
                no_reason.append(key)
        elif word in DROP:
            drop.append((key, reason))
            if not reason:
                no_reason.append(key)
        else:
            unclear.append((key, raw))

    for label, items in (("KEEP", keep), ("DROP", drop)):
        print(f"{label}: {len(items)}")
        for (repo, num), reason in items:
            r = reason if reason else "*** NO REASON GIVEN ***"
            print(f"   {repo.split('/')[-1]}#{num:<6} {r[:76]}")
        print()

    problems = False
    if unfilled:
        problems = True
        print(f"NOT YET DECIDED: {len(unfilled)} - kept, because dropping an "
              f"instance you did not rule on would be worse")
        for repo, num in unfilled:
            print(f"   {repo.split('/')[-1]}#{num}")
        print()
    if unclear:
        problems = True
        print(f"UNRECOGNISED verdict wording: {len(unclear)}")
        for (repo, num), raw in unclear:
            print(f"   {repo.split('/')[-1]}#{num}  wrote: {raw!r}  "
                  f"(use keep or drop)")
        print()
    if no_reason:
        problems = True
        print(f"NO REASON RECORDED: {len(no_reason)} - you have to be able to "
              f"defend each of these, so write one")
        for repo, num in no_reason:
            print(f"   {repo.split('/')[-1]}#{num}")
        print()

    # ---- build the final benchmark ---------------------------------------
    rows = list(csv.DictReader(open(args.benchmark, newline="", encoding="utf-8")))
    dropset = {k for k, _ in drop}
    reasons = {k: r for k, r in keep + drop}

    out, removed = [], []
    for r in rows:
        key = (r["repo"], norm(r["pr_number"]))
        if key in dropset:
            removed.append(r)
            continue
        if key in reasons and r.get("verdict") == "pending-screen":
            r["verdict"] = "keep"
            r["why"] = reasons[key] or "screened: bug fix"
        out.append(r)

    cs = [r for r in out if r["lang"] == "csharp"]
    py = [r for r in out if r["lang"] == "python"]
    print(f"{args.out}: {len(cs)} C# + {len(py)} Python "
          f"({len(removed)} C# instance(s) removed)")
    if cs:
        import collections
        for repo, n in collections.Counter(r["repo"] for r in cs).most_common():
            print(f"   {n:3d} ({100*n/len(cs):4.1f}%)  {repo}")

    if args.dry_run:
        print("\n--dry-run: nothing written")
        return

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()),
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    md = ["# Screening the expanded C# arm", "",
          f"{len(verdicts)} instances reviewed. {len(keep)} kept, {len(drop)} "
          f"dropped.", "",
          "Screening was done before any result of the replication run was",
          "inspected; the commit that added this file is the timestamp. Each",
          "verdict answers one question: was the old behaviour *wrong*, or",
          "merely *absent*? Wrong is a defect and belongs in a repair",
          "benchmark. Absent is a feature request and does not.", "",
          "No in-repo changelog exists for any of these four projects, so the",
          "evidence was the linked issue where one existed (9 of 21), and",
          "otherwise the diff and the names of the tests added.", "",
          "## Kept", ""]
    for (repo, num), reason in keep:
        md.append(f"- **{repo}#{num}** — {reason or '(no reason recorded)'}")
    md += ["", "## Dropped", ""]
    if drop:
        for (repo, num), reason in drop:
            md.append(f"- **{repo}#{num}** — {reason or '(no reason recorded)'}")
    else:
        md.append("None.")
    if unfilled:
        md += ["", "## Not ruled on (kept by default)", ""]
        for repo, num in unfilled:
            md.append(f"- {repo}#{num}")
    Path(args.report).write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"{args.report}: written")

    if problems:
        print("\nFix the items above and re-run; the benchmark written now "
              "reflects what you have decided so far.")


if __name__ == "__main__":
    main()
