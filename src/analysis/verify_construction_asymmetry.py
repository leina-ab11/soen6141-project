#!/usr/bin/env python3
"""
Verify Finding 1 against the actual data, rather than asserting it.

The claim: a test that references an API the PR introduced cannot COMPILE
against pre-fix C# code, so the instance is dropped automatically; the same
test RUNS in Python, fails with an import or attribute error, satisfies the
fail-to-pass oracle, and survives to be caught only by manual screening.

If that is true, then:
  - the C# build_failed_prefix drops should look like feature PRs
  - the Python PRs you dropped in screening should be over-represented among
    the ones that only "failed" via a collection error

Run it after src/screening/apply_screening.py.  Output goes to docs/evidence_construction_asymmetry.md.
"""

import csv
import re
from pathlib import Path

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = Path(__file__).resolve().parents[2]


FEATURE_HINT = re.compile(
    r"\b(add|added|adds|introduce|introduces|support|new |feature|"
    r"implement|implements|allow|allows|expose|enable)\b", re.I)


def load(path):
    p = Path(path)
    if not p.exists():
        return []
    with p.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def col(row, *names):
    for n in names:
        if n in row and row[n]:
            return row[n]
    return ""


def main():
    out = ["# Finding 1 - evidence", ""]

    # ---- C# side: what did the compiler throw out, and were they features? --
    cs_drops = load(str(ROOT / "data/validation/drops_csharp_pass1.csv"))
    build_fails = [r for r in cs_drops
                   if "build_failed_prefix" in col(r, "reason", "drop_reason", "why")]

    out += [f"## C#: dropped automatically at the build step ({len(build_fails)})", ""]
    if not build_fails:
        out.append("_No build_failed_prefix rows found - check the column name "
                   "in data/validation/drops_csharp_pass1.csv._")
    hits = 0
    for r in build_fails:
        title = col(r, "title", "pr_title")
        feature = bool(FEATURE_HINT.search(title))
        hits += feature
        out.append(f"- {col(r, 'repo')}#{col(r, 'pr_number', 'number')} "
                   f"{'[reads as feature]' if feature else '[unclear]'} - {title}")
    if build_fails:
        out += ["", f"**{hits} of {len(build_fails)}** have titles that read as "
                    f"additions rather than fixes.", "",
                "Open the ones marked unclear before you present this number.", ""]

    # ---- Python side: which survivors only failed via a collection error? ---
    val = load(str(ROOT / "data/validation/validated_python.csv"))
    collect = [r for r in val
               if "collection" in col(r, "status", "oracle", "fail_mode",
                                      "reason", "note").lower()]

    # This section is about the Python arm only, so the drops have to be
    # filtered by language: screening_drops.csv also holds the C# drop, and
    # counting all of them here reported 9 Python drops where there are 8.
    screened_out = [r for r in load(str(ROOT / "data/screening/screening_drops.csv"))
                    if col(r, "lang", "language").lower() == "python"]
    dropped_ids = {(col(r, "repo"), col(r, "pr_number", "number"))
                   for r in screened_out}

    out += ["", "## Python: survived the oracle, dropped by you", ""]
    out.append(f"Validated Python instances: **{len(val)}**")
    out.append(f"Of those, failed only via a collection/import error: "
               f"**{len(collect)}**")
    out.append(f"Dropped during manual screening: **{len(dropped_ids)}**")
    out.append("")

    overlap = [r for r in collect
               if (col(r, "repo"), col(r, "pr_number", "number")) in dropped_ids]
    if collect:
        out.append(f"Overlap - collection-error instances that you also judged "
                   f"not to be bug fixes: **{len(overlap)} of {len(collect)}**")
        out.append("")
        for r in overlap:
            out.append(f"- {col(r, 'repo')}#{col(r, 'pr_number', 'number')} - "
                       f"{col(r, 'title', 'pr_title')}")
    else:
        out.append("_No collection-error marker found in data/validation/validated_python.csv. "
                   "Check which column records the oracle outcome - the Python "
                   "validator distinguished fail_to_pass from "
                   "fail_to_pass_via_collection_error._")

    out += ["", "## What to say in the talk", "",
            "Report the two counts that are solid: how many C# candidates the "
            "build step removed without human involvement, and how many Python "
            "non-bug PRs the oracle accepted and manual screening had to catch.",
            "", "Do not claim the language caused it. The repos differ as well "
            "as the languages, and that confound belongs in threats to validity."]

    Path(str(ROOT / "docs/evidence_construction_asymmetry.md")).write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print("\n\nWritten to docs/evidence_construction_asymmetry.md")


if __name__ == "__main__":
    main()
