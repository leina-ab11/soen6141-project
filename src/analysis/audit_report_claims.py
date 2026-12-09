#!/usr/bin/env python3
"""
Assert every figure quoted in report/report.pdf and README.md against the CSVs.

report_numbers.py recomputes the figures; this script checks that the numbers
written in the prose actually match them. Each claim is asserted with the
scope it is quoted at, because several of them are only true at one scope:
the marker analysis covers every scored run, pass rates cover only screened
instances, and the per-model table covers the four configurations both arms
ran.

    python src/analysis/audit_report_claims.py        # exits non-zero on any mismatch
"""

import csv
import collections
import pathlib
import re
import statistics
import sys

R = pathlib.Path(__file__).resolve().parents[2]
def rows(p):
    f=R/p
    return list(csv.DictReader(f.open(encoding='utf-8'))) if f.exists() else []
T=lambda v: str(v).strip().lower() in ("1","true","yes")
OK=[];BAD=[]
def chk(label, got, want):
    (OK if got==want else BAD).append(f"{label}: claimed {want!r}, computed {got!r}")

py=rows("data/results/results_python.csv"); cs=rows("data/results/results_csharp.csv")
rep=rows("data/results/results_csharp_replication.csv"); probe=rows("data/results/results_probe_deepseek.csv")
full=rows("data/screening/benchmark_full.csv"); frozen=rows("data/screening/benchmark_frozen.csv")
k=lambda r:(r['repo'],r['pr_number'])

# ---- mining windows and caps
cand_py=rows("data/candidates/candidates_python.csv")
c1=rows("data/candidates/candidates_csharp_pass1.csv"); c2=rows("data/candidates/candidates_csharp_pass2.csv")
chk("python mining window start", min(r['merged_at'] for r in cand_py)[:7], "2026-01")
chk("python mining window end",   max(r['merged_at'] for r in cand_py)[:7], "2026-09")
cs_all=c1+c2
chk("csharp mining window start", min(r['merged_at'] for r in cs_all)[:7], "2025-06")
chk("csharp mining window end",   max(r['merged_at'] for r in cs_all)[:7], "2026-11")
chk("max source lines <= 50", max(int(r['source_lines_changed']) for r in cand_py+cs_all)<=50, True)
chk("python repos queried (miner list)", len(re.findall(r'"[^"]+/[^"]+"', open(R / "src/mining/mine_prs_python.py").read().split("REPOS = [")[1].split("]")[0])), 5)

# ---- RestSharp
d2=rows("data/validation/drops_csharp_pass2.csv")
rs=[r for r in d2 if r['repo']=='restsharp/RestSharp']
chk("RestSharp candidates lost at validation", len(rs), 15)
chk("RestSharp runner errors", sum(1 for r in rs if r['reason']=='error_running_tests_prefix'), 10)
chk("RestSharp build failures", sum(1 for r in rs if r['reason']=='build_failed_prefix'), 5)
chk("Humanizer candidates that reached the oracle", sum(1 for r in d2+rows("data/validation/drops_csharp_pass1.csv") if 'Humaniz' in r['repo']), 2)
chk("Humanizer mined candidates", sum(1 for r in rows("data/candidates/candidates_csharp_pass2_raw.csv") if 'Humaniz' in r['repo']), 63)
chk("put through the oracle, C#", len(rows("data/validation/validated_csharp_pass1.csv"))+len(rows("data/validation/drops_csharp_pass1.csv"))+len(rows("data/validation/validated_csharp_pass2.csv"))+len(d2), 170)

# ---- target frameworks in the C# experiment
_fw={k(r):(r.get('framework') or '') for r in rows("data/validation/validated_csharp_pass1.csv")+rows("data/validation/validated_csharp_pass2.csv")}
frz={k(r) for r in frozen if r['lang']=='csharp'}; allcs={k(r) for r in full if r['lang']=='csharp'}
fwf=collections.Counter(_fw.get(i) or 'nr' for i in frz); fwa=collections.Counter(_fw.get(i) or 'nr' for i in allcs)
chk("main-experiment net10.0 instances", fwf.get('net10.0'), 7); chk("main-experiment net8.0 instances", fwf.get('net8.0'), 2)
chk("benchmark net10.0 instances", fwa.get('net10.0'), 15); chk("benchmark net8.0 instances", fwa.get('net8.0'), 7); chk("benchmark framework unrecorded", fwa.get('nr'), 4)

# ---- prompt sizes
allr=py+cs+rep
tin=[int(r['tokens_in']) for r in allr if r['tokens_in'] and int(r['calls'] or 1)==1]
chk("largest single-call prompt tokens", max(int(r['tokens_in']) for r in allr if int(r['calls'] or 1)==1), 15485)
med_py=statistics.median([int(r['tokens_in']) for r in py if int(r['calls'] or 1)==1])
med_cs=statistics.median([int(r['tokens_in']) for r in cs if int(r['calls'] or 1)==1])
chk("median python prompt", round(med_py), 3782); chk("median csharp prompt", round(med_cs), 1614)

# ---- fix sizes
def med_lines(rs_): return statistics.median([int(r['source_lines_changed']) for r in rs_])
chk("median python fix lines", med_lines([r for r in full if r['lang']=='python']), 14.5)
chk("median csharp fix lines, main 9", med_lines([r for r in frozen if r['lang']=='csharp']), 3)
chk("median csharp fix lines, all 26", med_lines([r for r in full if r['lang']=='csharp']), 8.5)
small={k(r) for r in full if r['lang']=='python' and int(r['source_lines_changed'])<=5}
chk("python instances with fixes <=5 lines", len(small), 11)
sm=[r for r in py if k(r) in small]
chk("runs on those instances", len(sm), 132); chk("passes on those", sum(T(r['passed']) for r in sm), 0)

# ---- per-instance pass spread, main C#
per=collections.Counter()
for r in cs:
    if T(r['passed']): per[k(r)]+=1
chk("C# total passes", sum(per.values()), 78)
chk("pass spread", sorted(per.values(), reverse=True), [18,13,12,10,8,7,4,4,2])
chk("runs per instance", len(cs)//9, 18)
chk("top instance", max(per, key=per.get)[0].split('/')[-1]+"#"+max(per,key=per.get)[1], "FluentValidation#2370")

# ---- markers
scored=py+cs+rep
chk("scored runs for markers", len(scored), 906)
mal=[r for r in scored if not T(r['format_strict'])]
chk("malformed runs", len(mal), 148)
chk("share of malformed from Llama", round(100*sum(1 for r in mal if r['model']=='llama-70b')/len(mal)), 93)
chk("phi-4 malformed runs", sum(1 for r in mal if r['model']=='phi-4'), 7)
chk("qwen malformed runs", sum(1 for r in mal if r['model']=='qwen-coder-32b'), 3)
chk("malformed that failed to apply", sum(1 for r in mal if not T(r["applied"])), 28)
chk("of those, no block recovered", sum(1 for r in mal if not T(r["applied"]) and r["reason"]=="no_edit_blocks"), 8)
lc=[r for r in cs+rep if r['model']=='llama-70b' and r['lang']=='csharp']
wf=[r for r in lc if T(r['format_strict'])]; mf=[r for r in lc if not T(r['format_strict'])]
chk("llama C# well-formed n", len(wf), 62); chk("llama C# malformed n", len(mf), 64)
chk("llama C# wf applied%", round(100*sum(T(r['applied']) for r in wf)/len(wf)), 95)
chk("llama C# wf passed%", round(100*sum(T(r['passed']) for r in wf)/len(wf)), 40)
chk("llama C# mf applied%", round(100*sum(T(r['applied']) for r in mf)/len(mf)), 92)
chk("llama C# mf passed%", round(100*sum(T(r['passed']) for r in mf)/len(mf)), 36)

# ---- saved replies
chk("saved replies", len(list((R/"data/patches").glob("*.txt"))), 1936)

# ---- counterfactual: strict scoring on single-call C# configs
for tech,asis,strict in (("baseline+no-test-output",37,37),("baseline",41,33),("context",48,41)):
    g=[r for r in cs if r['technique']==tech]
    chk(f"{tech} as scored", round(100*sum(T(r['passed']) for r in g)/len(g)), asis)
    chk(f"{tech} strict", round(100*sum(1 for r in g if T(r['passed']) and T(r['format_strict']))/len(g)), strict)

# ---- cost / totals
tot=py+cs+rep+probe+rows("data/results/results_ablation_title_only_python.csv")+rows("data/results/results_ablation_title_only_csharp.csv")+rows("data/results/results_prescreening_superseded.csv")
chk("total runs", len(tot), 1554)
chk("total cost", round(sum(float(r['cost_usd'] or 0) for r in tot),2), 2.83)
chk("python arm cost", round(sum(float(r['cost_usd'] or 0) for r in py),2), 1.07)
chk("tokens in (M)", round(sum(int(r['tokens_in'] or 0) for r in tot)/1e6,1), 8.2)
chk("tokens out (M)", round(sum(int(r['tokens_out'] or 0) for r in tot)/1e6,2), 0.66)


# ---------------------------------------------------------------- the code
# Claims the report makes about what the harness does, checked against source
# rather than against prose, because prose drifts and source does not.
SRC = (R / "src/experiments/run_experiments.py").read_text(encoding="utf-8")
chk("MAX_FILE_CHARS", "MAX_FILE_CHARS = 20000" in SRC, True)
chk("TOTAL_SOURCE_CHARS", "TOTAL_SOURCE_CHARS = 44000" in SRC, True)
chk("MAX_TEST_OUTPUT", "MAX_TEST_OUTPUT = 3000" in SRC, True)
chk("call budget of three", "BUDGET = 3" in SRC, True)
chk("reply cap of 2,048 tokens", '"max_tokens": 2048' in SRC, True)
chk("localisation pad of 70 lines", "def localize(content, spans, lang, pad=70)" in SRC, True)
chk("four matching tiers", all(f'"{t}"' in SRC for t in ("exact", "trailing_ws", "reindent", "whitespace_only")), True)
chk("ambiguous refused, not guessed", 'return None, None, "ambiguous"' in SRC, True)
chk("format_strict is a max over attempts", 'result["format_strict"] = max(' in SRC, True)
chk("compiled is a max over attempts", 'result["compiled"] = max(' in SRC, True)
chk("baseline and context run at temperature 0", "call_model(model_id, messages, 0, 0.0)" in SRC, True)
chk("sampling runs at 0.8", "call_model(model_id, messages, k, 0.8)" in SRC, True)
chk("cache keyed on run index and temperature", 'h.update(f"{run_index}|{temperature}".encode())' in SRC, True)
chk("blind-retry withholds the reason", 'if ablate == "blind-retry"' in SRC and
    '"That did not work. Try a different fix."' in SRC, True)
chk("feedback names the failing check", 'f"That did not work ({reason}). Try a different fix."' in SRC, True)
chk("NuGetAudit disabled", "-p:NuGetAudit=false" in SRC, True)
chk("test attributes parsed", "Fact|Theory|Test|TestCase|TestMethod" in SRC, True)
chk("suite rule in both backends", SRC.count('return False, "regression_in_suite", out'), 2)
chk("suite timeout never counted as a regression", SRC.count('return False, "suite_timeout", out'), 2)

# ------------------------------------------------- the runs those rules gave
multi = [r for r in py + cs + rep if r["technique"] in ("feedback", "sample", "feedback+blind-retry")]
chk("no 3-call run was cut short before failing",
    sum(1 for r in multi if int(r["calls"]) < 3 and not T(r["passed"])), 0)
chk("no run hit the suite timeout",
    sum(1 for r in py + cs + rep if r["reason"] in ("suite_timeout", "target_tests_timeout")), 0)

# strict marker scoring, per model, on the C# main experiment
for model, tol, strict in (("llama-70b", 56, 28), ("phi-4", 26, 26), ("qwen-coder-32b", 63, 63)):
    g = [r for r in cs if r["model"] == model]
    chk(f"{model} C# tolerant rate", round(100 * sum(T(r["passed"]) for r in g) / len(g)), tol)
    chk(f"{model} C# strict rate",
        round(100 * sum(1 for r in g if T(r["passed"]) and T(r["format_strict"])) / len(g)), strict)

# the two harness failures the paper reports from the log
LOG = (R / "logs/experiments_csharp.log").read_text(encoding="utf-8", errors="replace")
setup_skips = re.findall(r"SKIP: setup failed - pre-fix build failed:(.*)", LOG)
chk("cells skipped when dependencies moved",
    sum(1 for l in setup_skips if "Abstractions" in l or "ConfigurationManager" in l or "MA0183" in l), 54)
chk("cells skipped by the restore cache",
    sum(1 for l in setup_skips if "assets.json" in l or "cannot access the file" in l), 9)

# ------------------------------------------------- the manual verification
verd = rows("data/analysis/passing_patch_verdicts.csv")
chk("verified runs", len(verd), 34)
vc = collections.Counter(r["verdict"] for r in verd)
chk("verified runs correct", vc["correct"], 22)
chk("verified runs overfitted", vc["overfitted"], 8)
chk("verified runs divergent", vc["divergent"], 4)
chk("instances with a verified pass", len({(r["repo"], r["pr_number"]) for r in verd}), 8)
overfit_inst = {(r["repo"].split("/")[-1], r["pr_number"]) for r in verd if r["verdict"] == "overfitted"}
chk("only two instances produced overfitted patches", overfit_inst,
    {("Polly", "2638"), ("AutoMapper", "4645")})
chk("Polly#2638 overfitted runs", sum(1 for r in verd if r["pr_number"] == "2638" and r["verdict"] == "overfitted"), 3)
chk("AutoMapper#4645 overfitted runs", sum(1 for r in verd if r["pr_number"] == "4645" and r["verdict"] == "overfitted"), 5)

# the developer fixes the two worked examples describe
d2638 = (R / "data/devfix/App-vNext_Polly_2638.diff").read_text(encoding="utf-8", errors="replace")
chk("Polly#2638 developer widens to long before Math.Min",
    "(int)Math.Min((long)maxQueueingActions + maxParallelization, int.MaxValue)" in d2638, True)
d2370 = (R / "data/devfix/FluentValidation_FluentValidation_2370.diff").read_text(encoding="utf-8", errors="replace")
chk("FluentValidation#2370 changes == -1 to < 0",
    "comparer.Compare(to, from) == -1" in d2370 and "comparer.Compare(to, from) < 0" in d2370, True)



# ------------------------------------------- the Python failure taxonomy
# Hand-classified over the saved baseline patches; the report says so. The
# totals and the "would not apply" category are still checkable mechanically.
import json
tax = json.loads((R / "data/analysis/failure_taxonomy_python.json").read_text(encoding="utf-8"))
chk("taxonomy covers the Python baseline runs", sum(tax.values()),
    len([r for r in py if r["technique"] == "baseline"]))
chk("taxonomy: would not apply", tax["A. patch would not apply"], 31)
chk("taxonomy: wrong location", tax["B. applied, but edited lines the developer never touched"], 60)
chk("taxonomy: right lines, wrong fix", tax["C. right lines, wrong fix"], 41)
base_py = [r for r in py if r["technique"] == "baseline"]
chk("category A matches the results file",
    sum(1 for r in base_py if not T(r["applied"])), tax["A. patch would not apply"])
chk("no Python baseline run passed", sum(1 for r in base_py if T(r["passed"])), 0)


# -------------------------------------------- the expansion screening queue
# No committed script writes screening_queue.csv, so assert that the rules in
# build_expansion_benchmark.py still select exactly the 21 rows it holds.
RELEASE = re.compile(r"^\s*[\w.]*\s*v?\d+\.\d+(\.\d+)?\s*$", re.I)
REVERT = re.compile(r"^\s*revert\b", re.I)
CAP = 6
v2 = [r for r in rows("data/validation/validated_csharp_pass2.csv") if (r.get("repo") or "").strip()]
chk("second C# pass, validated", len(v2), 47)
kept = [r for r in v2 if not RELEASE.match(r["title"]) and not REVERT.match(r["title"])]
chk("dropped as a release PR", sum(1 for r in v2 if RELEASE.match(r["title"])), 1)
chk("dropped as a revert", sum(1 for r in v2 if REVERT.match(r["title"])), 1)
sig = collections.defaultdict(list)
for r in kept:
    sig[(r["test_files"], r["source_files"], r["source_lines_changed"])].append(r)
deduped = [sorted(g, key=lambda r: int(r["pr_number"]))[0] for g in sig.values()]
chk("dropped as a backport duplicate", len(kept) - len(deduped), 1)
by_repo = collections.defaultdict(list)
for r in deduped:
    by_repo[r["repo"]].append(r)
selected, over = set(), 0
for repo, rs in by_repo.items():
    rs.sort(key=lambda r: r["merged_at"], reverse=True)
    selected |= {(r["repo"], r["pr_number"]) for r in rs[:CAP]}
    over += max(0, len(rs) - CAP)
chk("dropped over the 6-per-project cap", over, 23)
chk("the cap bound on NLog only",
    {repo.split("/")[-1] for repo, rs in by_repo.items() if len(rs) > CAP}, {"NLog"})
chk("queued for screening", len(selected), 21)
chk("screening_queue.csv is exactly what the rules select",
    selected == {(r["repo"], r["pr_number"]) for r in rows("data/screening/screening_queue.csv")}, True)


# ------------------------------------------------- the malformation shapes
# 79/52/30 are counts of marker LINES across every recovered reply, not of
# runs: they sum to 161 over 148 malformed runs because one reply can carry
# several edit blocks. Counted exactly as analyze_markers.py counts them,
# using the harness's own parser, over the replies that parse but are not
# strict.
import importlib.util
_spec = importlib.util.spec_from_file_location("_rx", R / "src/experiments/run_experiments.py")
_rx = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_rx)
_shapes = collections.Counter()
for _f in sorted((R / "data/patches").glob("*.txt")):
    _text = _f.read_text(encoding="utf-8", errors="replace")
    _blocks, _strict = _rx.parse_blocks(_text)
    if _strict or not _blocks:
        continue
    for _line in _text.splitlines():
        _st = _line.strip()
        if _rx.OPEN_RE.match(_line) and not re.match(r"^<{7} SEARCH$", _st):
            _shapes[_st] += 1
        elif _rx.CLOSE_RE.match(_line) and not re.match(r"^>{7} REPLACE$", _st):
            _shapes[_st] += 1
chk("bare <<<<<<< marker lines", _shapes["<<<<<<<"], 79)
chk("bare >>>>>>> marker lines", _shapes[">>>>>>>"], 52)
chk(">>>>>>> SEARCH marker lines", _shapes[">>>>>>> SEARCH"], 30)
chk("the three shapes are the whole of the malformation",
    sum(_shapes.values()), 79 + 52 + 30)

print(f"PASS {len(OK)}   FAIL {len(BAD)}\n")
for b in BAD: print("  MISMATCH:", b)

sys.exit(1 if BAD else 0)
