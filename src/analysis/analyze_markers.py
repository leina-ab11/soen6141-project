#!/usr/bin/env python3
"""
Marker robustness analysis.

Answers the question raised in the final presentation: what happens when the
SEARCH/REPLACE markers go wrong?

Two separate things can go wrong, and they are measured separately here.

  1. The MODEL writes the markers wrong in its reply. This is what the
     `format_strict` column records: False means parse_blocks() had to fall
     back to the tolerant line scanner because the strict regex did not match.

  2. A marker-like line appears inside the SOURCE the model was shown, and is
     echoed back inside a SEARCH or REPLACE body, where the parser would read
     it as a real marker and split the block in the wrong place. Section 2
     scans every saved reply for that collision.

Run from the repository root:

    python src/analysis/analyze_markers.py
"""

import collections
import csv
import importlib.util
import pathlib
import sys

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = pathlib.Path(__file__).resolve().parents[2]


RESULT_FILES = [
    (str(ROOT / "data/results/results_python.csv"), "Python, main experiment"),
    (str(ROOT / "data/results/results_csharp.csv"), "C#, main experiment"),
    (str(ROOT / "data/results/results_csharp_replication.csv"), "C#, replication"),
]

truthy = lambda v: str(v).strip().lower() in ("1", "true", "yes")


def load_runs():
    rows = []
    for name, label in RESULT_FILES:
        path = ROOT / name
        if not path.exists():
            sys.exit(f"missing {name} - run from the repository root")
        with path.open(encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                r["_source"] = label
                rows.append(r)
    return rows


def rate(group, field):
    n = len(group)
    k = sum(1 for r in group if truthy(r[field]))
    return k, n, (100.0 * k / n if n else 0.0)


def section1(rows):
    print("=" * 72)
    print("1. The model wrote the markers wrong")
    print("=" * 72)
    print(f"{len(rows)} runs carry a format_strict verdict.\n")

    strict = [r for r in rows if truthy(r["format_strict"])]
    loose = [r for r in rows if not truthy(r["format_strict"])]

    print(f"{'':22} {'runs':>6} {'applied':>14} {'passed':>14}")
    for label, g in (("markers correct", strict), ("markers wrong", loose)):
        a, n, ap = rate(g, "applied")
        p, _, pp = rate(g, "passed")
        print(f"{label:22} {n:6} {a:7} ({ap:3.0f}%) {p:7} ({pp:3.0f}%)")

    print("\nBy language (Python passes nothing, so only C# can show a pass effect):")
    for lang in ("python", "csharp"):
        for label, g in (("correct", [r for r in strict if r["lang"] == lang]),
                         ("wrong  ", [r for r in loose if r["lang"] == lang])):
            if not g:
                continue
            a, n, ap = rate(g, "applied")
            p, _, pp = rate(g, "passed")
            print(f"  {lang:8} markers {label}  n={n:4}  applied {ap:3.0f}%  passed {pp:3.0f}%")

    print("\nWho writes them wrong:")
    for m in sorted({r["model"] for r in rows}):
        sub = [r for r in rows if r["model"] == m]
        k = sum(1 for r in sub if not truthy(r["format_strict"]))
        print(f"  {m:18} {k:4}/{len(sub):4} = {100.0*k/len(sub):3.0f}%")

    print("\nWhen wrong markers did end a run:")
    bad = [r for r in loose if not truthy(r["applied"])]
    reasons = collections.Counter(r["reason"] for r in bad)
    fatal = reasons.get("no_edit_blocks", 0)
    print(f"  {len(bad)} of {len(loose)} wrong-marker runs failed to apply.")
    for reason, k in reasons.most_common():
        tag = "  <- markers themselves" if reason == "no_edit_blocks" else ""
        print(f"    {reason:22} {k:3}{tag}")
    print(f"\n  Markers were the sole cause of failure in {fatal} of {len(rows)} runs "
          f"({100.0*fatal/len(rows):.1f}%). Every other wrong-marker failure was a "
          f"quoting failure, which clean-marker replies fail on too.")


def section2(rows):
    print()
    print("=" * 72)
    print("2. A marker-like line inside the source the model was shown")
    print("=" * 72)

    spec = importlib.util.spec_from_file_location("rx", ROOT / "src/experiments/run_experiments.py")
    rx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rx)

    def markers_in(body):
        return [l for l in body.splitlines()
                if rx.OPEN_RE.match(l) or rx.SEP_RE.match(l) or rx.CLOSE_RE.match(l)]

    patches = sorted((ROOT / "data/patches").glob("*.txt"))
    collisions = collections.Counter()
    strict_n = loose_n = 0
    for f in patches:
        text = f.read_text(encoding="utf-8", errors="replace")
        blocks, strict = rx.parse_blocks(text)
        if strict:
            strict_n += 1
        elif blocks:
            loose_n += 1
        for search, replace in blocks:
            for where, body in (("SEARCH", search), ("REPLACE", replace)):
                for line in markers_in(body):
                    collisions[(where, line.strip()[:30])] += 1

    print(f"{len(patches)} saved replies scanned with the harness's own parser.")
    print(f"  strict format        {strict_n}")
    print(f"  tolerant parse only  {loose_n}")
    print(f"  no blocks at all     {len(patches) - strict_n - loose_n}")
    print()
    if collisions:
        print("Marker-like lines swallowed inside a block body:")
        for (where, line), k in collisions.most_common():
            print(f"  {where:8} {line!r:34} {k}")
    else:
        print("No marker-like line ever appeared inside a parsed block body.")
        print()
        print("  The separator pattern is ^\\s*={5,9}\\s*$ - a line holding nothing")
        print("  but five to nine '=' characters. In .py and .cs sources a banner")
        print("  line is prefixed by a comment character, so it cannot match. The")
        print("  one realistic source of such a line is an unresolved git conflict")
        print("  marker, and no instance can contain one: every instance is built")
        print("  by checking out a merge commit's parent into a clean tree.")


def section3(rows):
    """What the headline numbers would have been under strict marker scoring.

    If the harness had kept the original strict parser, a malformed reply
    would have produced no patch and the run would have failed. Recomputing
    the pass rates on that rule answers the question directly.

    One caveat governs how far this can be taken. format_strict is recorded as
    a maximum over a run's attempts, so for the three-call configurations a 1
    means only that SOME attempt was well formed, not that the attempt which
    passed was. For those rows the figure below is therefore an upper bound on
    what strict scoring would have given. For the single-call configurations
    there is one attempt and one verdict, so the figure is exact.
    """
    print()
    print("=" * 72)
    print("3. The counterfactual: pass rates under strict marker scoring")
    print("=" * 72)

    # The replication is reported over the 21 instances that survived
    # screening, not the 24 that were mined, so restrict it the same way.
    import csv as _csv
    keep = {(r["repo"], r["pr_number"]) for r in
            _csv.DictReader((ROOT / "data/screening/benchmark_full.csv")
                            .open(encoding="utf-8")) if r.get("lang") == "csharp"}
    rows = [r for r in rows
            if r["_source"] != "C#, replication" or (r["repo"], r["pr_number"]) in keep]

    single = {"baseline", "context", "baseline+no-test-output"}
    order = ["baseline+no-test-output", "baseline", "context",
             "sample", "feedback+blind-retry", "feedback"]
    for label, src in (("C# main experiment", "C#, main experiment"),
                       ("C# replication", "C#, replication")):
        g0 = [r for r in rows if r["_source"] == src]
        if not g0:
            continue
        print(f"\n{label}")
        print(f"  {'configuration':26} {'as scored':>11} {'strict':>11}  ")
        for t in order:
            g = [r for r in g0 if r["technique"] == t]
            if not g:
                continue
            tol = sum(1 for r in g if truthy(r["passed"]))
            st = sum(1 for r in g if truthy(r["passed"]) and truthy(r["format_strict"]))
            mark = "" if t in single else "   (upper bound)"
            print(f"  {t:26} {tol:3}/{len(g):<3} {100*tol/len(g):3.0f}%"
                  f" {st:3}/{len(g):<3} {100*st/len(g):3.0f}%{mark}")
    print("\n  Exact rows only (one call, one format verdict):")
    print("    the two configurations that carry test output lose 7 to 8 points,")
    print("    and the ablation without it is unchanged, because the model that")
    print("    writes malformed markers is not the model those passes came from.")


def section4(rows):
    """The question asked at the final presentation: how did the models behave
    when the markers came out malformed, and did it affect the quality of the
    fixes?

    Three things are needed to answer it, and the third is a correction.

      (a) What the malformation actually is.
      (b) Whether a malformed reply produced a worse patch. This must be
          measured WITHIN a model. Across models it is confounded: 93% of
          malformed replies come from Llama, which is also the model that
          produces the most usable patches, so pooling makes malformed output
          look better than well-formed output when it is not.
      (c) Whether the patches that passed were correct, which needs the manual
          verdicts rather than the oracle.
    """
    import collections
    import re

    print()
    print("=" * 72)
    print("4. Behaviour under malformed markers, and the quality of the fixes")
    print("=" * 72)

    spec = importlib.util.spec_from_file_location(
        "rx2", ROOT / "src/experiments/run_experiments.py")
    rx = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rx)

    # (a) what the malformation is -----------------------------------------
    kinds = collections.Counter()
    for f in sorted((ROOT / "data/patches").glob("*.txt")):
        text = f.read_text(encoding="utf-8", errors="replace")
        blocks, strict = rx.parse_blocks(text)
        if strict or not blocks:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if rx.OPEN_RE.match(line) and not re.match(r"^<{7} SEARCH$", stripped):
                kinds[f"open marker written as {stripped!r}"] += 1
            elif rx.SEP_RE.match(line) and stripped != "=======":
                kinds[f"separator written as {stripped!r}"] += 1
            elif rx.CLOSE_RE.match(line) and not re.match(r"^>{7} REPLACE$", stripped):
                kinds[f"close marker written as {stripped!r}"] += 1

    print("\n(a) What the malformation is\n")
    for k, v in kinds.most_common(8):
        print(f"    {v:5}  {k}")
    print("\n    Two errors, not random mangling. Most often the keyword is")
    print("    dropped and the bare bracket run is emitted; less often the")
    print("    closing marker is labelled SEARCH instead of REPLACE. The")
    print("    separator ======= is never malformed, and the bracket runs")
    print("    themselves are always the right length and the right way round.")

    # (b) within-model effect ----------------------------------------------
    print("\n(b) Did a malformed reply produce a worse patch? Within each model,")
    print("    C# only, since no Python run passes under any condition.\n")
    print(f"    {'model':16} {'markers':12} {'runs':>5} {'applied':>9} {'passed':>9}")
    for m in sorted({r["model"] for r in rows}):
        for label, want in (("well-formed", True), ("malformed", False)):
            g = [r for r in rows if r["model"] == m and r["lang"] == "csharp"
                 and truthy(r["format_strict"]) == want]
            if not g:
                continue
            a = sum(1 for r in g if truthy(r["applied"]))
            p = sum(1 for r in g if truthy(r["passed"]))
            print(f"    {m:16} {label:12} {len(g):5} {100*a/len(g):8.0f}% {100*p/len(g):8.0f}%")
    print("\n    Only Llama writes malformed markers often enough to compare.")
    print("    There the effect is small and negative: a few points of applied")
    print("    and of passed, on a difference of about two instances. Pooling")
    print("    the models reverses the sign, which is why it is not done here.")

    # (c) correctness of the patches that passed ----------------------------
    verdicts = ROOT / "data/analysis/passing_patch_verdicts.csv"
    print("\n(c) Were the patches that passed correct?\n")
    if not verdicts.exists():
        print("    (data/analysis/passing_patch_verdicts.csv not found)")
        return
    import csv as _csv
    key = {}
    for r in _csv.DictReader(verdicts.open(encoding="utf-8")):
        key[(r["repo"], r["pr_number"], r["model"], r["technique"])] = r["verdict"]
    tab = collections.Counter()
    # The verdicts cover the main experiment only. Several instances also
    # appear in the replication, so the lookup must be restricted by source
    # or those runs are counted a second time against the same verdict.
    for r in [x for x in rows if x["_source"] == "C#, main experiment"]:
        v = key.get((r["repo"], r["pr_number"], r["model"], r["technique"]))
        if not v:
            continue
        tab[("well-formed" if truthy(r["format_strict"]) else "malformed", v)] += 1
    for mk in ("well-formed", "malformed"):
        tot = sum(n for (m, _), n in tab.items() if m == mk)
        if not tot:
            continue
        parts = ", ".join(f"{tab[(mk, v)]} {v}"
                          for v in ("correct", "overfitted", "divergent") if tab[(mk, v)])
        print(f"    {mk:12} {tot:2} runs -> {parts}   ({100*tab[(mk,'correct')]/tot:.0f}% correct)")
    n_mal = sum(n for (m, _), n in tab.items() if m == "malformed")
    print(f"\n    The malformed cell holds {n_mal} runs. The direction is unfavourable,")
    print("    but that many observations cannot carry a claim. This is reported as")
    print("    a question the study is too small to settle, not as a result.")


def main():
    rows = load_runs()
    section1(rows)
    section2(rows)
    section3(rows)
    section4(rows)


if __name__ == "__main__":
    main()
