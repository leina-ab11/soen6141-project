# One Pipeline, Two Languages

A program repair benchmark built by a single pipeline and pointed at **Python**
and **C#**, with no rule changed between the two arms.

SOEN 6141 — AI-Driven Software Improvement and Repair · Concordia University,
Fall 2026 · Leina Abdelwahab (40356770)

**Report:** [`report/report.pdf`](report/report.pdf) — build with `cd report && make`

---

## What this is

A repair benchmark is a fixed set of broken programs plus an automatic way to
decide whether a proposed fix is correct. This one contains **70 instances
across 11 repositories**, mined from merged pull requests, validated against a
fail-to-pass oracle, and screened by hand with a written reason recorded for
every rejection.

Existing benchmarks each cover one language and were each built by a different
team using different rules, so a cross-language difference in repair results
cannot be attributed to the language, the projects, or the pipeline. This
project removes one of those three by using one pipeline for both arms. The
question is not which language is easier to repair; it is *where in the process
the language asserts itself.*

### The three findings

1. **Construction.** The C# compiler rejected 7 non-bug candidates before any
   test ran. In Python the identical pattern — a feature's new test run against
   the old code — raises `ImportError`, which *is* a test failure, so the
   fail-to-pass oracle accepts it. Python removed **zero** non-bugs
   automatically; all 9 were caught by hand.
2. **Calibration.** C# reaches a 41% baseline pass rate. Python returns
   **zero** passes in 533 runs, despite 82% of its patches applying cleanly.
3. **Technique.** At equal call budget, nothing beat simply retrying. Telling
   the model *which check its patch failed* was worth **0 points** — the same
   15 of 27. This replicated on 21 independent instances as the identical raw
   count (15 of 63 both times).

One mechanism explains the first three: the compile step turns vague, late
failures into precise, early ones.

### Two things that qualify the numbers

- **Malformed edit markers barely matter.** Across 906 runs they were the sole
  cause of failure in **8 (0.9%)**. Patches recovered from malformed markers
  passed at 16% against 13% for well-formed ones. Format compliance and repair
  ability are different skills — see `analyze_markers.py`.
- **A quarter of the passes are not repairs.** All 23 distinct passing C#
  patches were read against the developer's own fix: 15 correct, 4 overfitted,
  4 divergent. Reported pass rates are upper bounds —
  see [`docs/verification_passing_patches.md`](docs/verification_passing_patches.md).

---

## Reproducing the numbers

Everything quoted in the report is recomputed from the committed CSVs:

```bash
python report_numbers.py          # every figure in the report
python analyze.py --md            # the three outcome tiers, by technique and model
python analyze_markers.py         # the malformed-marker analysis
python verify_patches.py          # rebuild the patch / developer-fix pairs
python verify_finding1.py         # the construction asymmetry, against the data
```

Only `verify_patches.py` needs the network (it fetches each developer fix from
the merge commit); pass `--no-fetch` to reuse `devfix/`.

### Setup

```bash
pip install -r requirements.txt          # requests, python-dotenv
cp .env.example .env                     # then add your own keys
```

`.env` is gitignored and holds `GITHUB_TOKEN` (mining) and `OPENROUTER_API_KEY`
(experiments). No credential is committed. Re-running the experiments needs
Python 3.11+ and, for the C# arm, the .NET SDK.

---

## The pipeline

```
GitHub PRs ──► candidates ──► validated ──► screened ──► frozen ──► results
   mining        oracle        by hand      localised    + runs
     303           109            70           53         1,554
```

| stage | script | output |
|---|---|---|
| 1. Mine | `mine_prs_python.py`, `mine_prs_csharp.py` | `candidates*.csv` |
| 2. Validate (fail-to-pass oracle) | `validate_candidates.py`, `validate_candidates_csharp.py` | `validated*.csv`, `drops*.csv` |
| 3. Gather screening evidence | `screen_evidence.py` | `evidence_v2.md` |
| 4. Apply screening verdicts | `screen_apply.py`, `apply_screen_v2.py` | `screened*.csv`, `screening_drops.csv` |
| 5. Run experiments | `run_experiments.py` | `results*.csv`, `patches/` |
| 6. Analyse | `analyze.py`, `analyze_markers.py`, `verify_patches.py`, `report_numbers.py` | tables in the report |

**Stage 2 — the oracle.** Check out the parent of the merge commit; copy in
*only* the PR's test files; run them and require failure; check out the merge
commit; run them again and require success. Both must hold. This is the
Defects4J / BugsInPy criterion.

**Stage 4 — screening.** The oracle cannot tell a bug fix from a feature: a new
feature's test also fails before and passes after. Every validated diff was
read by hand. Reasons for all rejections are in `screening_drops.csv` and
`screening_report.md`.

**Stage 5 — localisation.** `git diff -U0 <merge>~1 <merge>` gives the lines
the developer's fix touched; each hunk is grown to the enclosing declaration
±70 lines. That region, not the whole file, goes in the prompt. This is
*perfect fault localisation* — a disclosed assumption that makes the task
easier than real APR.

---

## The data files

The scripts read these by bare filename from the repository root, so **do not
move them** without updating the scripts.

### Benchmark

| file | rows | what |
|---|---|---|
| `candidates.csv` | 72 | mined Python PRs |
| `candidates_csharp.csv` | 30 | mined C#, first pass |
| `candidates_csharp_v2.csv` | 201 | mined C#, expansion |
| `candidates_csharp_v3.csv` | 138 | expansion after dropping Humanizer |
| `validated.csv` / `validated_csharp.csv` / `validated_v2.csv` | 52 / 10 / 47 | passed the oracle |
| `drops.csv` / `drops_csharp.csv` / `drops_v2.csv` | 20 / 20 / 93 | rejected, each with a reason |
| `screening.csv` | 62 | hand verdicts, frozen set |
| `screened.csv` | **53** | **the frozen benchmark** (44 Python + 9 C#) |
| `screened_final.csv` | **70** | **the full benchmark** (44 Python + 26 C#) |

### Results

| file | runs | what |
|---|---|---|
| `results.csv` | 528 | **Python** main experiment, 4 techniques × 3 models × 44 |
| `results_csharp.csv` | 162 | **C#** main experiment, 6 configurations × 3 models × 9 |
| `results_expanded.csv` | 216 | C# replication (189 after screening, on 21 instances) |
| `results_title_only.csv` | 415 | ablation: title only, no buggy code |
| `results_title_only_csharp.csv` | 60 | the same, C# |
| `results_unscreened.csv` | 168 | pre-screening run, superseded |
| `results_probe.csv` | 5 | a far stronger model on 5 Python instances |

> **`results.csv` is Python only and `results_csharp.csv` is C#.**
> `run_experiments.py` writes to `results.csv` by default, so pass
> `--results results_csharp.csv` for the C# arm. Both arms writing the same
> default is what caused a branch merge to silently drop the C# file; it was
> recovered in commit `1864db0`.

Outcome columns: `applied` (a patch was built and written), `compiled` (the
project still builds — **C# only**, blank in Python by design) and `passed`
(the target tests pass). `format_strict` records whether the reply obeyed the
exact marker syntax, separately from whether a patch could be built from it.
`match_mode` records which of the four matching tiers applied the patch.

### Raw model output

`patches/` holds all **1,936** saved replies, named
`<lang>_<repo>_<pr>_<model>_<technique>[_a<n>|_s<n>].txt`. `devfix/` holds the
developer's own fix for each verified instance, as a diff.

---

## Experimental design

Three open-weight models through OpenRouter: **Qwen2.5-Coder-32B**,
**Phi-4 (14B)**, **Llama-3.3-70B**. Temperature 0 except sampling (0.8, which
it needs to produce distinct draws). Equal call budget of 3 everywhere, so the
comparison is between ideas rather than amounts of compute.

| configuration | calls | what it adds |
|---|---|---|
| `baseline` | 1 | issue title, localised buggy region, failing test output |
| `baseline+no-test-output` | 1 | baseline minus the test output (ablation) |
| `context` | 1 | plus the failing test's own source |
| `sample` | 3 | three independent draws, first passing patch wins |
| `feedback+blind-retry` | 3 | three turns in one conversation (ablation) |
| `feedback` | 3 | the same, plus a message naming which check failed |

Patches come back as `<<<<<<< SEARCH / ======= / >>>>>>> REPLACE` blocks and
are matched in four tiers — exact, trailing whitespace, re-indented,
whitespace-only. A search string matching more than once is refused as
`ambiguous`, never guessed.

Total: **1,554 runs, 8.2M input and 0.66M output tokens, \$2.83.**

---

## Documents

| file | what |
|---|---|
| [`report/report.tex`](report/report.tex) | the final report (IEEE conference format) |
| [`docs/verification_passing_patches.md`](docs/verification_passing_patches.md) | every passing patch read against the developer's fix |
| [`docs/method-qa.md`](docs/method-qa.md) | method questions and answers, in detail |
| [`docs/presentation-script.md`](docs/presentation-script.md) | the final presentation script |
| [`docs/screening_v2.md`](docs/screening_v2.md) | screening notes for the expansion |
| `screening_report.md` | generated: the screening funnel |
| `analysis.md` | generated: outcome tiers by technique and model |
| `review_passing_patches.md` | generated: patch / developer-fix pairs |
| `finding1_evidence.md` | generated: the construction asymmetry, checked against the data |

---

## Known limitations

Stated in full in Section VI of the report. The short version:

- **Nine C# instances × three models** means every main-experiment figure rests
  on 27 runs; one changed outcome moves a percentage by 3.7 points.
- **Different repositories** — 3 Python against 8 C#, chosen separately.
  *Nothing here can be attributed to the language itself.*
- **Python is uniformly zero**, so that arm cannot rank techniques at all.
- **One run per configuration at temperature 0** — no variance estimate, so
  technique differences are descriptive and no significance is claimed.
- **The retry message is terse.** It names the failing check and does not
  include the compiler diagnostic. The null result is about *this* level of
  feedback.
- **Disclosed assumptions**: perfect fault localisation, tolerant matching,
  lenient marker parsing, and `NuGetAudit` disabled for reproducibility (the
  audit consults a live advisory database, which would make oracle outcomes
  depend on the date you run them).
- **One suite is flaky.** Two identical Polly patches produced
  `regression_in_suite` and `PASSED` on separate runs.

## AI assistance

Disclosed in full at the end of the report, as the course policy requires.
Claude (Anthropic) assisted with scripting, debugging, analysis tooling and
writing. The research question, the experimental design, all 109 screening
verdicts, and the correctness judgements in the patch verification are the
author's own.
