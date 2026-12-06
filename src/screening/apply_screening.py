#!/usr/bin/env python3
"""
Apply the screening verdicts and freeze the benchmark.

Reads data/screening/screening_verdicts_frozen.csv (filled in by hand), checks it is complete, and
writes the final instance set plus a record of what was excluded and
why. The exclusion record is part of the benchmark, not bookkeeping:
a benchmark whose author cannot say what was left out is not one you
can trust.

Optionally caps instances per repository and balances the two
languages, so a cross-language comparison is not dominated by one
project.

Outputs:
  data/screening/benchmark_frozen.csv          the benchmark: instances kept after screening
  data/screening/screening_drops.csv   everything excluded, with the reason given
  docs/screening_report.md   counts to paste into the report

Usage:
  python src/screening/apply_screening.py                      # check + report only
  python src/screening/apply_screening.py --cap 8              # max 8 per repository
  python src/screening/apply_screening.py --cap 8 --balance    # also match language totals
"""

import argparse
import collections
import csv
import random
import re
import sys

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


IN = str(ROOT / "data/screening/screening_verdicts_frozen.csv")
KEPT = str(ROOT / "data/screening/benchmark_frozen.csv")
DROPPED = str(ROOT / "data/screening/screening_drops.csv")
REPORT = str(ROOT / "docs/screening_report.md")
SEED = 6141          # fixed so the selection is reproducible


def load():
    with open(IN, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)



def join_validated(rows):
    """
    Carry merge_commit, test_files and the rest across from the validation
    output. data/screening/screening_verdicts_frozen.csv was written for human reading and drops them, but
    the experiment runner cannot set up an instance without them.
    """
    import os
    ref = {}
    for f in (str(ROOT / "data/validation/validated_python.csv"), str(ROOT / "data/validation/validated_csharp_pass1.csv")):
        if not os.path.exists(f):
            continue
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ref[(r["repo"], str(r["pr_number"]).strip())] = r

    wanted = ("merge_commit", "test_files", "source_files",
              "source_lines_changed", "merged_at")
    missing = []
    for r in rows:
        n = str(r.get("pr_number", "")).strip()
        if re.fullmatch(r"\d+\.0+", n):
            n = str(int(float(n)))
        v = ref.get((r["repo"], n))
        if not v:
            missing.append(f"{r['repo']}#{n}")
            continue
        for k in wanted:
            if k in v and not r.get(k):
                r[k] = v[k]
    if missing:
        print(f"WARNING: {len(missing)} row(s) had no match in data/validation/validated_python.csv:")
        for m in missing[:8]:
            print(f"  {m}")
        print("  Those instances cannot be run. Check the repo and PR number.")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, help="max instances per repository")
    ap.add_argument("--balance", action="store_true",
                    help="trim the larger language to match the smaller")
    args = ap.parse_args()

    rows = load()
    rows = join_validated(rows)

    # Numbers exports integers as floats ("2638.0") and verdicts are
    # sometimes annotated ("drop (enhancement)"). Normalise both so a
    # spreadsheet round-trip does not break the gate.
    for r in rows:
        n = str(r.get("pr_number", "")).strip()
        if re.fullmatch(r"\d+\.0+", n):
            r["pr_number"] = str(int(float(n)))
        v = str(r.get("verdict", "")).strip().lower()
        if v.startswith("drop"):
            if v != "drop" and not r.get("why", "").strip():
                r["why"] = v[4:].strip(" ()") or "not a bug fix"
            r["verdict"] = "drop"
        elif v.startswith("keep"):
            r["verdict"] = "keep"

    # --- completeness check -------------------------------------------------
    blank = [r for r in rows if r["verdict"].strip().lower()
             not in ("keep", "drop")]
    if blank:
        print(f"{len(blank)} row(s) have no verdict yet:\n")
        for r in blank[:15]:
            print(f"  {r['repo']} #{r['pr_number']}  {r['title'][:60]}")
        if len(blank) > 15:
            print(f"  ... and {len(blank) - 15} more")
        sys.exit("\nFill in every 'verdict' as keep or drop, then rerun.")

    unchecked = [r for r in rows if r.get("checked", "").strip().lower() not in ("y", "yes")]
    if unchecked:
        print(f"{len(unchecked)} row(s) not reviewed yet (blank 'checked' column):\n")
        for r in unchecked[:15]:
            print(f"  {r['repo']} #{r['pr_number']}  {r['title'][:55]}  -> {r['verdict']}")
        if len(unchecked) > 15:
            print(f"  ... and {len(unchecked) - 15} more")
        sys.exit("\nThe verdicts in data/screening/screening_verdicts_frozen.csv are a first pass, not your decision.\n"
                 "Read each row, correct it where you disagree, and put y in 'checked'.")

    noreason = [r for r in rows
                if r["verdict"].strip().lower() == "drop" and not r["why"].strip()]
    if noreason:
        print(f"{len(noreason)} drop(s) have no reason in 'why':\n")
        for r in noreason[:15]:
            print(f"  {r['repo']} #{r['pr_number']}  {r['title'][:60]}")
        sys.exit("\nEvery drop needs a reason. That record is part of the benchmark.")

    kept = [r for r in rows if r["verdict"].strip().lower() == "keep"]
    dropped = [r for r in rows if r["verdict"].strip().lower() == "drop"]

    # --- optional capping and balancing ------------------------------------
    excluded_by_cap = []
    if args.cap:
        rnd = random.Random(SEED)
        by_repo = collections.defaultdict(list)
        for r in kept:
            by_repo[(r["lang"], r["repo"])].append(r)
        capped = []
        for key, group in sorted(by_repo.items()):
            if len(group) > args.cap:
                rnd.shuffle(group)
                for r in group[args.cap:]:
                    r = dict(r)
                    r["why"] = f"not selected: per-repository cap of {args.cap}"
                    excluded_by_cap.append(r)
                group = group[: args.cap]
            capped.extend(group)
        kept = capped

    if args.balance:
        rnd = random.Random(SEED)
        by_lang = collections.defaultdict(list)
        for r in kept:
            by_lang[r["lang"]].append(r)
        if len(by_lang) == 2:
            target = min(len(v) for v in by_lang.values())
            balanced = []
            for lang, group in sorted(by_lang.items()):
                if len(group) > target:
                    rnd.shuffle(group)
                    for r in group[target:]:
                        r = dict(r)
                        r["why"] = f"not selected: balancing to {target} per language"
                        excluded_by_cap.append(r)
                    group = group[:target]
                balanced.extend(group)
            kept = balanced

    def _n(v):
        try:
            return int(float(str(v)))
        except ValueError:
            return 0
    kept.sort(key=lambda r: (r["lang"], r["repo"], _n(r["pr_number"])))
    all_dropped = dropped + excluded_by_cap

    write(KEPT, kept)
    write(DROPPED, all_dropped)

    # --- report -------------------------------------------------------------
    lines = ["# Screening report", ""]
    lines.append(f"Screened {len(rows)} validated instances by hand. "
                 f"Kept {len(kept)}, excluded {len(all_dropped)}.")
    lines.append("")

    lines.append("## Final benchmark")
    lines.append("")
    lines.append("| Language | Repository | Instances |")
    lines.append("|---|---|---|")
    for (lang, repo), n in sorted(collections.Counter(
            (r["lang"], r["repo"]) for r in kept).items()):
        lines.append(f"| {lang} | {repo} | {n} |")
    for lang, n in sorted(collections.Counter(r["lang"] for r in kept).items()):
        lines.append(f"| **{lang}** | **total** | **{n}** |")
    lines.append("")

    lines.append("## Exclusions")
    lines.append("")
    lines.append("| Reason | n |")
    lines.append("|---|---|")
    for why, n in collections.Counter(
            r["why"].strip() for r in all_dropped).most_common():
        lines.append(f"| {why} | {n} |")
    lines.append("")
    lines.append(f"Full record in `{DROPPED}`.")
    lines.append("")

    nonbug = [r for r in dropped if r["lang"] == "python"]
    nonbug_cs = [r for r in dropped if r["lang"] == "csharp"]
    lines.append("## Non-bug instances admitted by the oracle")
    lines.append("")
    lines.append(f"Of the instances that passed the fail-to-pass oracle, "
                 f"{len(nonbug)} Python and {len(nonbug_cs)} C# turned out "
                 f"not to be bug fixes on manual inspection.")
    lines.append("")

    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print("\n".join(lines))
    print(f"\n-> {KEPT}, {DROPPED}, {REPORT}")


if __name__ == "__main__":
    main()
