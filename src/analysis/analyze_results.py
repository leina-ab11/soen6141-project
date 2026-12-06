#!/usr/bin/env python3
"""
Turn data/results/results_python.csv into the numbers the report needs.

Run on each machine, or on one machine after merging both data/results/results_python.csv files.

  python src/analysis/analyze_results.py                 # print the analysis
  python src/analysis/analyze_results.py --md            # also write docs/analysis_outcomes_<arm>.md

Sections:
  1. The three tiers, by technique and model
  2. Validity under strict vs lenient parsing   (the llama finding)
  3. Where patches die, by language             (the compile-tier finding)
  4. Pass rate by how big the real fix was      (the difficulty control)
  5. Size-matched cross-language comparison     (the honest headline)
  6. Failure taxonomy
"""

import argparse
import collections
import csv
import pathlib
import glob
import os
import sys

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]


ORDER = {"baseline": 0, "context": 1, "feedback": 2, "sample": 3}


def pct(n, d):
    return f"{n/d:.0%}" if d else "-"


def load_sizes(benchmark=None):
    """
    Fix size per instance, for the difficulty control and the size-matched cut.

    The benchmark file is read FIRST and is authoritative: it is the file that
    defines which instances exist, so every instance in it has a size. The
    validated*.csv files are a fallback for instances a benchmark row is
    missing a size for.

    Globbing validated*.csv matters. Hard-coding two filenames meant any
    instance mined later - data/validation/validated_csharp_pass2.csv - got no size, which silently
    dropped it from sections 4 and 5 rather than raising. A missing size has
    to be loud, so the count is reported below.
    """
    size = {}
    files = sorted(glob.glob("validated*.csv"))
    if benchmark and os.path.exists(benchmark):
        files = files + [benchmark]          # last wins
    for f in files:
        try:
            rows = list(csv.DictReader(open(f, newline="", encoding="utf-8")))
        except OSError:
            continue
        for r in rows:
            n = str(r.get("pr_number", "")).strip()
            if n.endswith(".0"):
                n = n[:-2]
            for col in ("source_lines_changed", "lines_changed"):
                try:
                    size[(r["repo"], n)] = int(r[col])
                    break
                except (KeyError, TypeError, ValueError):
                    continue
    return size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", action="store_true", help="also write docs/analysis_outcomes_<arm>.md")
    ap.add_argument("--results", default=str(ROOT / "data/results/results_python.csv"))
    ap.add_argument("--screened", action="store_true",
                    help="keep only instances that survived manual screening "
                         "(needs data/screening/benchmark_frozen.csv). Headline numbers should use this: "
                         "otherwise they include PRs you judged not to be bug fixes.")
    ap.add_argument("--benchmark", default=str(ROOT / "data/screening/benchmark_frozen.csv"),
                    help="instance file --screened filters against. Point this "
                         "at data/screening/benchmark_expansion_draft.csv for the replication run, or "
                         "the frozen data/screening/benchmark_frozen.csv filters the new instances out.")
    args = ap.parse_args()

    if not os.path.exists(args.results):
        sys.exit(f"{args.results} not found")

    rows = list(csv.DictReader(open(args.results, newline="", encoding="utf-8")))

    if args.screened:
        if not os.path.exists(args.benchmark):
            sys.exit(f"{args.benchmark} not found - run src/screening/apply_screening.py first")
        keep = set()
        for r in csv.DictReader(open(args.benchmark, newline="", encoding="utf-8")):
            n = str(r["pr_number"]).strip()
            if n.endswith(".0"):
                n = n[:-2]
            keep.add((r["repo"], n))
        before = len(rows)
        rows = [r for r in rows
                if (r["repo"], str(r["pr_number"]).strip()) in keep]
        print(f"[screened] {len(rows)} of {before} runs kept "
              f"({len(keep)} instances in the benchmark)\n")
        if not rows:
            sys.exit(f"No runs matched {args.benchmark} - check the PR number format.")
    sizes = load_sizes(args.benchmark)
    for r in rows:
        r["_size"] = sizes.get((r["repo"], str(r["pr_number"]).strip()))

    # A run with no known fix size is invisible in sections 4 and 5. Say so
    # rather than quietly reporting a smaller table than the reader expects.
    nosize = sorted({(r["repo"], r["pr_number"]) for r in rows if not r["_size"]})
    if nosize:
        print(f"[warning] {len(nosize)} instance(s) have no known fix size and "
              f"are excluded from sections 4 and 5:")
        for repo, num in nosize[:12]:
            print(f"            {repo}#{num}")
        if len(nosize) > 12:
            print(f"            ... and {len(nosize) - 12} more")
        print()

    out = []
    def say(s=""):
        print(s)
        out.append(s)

    langs = sorted({r["lang"] for r in rows})
    say(f"# Results — {len(rows)} runs, "
        f"${sum(float(r['cost_usd']) for r in rows):.2f}, "
        f"languages: {', '.join(langs)}")
    say()

    # ---- 1. the three tiers -------------------------------------------------
    say("## 1. Three tiers, by technique and model")
    say()
    say("| lang | technique | model | n | applied | compiled | passed |")
    say("|---|---|---|---|---|---|---|")
    keys = sorted({(r["lang"], r["technique"], r["model"]) for r in rows},
                  key=lambda x: (x[0], ORDER.get(x[1], 9), x[1], x[2]))
    # x[1] is in the key as a tiebreak: techniques absent from ORDER all
    # score 9, and without it the order falls back to set iteration, which
    # varies between processes and makes the output non-reproducible.
    for lang, tech, model in keys:
        s = [r for r in rows if (r["lang"], r["technique"], r["model"]) == (lang, tech, model)]
        n = len(s)
        comp = [r for r in s if r["compiled"] not in ("", None)]
        c = (pct(sum(int(r["compiled"]) for r in comp), len(comp))
             if comp else "n/a")
        say(f"| {lang} | {tech} | {model} | {n} | "
            f"{pct(sum(int(r['applied']) for r in s), n)} | {c} | "
            f"{pct(sum(int(r['passed']) for r in s), n)} |")
    say()
    say("`compiled` is blank for Python by design: the tier does not exist there.")
    say("That asymmetry is the project's subject, not a gap in the data.")
    say()

    # ---- 2. strict vs lenient ----------------------------------------------
    have = [r for r in rows if r.get("format_strict") not in (None, "")]
    if have:
        say("## 2. Output format vs repair ability")
        say()
        say("`format_strict` = the response obeyed the exact edit-block format.")
        say("`applied` = the patch was usable after lenient parsing.")
        say()
        say("| model | n | strict format | applied |")
        say("|---|---|---|---|")
        for model in sorted({r["model"] for r in have}):
            s = [r for r in have if r["model"] == model]
            say(f"| {model} | {len(s)} | "
                f"{pct(sum(int(r['format_strict']) for r in s), len(s))} | "
                f"{pct(sum(int(r['applied']) for r in s), len(s))} |")
        say()
        say("A model low on the first column and high on the second was being")
        say("penalised for punctuation, not for being unable to repair code.")
        say()

    # ---- 3. where patches die ----------------------------------------------
    say("## 3. Where patches die, by language")
    say()
    for lang in langs:
        s = [r for r in rows if r["lang"] == lang]
        n = len(s)
        ap = sum(int(r["applied"]) for r in s)
        comp = [r for r in s if r["compiled"] not in ("", None)]
        cf = sum(1 for r in comp if int(r["applied"]) and not int(r["compiled"]))
        tf = sum(1 for r in s if r["reason"] == "target_tests_fail")
        ps = sum(int(r["passed"]) for r in s)
        say(f"**{lang}** — {n} runs")
        say(f"- never applied: {n-ap} ({pct(n-ap, n)})")
        if comp:
            say(f"- applied but would not compile: {cf} ({pct(cf, ap)} of applied)")
        else:
            say("- applied but would not compile: **no such stage in this language**")
        say(f"- compiled but failed the test: {tf}")
        say(f"- passed: {ps} ({pct(ps, n)})")
        say()

    # ---- 4. difficulty control ---------------------------------------------
    say("## 4. Pass rate by size of the developer's real fix")
    say()
    say("A crude difficulty proxy, but it tests whether a cross-language gap is")
    say("just a difference in how hard the instances are.")
    say()
    say("| lang | fix size | runs | applied | passed |")
    say("|---|---|---|---|---|")
    for lang in langs:
        for label, lo, hi in [("1-5 lines", 1, 5), ("6-15 lines", 6, 15),
                              ("16+ lines", 16, 10**6)]:
            s = [r for r in rows if r["lang"] == lang and r["_size"]
                 and lo <= r["_size"] <= hi]
            if not s:
                continue
            say(f"| {lang} | {label} | {len(s)} | "
                f"{pct(sum(int(r['applied']) for r in s), len(s))} | "
                f"{pct(sum(int(r['passed']) for r in s), len(s))} |")
    say()

    # ---- 5. size-matched ----------------------------------------------------
    if len(langs) > 1:
        say("## 5. Size-matched comparison (fixes of 5 lines or fewer)")
        say()
        say("| lang | runs | passed |")
        say("|---|---|---|")
        for lang in langs:
            s = [r for r in rows if r["lang"] == lang and r["_size"] and r["_size"] <= 5]
            if s:
                say(f"| {lang} | {len(s)} | "
                    f"{sum(int(r['passed']) for r in s)} "
                    f"({pct(sum(int(r['passed']) for r in s), len(s))}) |")
        say()
        say("If a gap survives this cut, instance size does not explain it.")
        say("Lines changed is still a crude proxy: a short fix can be")
        say("semantically hard. Say so.")
        say()
    else:
        say("## 5. Size-matched comparison")
        say()
        say(f"Only {langs[0]} results in this file. Merge the other machine's")
        say("results_python.csv and rerun to get the cross-language cut.")
        say()

    # ---- 6. taxonomy --------------------------------------------------------
    say("## 6. Failure taxonomy")
    say()
    for lang in langs:
        say(f"**{lang}**")
        say()
        counts = collections.Counter(r["reason"] for r in rows
                                     if r["lang"] == lang and not int(r["passed"]))
        for reason, c in counts.most_common():
            say(f"- `{reason}` — {c}")
        say()

    say("## Calibration")
    say()
    for lang in langs:
        s = [r for r in rows if r["lang"] == lang and r["technique"] == "baseline"]
        if not s:
            continue
        rate = sum(int(r["passed"]) for r in s) / len(s)
        verdict = ("TOO EASY - instances need to be harder" if rate > 0.80 else
                   "TOO HARD - say so and explain the floor effect" if rate < 0.10 else
                   "well calibrated")
        say(f"- **{lang}** baseline pass rate {rate:.0%} — {verdict}")
    say()

    if args.md:
        # Name the output after the results file it describes, so running this
        # on one arm cannot silently overwrite the write-up of another.
        stem = pathlib.Path(args.results).stem.replace("results_", "")
        dest = ROOT / f"docs/analysis_outcomes_{stem}.md"
        dest.write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"\n-> {dest.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
