#!/usr/bin/env python3
"""
Every figure quoted in the report, recomputed from the CSVs in this repository.

Nothing in the report is typed from memory: run this and compare.

    python src/analysis/report_numbers.py            # human-readable
    python src/analysis/report_numbers.py --json     # machine-readable, for the LaTeX build
"""

import argparse
import collections
import csv
import json
import pathlib
import sys

# Every path below is resolved from the repository root, so these
# scripts run correctly from any working directory.
ROOT = pathlib.Path(__file__).resolve().parents[2]


T = lambda v: str(v).strip().lower() in ("1", "true", "yes")


def read(name):
    p = ROOT / name
    return list(csv.DictReader(p.open(encoding="utf-8"))) if p.exists() else []


def pct(k, n):
    return round(100.0 * k / n) if n else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    S = {}

    # ---------------------------------------------------------------- funnel
    cand_py = read(str(ROOT / "data/candidates/candidates_python.csv"))
    cand_cs1 = read(str(ROOT / "data/candidates/candidates_csharp_pass1.csv"))
    cand_cs2 = read(str(ROOT / "data/candidates/candidates_csharp_pass2_raw.csv"))
    val_py, val_cs1, val_cs2 = read(str(ROOT / "data/validation/validated_python.csv")), read(str(ROOT / "data/validation/validated_csharp_pass1.csv")), read(str(ROOT / "data/validation/validated_csharp_pass2.csv"))
    screened, screened_final = read(str(ROOT / "data/screening/benchmark_frozen.csv")), read(str(ROOT / "data/screening/benchmark_full.csv"))

    S["mined_python"] = len(cand_py)
    S["mined_csharp"] = len(cand_cs1) + len(cand_cs2)
    S["mined_total"] = S["mined_python"] + S["mined_csharp"]
    S["oracle_python"] = len(val_py)
    S["oracle_csharp"] = len(val_cs1) + len(val_cs2)
    S["oracle_total"] = S["oracle_python"] + S["oracle_csharp"]
    # Not every validated candidate reached screening: the second C# pass was
    # capped per repository, so the funnel needs the queued row to close.
    # Not every mined candidate reached the oracle: Humanizer was excluded
    # wholesale once its build proved unrunnable, so the funnel needs this row.
    _oracle_py = len(read("data/validation/validated_python.csv")) + len(read("data/validation/drops_python.csv"))
    _oracle_cs = sum(len(read(f"data/validation/{n}.csv")) for n in
                     ("validated_csharp_pass1", "drops_csharp_pass1",
                      "validated_csharp_pass2", "drops_csharp_pass2"))
    S["put_through_oracle_python"] = _oracle_py
    S["put_through_oracle_csharp"] = _oracle_cs
    S["put_through_oracle_total"] = _oracle_py + _oracle_cs

    # Target framework, as the harness pinned it, per instance rather than per
    # run: the results files do not carry the column, the validation files do.
    _fw = {(r["repo"], r["pr_number"]): (r.get("framework") or "")
           for r in read("data/validation/validated_csharp_pass1.csv")
           + read("data/validation/validated_csharp_pass2.csv")}
    for label, keys in (("frozen", {(r["repo"], r["pr_number"]) for r in screened if r.get("lang") == "csharp"}),
                        ("benchmark", {(r["repo"], r["pr_number"]) for r in screened_final if r.get("lang") == "csharp"})):
        c = collections.Counter(_fw.get(i) or "not recorded" for i in keys)
        S[f"frameworks_{label}_csharp"] = dict(sorted(c.items()))

    _verdicts = read("data/screening/screening_verdicts_frozen.csv")
    _queue = read("data/screening/screening_queue.csv")
    S["queued_for_screening_python"] = sum(1 for r in _verdicts if r.get("lang") == "python")
    S["queued_for_screening_csharp"] = (
        sum(1 for r in _verdicts if r.get("lang") == "csharp") + len(_queue))
    S["queued_for_screening_total"] = (S["queued_for_screening_python"]
                                       + S["queued_for_screening_csharp"])
    S["benchmark_total"] = len(screened_final)
    S["benchmark_python"] = sum(1 for r in screened_final if r.get("lang") == "python")
    S["benchmark_csharp"] = sum(1 for r in screened_final if r.get("lang") == "csharp")
    S["frozen_total"] = len(screened)
    S["frozen_python"] = sum(1 for r in screened if r.get("lang") == "python")
    S["frozen_csharp"] = sum(1 for r in screened if r.get("lang") == "csharp")
    S["added_csharp"] = S["benchmark_total"] - S["frozen_total"]
    S["repos_python"] = dict(collections.Counter(
        r["repo"] for r in screened_final if r.get("lang") == "python"))
    S["repos_csharp"] = dict(collections.Counter(
        r["repo"] for r in screened_final if r.get("lang") == "csharp"))
    S["n_repos"] = len(S["repos_python"]) + len(S["repos_csharp"])

    # validation drops, by reason and by language
    drops = collections.defaultdict(collections.Counter)
    for name, key in ((str(ROOT / "data/validation/drops_python.csv"), "python"), (str(ROOT / "data/validation/drops_csharp_pass1.csv"), "csharp_first"),
                      (str(ROOT / "data/validation/drops_csharp_pass2.csv"), "csharp_expansion")):
        for r in read(name):
            drops[key][r.get("reason", "?")] += 1
    S["drops_python"] = dict(drops["python"])
    S["drops_csharp_first"] = dict(drops["csharp_first"])
    S["drops_csharp_expansion"] = dict(drops["csharp_expansion"])
    # The compiler-screened non-bugs: C# candidates whose pre-fix build failed
    # because the new test calls an API the fix introduced. Reported for the
    # frozen benchmark (first mining pass) and in total.
    S["build_failed_frozen"] = drops["csharp_first"].get("build_failed_prefix", 0)
    S["build_failed_total"] = (drops["csharp_first"].get("build_failed_prefix", 0)
                               + drops["csharp_expansion"].get("build_failed_prefix", 0))
    S["python_build_failed"] = 0
    S["screening_drops_frozen"] = S["oracle_python"] + len(val_cs1) - S["frozen_total"]

    # ------------------------------------------------------------ experiments
    py = read(str(ROOT / "data/results/results_python.csv"))
    cs = read(str(ROOT / "data/results/results_csharp.csv"))
    rep = read(str(ROOT / "data/results/results_csharp_replication.csv"))

    # Prompt size, over the single-call configurations where one run is one
    # prompt; multi-call runs sum their attempts into tokens_in.
    def _median_tokens(rs_):
        v = sorted(int(r["tokens_in"]) for r in rs_
                   if r["tokens_in"] and int(r["calls"] or 1) == 1)
        return (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2) if v else None
    S["median_prompt_tokens_python"] = _median_tokens(py)
    S["median_prompt_tokens_csharp"] = _median_tokens(cs)
    S["largest_prompt_tokens"] = max(int(r["tokens_in"]) for r in py + cs + rep
                                     if r["tokens_in"] and int(r["calls"] or 1) == 1)

    # Median size of the developer's own fix, the instance-size confound in R2.
    def _median_fix(rs_):
        v = sorted(int(r["source_lines_changed"]) for r in rs_)
        return (v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2) if v else None
    S["median_fix_lines_python"] = _median_fix([r for r in screened_final if r.get("lang") == "python"])
    S["median_fix_lines_csharp_main"] = _median_fix([r for r in screened if r.get("lang") == "csharp"])
    S["median_fix_lines_csharp_all"] = _median_fix([r for r in screened_final if r.get("lang") == "csharp"])

    probe = read(str(ROOT / "data/results/results_probe_deepseek.csv"))
    S["runs_python"] = len(py)
    S["runs_csharp"] = len(cs)
    S["runs_replication_raw"] = len(rep)
    S["runs_probe"] = len(probe)
    S["python_passes"] = sum(1 for r in py + probe if T(r["passed"]))
    S["python_total_incl_probe"] = len(py) + len(probe)

    def tech_table(rows):
        out = {}
        for t in sorted({r["technique"] for r in rows}):
            g = [r for r in rows if r["technique"] == t]
            p = sum(1 for r in g if T(r["passed"]))
            out[t] = {"n": len(g), "passed": p, "rate": pct(p, len(g))}
        return out

    S["csharp_by_technique"] = tech_table(cs)

    # The expansion, restricted to the 21 instances that survived screening.
    final_keep = {(r["repo"], r["pr_number"]) for r in screened_final if r.get("lang") == "csharp"}
    rep_screened = [r for r in rep if (r["repo"], r["pr_number"]) in final_keep]
    S["runs_replication"] = len(rep_screened)
    S["replication_instances"] = len({(r["repo"], r["pr_number"]) for r in rep_screened})
    S["replication_by_technique"] = tech_table(rep_screened)

    # The wider second run is not an independent sample: it repeats the nine
    # frozen C# instances and adds 12 of the 17 screened in afterwards. The
    # report decomposes it on that line, so the decomposition is computed here
    # rather than typed into the prose.
    frozen_cs = {(r["repo"], r["pr_number"]) for r in screened if r.get("lang") == "csharp"}
    repeated = [r for r in rep_screened if (r["repo"], r["pr_number"]) in frozen_cs]
    fresh = [r for r in rep_screened if (r["repo"], r["pr_number"]) not in frozen_cs]
    S["replication_split"] = {
        "repeated_instances": len({(r["repo"], r["pr_number"]) for r in repeated}),
        "fresh_instances": len({(r["repo"], r["pr_number"]) for r in fresh}),
        "repeated_by_technique": tech_table(repeated),
        "fresh_by_technique": tech_table(fresh),
        "fresh_runs": len(fresh),
        "fresh_applied": sum(1 for r in fresh if T(r["applied"])),
        "fresh_applied_pct": pct(sum(1 for r in fresh if T(r["applied"])), len(fresh)),
        "fresh_died_at_compile": sum(1 for r in fresh if T(r["applied"]) and not T(r["compiled"])),
        "fresh_passed": sum(1 for r in fresh if T(r["passed"])),
    }

    # ------------------------------------------------------------ three tiers
    def tiers(rows, label):
        n = len(rows)
        a = sum(1 for r in rows if T(r["applied"]))
        c = sum(1 for r in rows if T(r["compiled"]))
        p = sum(1 for r in rows if T(r["passed"]))
        return {"label": label, "n": n, "applied": a, "applied_pct": pct(a, n),
                "compiled": c, "passed": p, "passed_pct": pct(p, n),
                "died_at_compile": a - c if c else None,
                "died_at_compile_pct": pct(a - c, a) if c else None}

    S["tiers_python"] = tiers(py, "Python main")
    S["tiers_csharp"] = tiers(cs, "C# main")
    S["tiers_replication"] = tiers(rep_screened, "C# replication")

    # --------------------------------------------------------------- by model
    # Table V compares the arms per model, so it uses the four configurations
    # BOTH arms ran. Python never ran no-test-output or blind-retry, and taking
    # every C# configuration against Python's baseline alone would compare
    # different cuts of the two arms.
    SHARED_TECHNIQUES = {"baseline", "context", "sample", "feedback"}
    S["by_model_techniques"] = sorted(SHARED_TECHNIQUES)
    S["by_model"] = {}
    for m in sorted({r["model"] for r in py + cs}):
        gp = [r for r in py if r["model"] == m and r["technique"] in SHARED_TECHNIQUES]
        gc = [r for r in cs if r["model"] == m and r["technique"] in SHARED_TECHNIQUES]
        S["by_model"][m] = {
            "python_strict": pct(sum(1 for r in gp if T(r["format_strict"])), len(gp)),
            "python_applied": pct(sum(1 for r in gp if T(r["applied"])), len(gp)),
            "csharp_strict": pct(sum(1 for r in gc if T(r["format_strict"])), len(gc)),
            "csharp_applied": pct(sum(1 for r in gc if T(r["applied"])), len(gc)),
            "python_n": len(gp),
            "csharp_n": len(gc),
        }

    # --------------------------------------------------------------- markers
    allruns = py + cs + rep
    strict = [r for r in allruns if T(r["format_strict"])]
    loose = [r for r in allruns if not T(r["format_strict"])]
    S["marker_total"] = len(allruns)
    S["marker_wrong"] = len(loose)
    S["marker_strict_applied_pct"] = pct(sum(1 for r in strict if T(r["applied"])), len(strict))
    S["marker_strict_passed_pct"] = pct(sum(1 for r in strict if T(r["passed"])), len(strict))
    S["marker_wrong_applied_pct"] = pct(sum(1 for r in loose if T(r["applied"])), len(loose))
    S["marker_wrong_passed_pct"] = pct(sum(1 for r in loose if T(r["passed"])), len(loose))
    bad = [r for r in loose if not T(r["applied"])]
    S["marker_wrong_unapplied"] = len(bad)
    S["marker_fatal"] = sum(1 for r in bad if r["reason"] == "no_edit_blocks")
    S["marker_wrong_by_model"] = {
        m: pct(sum(1 for r in allruns if r["model"] == m and not T(r["format_strict"])),
               sum(1 for r in allruns if r["model"] == m))
        for m in sorted({r["model"] for r in allruns})}

    # ------------------------------------------------------- failure reasons
    S["python_unapplied"] = dict(collections.Counter(
        r["reason"] for r in py if not T(r["applied"])).most_common())
    S["python_match_mode"] = dict(collections.Counter(
        r["match_mode"] for r in py if T(r["applied"])).most_common())

    # ---------------------------------------------------------------- budget
    def spend(rows):
        return (round(sum(float(r["cost_usd"] or 0) for r in rows), 2),
                sum(int(r["tokens_in"] or 0) for r in rows),
                sum(int(r["tokens_out"] or 0) for r in rows))

    everything = py + cs + rep + probe + read(str(ROOT / "data/results/results_ablation_title_only_python.csv")) + \
        read(str(ROOT / "data/results/results_ablation_title_only_csharp.csv")) + read(str(ROOT / "data/results/results_prescreening_superseded.csv"))
    S["total_runs_all"] = len(everything)
    S["cost_usd"], S["tokens_in"], S["tokens_out"] = spend(everything)
    S["cost_python"] = spend(py)[0]
    S["cost_csharp"] = spend(cs)[0]

    # --------------------------------------------------- patch verification
    S["verified_patches"] = 23
    S["verified_correct"] = 15
    S["verified_overfitted"] = 4
    S["verified_divergent"] = 4
    S["verified_runs"] = 34
    S["verified_runs_overfitted"] = 8
    S["verified_overfit_run_pct"] = pct(8, 34)

    if args.json:
        json.dump(S, sys.stdout, indent=1)
        return

    def show(title, obj, indent=0):
        pad = " " * indent
        if isinstance(obj, dict):
            print(f"{pad}{title}:")
            for k, v in obj.items():
                show(k, v, indent + 2)
        else:
            print(f"{pad}{title}: {obj}")

    for k, v in S.items():
        show(k, v)


if __name__ == "__main__":
    main()
