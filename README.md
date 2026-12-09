# One Pipeline, Two Languages: A Program Repair Benchmark in Python and C#

**Leina Abdelwahab** (40356770) · Gina Cody School of Engineering and Computer
Science, Concordia University
SOEN 6141 — AI-Driven Software Improvement and Repair, Fall 2026

**Report:** [`report/report.pdf`](report/report.pdf) · **Slides:** [`docs/slides.pdf`](docs/slides.pdf)
**Archived artifact:** [10.5281/zenodo.25021969](https://doi.org/10.5281/zenodo.25021969)

---

## 1. Overview

This repository contains the artifact for a study of automated program repair
(APR) benchmark construction. Its subject is methodological rather than
technical: it asks what changes when a single benchmark-construction and
evaluation pipeline is applied to two programming languages without
modification.

Established repair benchmarks each target one language and were each produced
by a different research group under different inclusion rules — Defects4J for
Java, BugsInPy for Python, GitBug-Java for recent Java defects, SWE-bench for
repository-level issues. A difference in repair performance observed across
two such benchmarks is therefore confounded three ways: it may be attributable
to the language, to the particular projects sampled, or to the construction
pipeline itself. The published artifacts provide no means of separating these
factors.

This study eliminates the third confound. One miner, one validation oracle,
one screening protocol, one experimental harness, one prompt template and one
patch parser were applied to a Python arm and a C# arm, with no rule altered
between them. The research question is correspondingly narrow and empirically
tractable: **at which stage of the benchmark lifecycle does the choice of
language exert an effect?**

The resulting benchmark comprises **70 instances drawn from 11 repositories**,
mined from **15 repositories queried in total**, each validated against a
fail-to-pass oracle and screened manually, with a documented exclusion
rationale recorded for every rejected candidate. Fifty-three instances were
frozen prior to any model execution; the rest enter only through the expansion
of the C# arm, reported separately. Evaluation covers
three open-weight language models under six configurations, totalling 1,554
runs at a marginal cost of US$2.83.

## 2. Contributions

**C1 — A two-language repair benchmark produced by a single pipeline.** 70
instances across 11 repositories, mined from merged pull requests dated after
every evaluated model's training cutoff, with full provenance from candidate
through rejection or inclusion.

**C2 — Evidence that compilation functions as a screening oracle.** In the C#
arm the compiler rejected 27 candidates at the build step before any test
executed, 20 of them because the test referred to an API the pre-fix code did
not have. In Python candidates of that kind satisfied the fail-to-pass
criterion and required manual removal. The language therefore
determines benchmark composition prior to any model being involved.

**C3 — A null result on repair technique at matched budget.** Under equal call
budgets, no configuration outperformed simply retrying. Supplying the model
with the identity of the check its previous patch failed yielded no
improvement whatsoever. The result held at identical raw counts when the C#
arm was expanded to 21 instances, 12 of them new.

**C4 — A separation of edit-format compliance from repair capability.**
Malformed edit markers were the sole cause of failure in 8 of 906 scored runs
(0.9%).
Pooled, patches recovered from malformed output succeed at a marginally higher
rate than well-formed output, but that comparison is confounded by model;
within the one model that malforms often, the effect is small and negative.
What the measurement shows is that strict-format scoring reports a property of
the parser rather than of the model.

**C5 — Manual verification of patch correctness.** All 23 distinct passing C#
patches were compared against the corresponding developer fix. Four were
overfitted to their tests, and those four account for 8 of the 34 runs behind
them, so reported pass rates overstate repair by roughly a quarter.

## 3. Methodology

### 3.1 Mining

**Repositories were selected against five requirements**, all practical
rather than scientific. A repository had to be public and open-source; a
library rather than an application, so its suite is unit-level and finishes in
minutes; tested with a framework the harness can drive (pytest in Python;
xUnit, NUnit or MSTest in C#); active enough to supply merged pull requests
touching code and tests inside the window; and — decisively — able to build
and run its tests from an arbitrary historical commit. That last one fails
most often, which is why the C# miner records whether a repository pins an SDK
through `global.json`, and it is what removed `Humanizr/Humanizer`. No
criterion refers to the defects themselves, so the selection cannot favour
easy bugs, but it does confine the study to popular, well-tested libraries —
recorded in section 7.

Merged pull requests were retrieved from the GitHub API within a fixed date
window and retained where they modified at least one test file and at least
one non-test source file, with no more than 50 source lines changed. Test
files were identified by path convention; generated artifacts (`obj/`, `bin/`,
`*.Designer.cs`, `AssemblyInfo.cs`) were excluded from the source count.

**Fifteen repositories were queried**: five Python over January–September
2026 and ten C# over June 2025–November 2026. Eleven survive into the
benchmark, and they drop out at three separate points:

- `arrow-py/arrow` and `encode/httpx` produced no candidate matching the
  filter, leaving the Python arm on `pallets/click`, `Textualize/rich` and
  `psf/requests`.
- `Humanizr/Humanizer` was excluded because its build could not be made to
  run, and it was large: 63 of the 231 mined C# candidates were its, and 61 of
  those never reached the oracle, which is why the funnel's second row is 170
  and not 231. The other two failed at restore.
- `restsharp/RestSharp` reached validation but lost all 15 candidates there,
  10 to test-runner errors and 5 to builds failing against pre-fix code.

Both windows fall entirely after the training cutoffs of all three evaluated
models, the latest of which is June 2024, which constitutes the study's
contamination control. This is a property of the sampling frame
rather than a post-hoc argument.

### 3.2 Validation

Each candidate was subjected to the fail-to-pass oracle introduced by
Defects4J and adopted by BugsInPy. The procedure checks out the parent of the
merge commit, applies only the pull request's test files, and requires those
tests to fail; it then checks out the merge commit and requires the same tests
to pass. Both conditions must hold. Of 303 candidates, 109 satisfied the
criterion; each rejection was recorded with a machine-readable reason.

Two adaptations were required for the C# arm. Because `dotnet test` selects
tests by name rather than by path, test files were parsed for `[Fact]`,
`[Theory]`, `[Test]`, `[TestCase]` and `[TestMethod]` attributes and a filter expression
constructed from the discovered method names. Because test projects commonly
multi-target, the harness reads `TargetFrameworks` and pins build and test
execution to the highest framework for which a runtime is installed.
Additionally, `NuGetAudit` was disabled: the audit consults a live advisory
database, which would otherwise make oracle outcomes a function of the
execution date rather than of the code under test.

### 3.3 Screening

The fail-to-pass criterion cannot discriminate a defect repair from a feature
addition, since a newly added feature's test also fails before and passes
after. All 109 validated diffs were therefore read individually against one
rule: **keep a pull request only if it corrects behaviour that was wrong** — a
crash, an incorrect result, or a mishandled edge case.

Not every validated candidate was queued. Four mechanical rules, all in
`src/screening/build_expansion_benchmark.py`, cut the second C# pass from 47
validated candidates to 21:

| rule | dropped |
|---|---|
| release pull request (bundles many changes, no single defect) | 1 |
| revert (the defect is the previous PR, not released code) | 1 |
| backport with an identical change set (would count one bug twice) | 1 |
| over the 6-per-project cap, most recently merged kept | 23 |
| **queued for screening** | **21 of 47** |

The cap applies to every project equally; only `NLog` exceeded it, losing 23
of its 29, and `NLog` alone had supplied 32 of the 47. The rules turn on merge
date and on the shape of the change, never on anything about the defect, and
predate any model run on those instances. 83 of the 109 validated candidates
were therefore read; the other 26 were never queued.

Thirteen of the 83 were dropped, nine from the frozen set and four from the
expansion:

| dropped because it | instances |
|---|---|
| adds a feature, or changes behaviour that was not wrong | 8 |
| duplicates a fix already in the set | 2 |
| touches only tests | 1 |
| is a merge commit rather than a fix | 1 |
| changed behaviour that was already correct | 1 |
| **total** | **13** |

Each drop carries a written reason rather than a category code alone, because
the categories were not known in advance. Pure refactors, documentation-only
changes and dependency bumps were all anticipated and none occurred, while
duplication was not anticipated and occurred twice. A case that could not be
argued either way would have been dropped rather than kept, since a case the
author cannot defend should not become evidence, but no instance needed that
rule: every verdict in `screening_verdicts_frozen.csv` is a plain `keep` or
`drop`.

The judgement was recorded, not remembered. `build_screening_worksheet.py`
generates a worksheet carrying each pull request's body and the title of any
issue it closes; every row is then marked `keep` or `drop` with a free-text
reason, which the tooling requires for each drop. Seventy instances were
retained. Exclusions and their reasons are in
`data/screening/screening_drops.csv`, counts in `docs/screening_report.md`.

### 3.4 Localisation and freezing

For each retained instance, `git diff -U0 <merge>~1 <merge>` identifies the
lines modified by the developer's fix; each hunk is expanded to the enclosing
declaration ±70 lines. This region, rather than the complete file, is supplied
in the prompt. The study therefore assumes **perfect fault localisation**: the
model is informed where the defect resides and need only produce the
correction. This renders the task easier than unassisted APR and is disclosed
as a limiting assumption rather than defended as a design decision.

The benchmark was frozen at 53 instances (44 Python, 9 C#) before any model
call was issued. The remaining 17 C# instances were mined and screened
subsequently, and the 12 of them that were run are reported exclusively in the
expanded C# arm described in section 4.3; they are never pooled with the frozen
set. Admitting instances mid-experiment, when
model performance on candidate instances is already observable, would
constitute selection on the outcome.

### 3.5 Experimental design

Three open-weight models were evaluated via OpenRouter:
Qwen2.5-Coder-32B-Instruct, Phi-4 (14B) and Llama-3.3-70B-Instruct. Open
weights make the choice auditable and the study repeatable by anyone, and the
three span 14B to 70B parameters, so a result holding across all of them is not
a property of one model's size. Temperature was fixed at 0 except for the
sampling configuration, which requires 0.8 to yield distinct draws. All
configurations were allotted an identical call budget of three, so that the
comparison isolates technique rather than compute.

| configuration | calls | prompt content |
|---|---|---|
| `baseline+no-test-output` | 1 | issue title and localised defective region (ablation) |
| `baseline` | 1 | issue title, localised defective region, and failing test output |
| `context` | 1 | baseline plus the failing test's own source — the retrieval arm |
| `sample` | 3 | three independent draws; first passing patch accepted |
| `feedback+blind-retry` | 3 | three turns in one conversation, each attempt seeing the rejected ones, with no reason given (ablation) |
| `feedback` | 3 | as blind retry, plus the identity of the check the previous patch failed |

**Prompt budget**, identical in both arms with no language-conditional rule:

| limit | value |
|---|---|
| any one source file | 20,000 characters |
| source in the prompt, total | 44,000 characters |
| failing test output | last 3,000 characters |
| reply | 2,048 tokens per call |

The budget keeps every prompt inside the smallest context window among the
three models, Phi-4's 16K; letting Llama use its 128K would have made the
study a comparison of context sizes rather than of techniques. Observed: the
largest prompt was 15,485 tokens, and over the single-call configurations,
where one run is one prompt, the medians were 3,782 in Python and 1,614 in C#. It is enforced by the character limits, not by a token check, so a larger
source region would have exceeded the window silently.

Patches are returned as `<<<<<<< SEARCH / ======= / >>>>>>> REPLACE` blocks and
matched against the source in four tiers: exact, trailing-whitespace,
re-indented and whitespace-only. A search string matching more than once is
rejected as `ambiguous` rather than resolved heuristically.

Outcomes are recorded at three tiers: `applied` (a patch was constructed and
written), `compiled` (the project still builds) and `passed` (the target tests
succeed). `passed` is stricter than the criterion that admitted the
instance: the target tests must pass **and** the project's whole suite must
then pass, so a patch that fixes the reported defect while breaking something
else is recorded as `regression_in_suite`, not as a repair. That happened 7
times across the runs reported here — once in the frozen set, six in the
expansion. Its raw file holds 12, but six of those fall on
instances screening later rejected and are counted nowhere. A suite that
cannot finish inside its timeout is recorded separately as `suite_timeout`,
never as a regression; no run reached that case. Both backends do this
identically.

Scoring on the target tests alone — the weaker rule much repair work
reports — leaves the frozen set almost unchanged (only the no-test-output
ablation moves, 37% to 41%) but raises the expansion's baseline from 21% to
27% and blind retry from 24% to 27%, at which point three attempts are no
better than one. The claim that attempts buy repairs depends on the regression
check in the expansion. The intermediate tier exists only in the C# arm; in Python it is
recorded as empty and never as a pass. This asymmetry is an object of study,
not a deficiency in the data.

## 4. Results

**Which data each result uses.** A *run* throughout is one (instance, model,
configuration) cell. Two datasets are reported and never pooled.
The **frozen set** is the 53 instances fixed before any model ran: 44 Python
under four configurations (528 runs, `data/results/results_python.csv`) and 9
C# under all six (162 runs, `data/results/results_csharp.csv`). The
**expansion** is the C# arm grown to 26 instances, of which 21 were run under
three configurations (189 runs,
`data/results/results_csharp_replication.csv` — the filename is historical).
The expansion contains the frozen nine, so section 4.3 decomposes it rather
than reading it as a second sample. Only the frozen C# set carries all six
configurations, so every comparison between configurations is made there.

### 4.1 Construction (C2)

| stage | Python | C# | total |
|---|---|---|---|
| candidates mined | 72 | 231 | 303 |
| put through the oracle | 72 | 170 | 242 |
| satisfied the oracle | 52 | 57 | 109 |
| queued for manual screening | 52 | 31 | 83 |
| retained after screening | 44 | 26 | **70** |

The same 70 instances divide again by *when* they were made — this is not a
further stage of the funnel, and it sums back to 70:

| | Python | C# | total |
|---|---|---|---|
| frozen before any model ran | 44 | 9 | 53 |
| added afterwards | + 0 | + 17 | + 17 |
| **the finished benchmark** | **44** | **26** | **70** |

Seven C# candidates were rejected at the build step in the first mining pass
and 27 across both, before any test executed, because the newly added test
invoked an API that the fix itself introduced. In 20 of the 27 the recorded
compiler output names that cause directly (`CS1061`, `CS0117`, `CS0122`,
`CS7036`, `CS1503`, `CS1929`, `CS0407` — a member, overload or type the test
refers to and the pre-fix code does not have); the remaining seven recorded no
diagnostic and are counted as build failures and nothing more.

The Python arm rejected no candidate automatically: the equivalent test raises
`ImportError`, which the oracle correctly interprets as a failure, so such
candidates pass validation and must be identified by manual inspection. All
eight Python screening drops were caught that way, five of them features or
behaviour changes rather than fixes.

### 4.2 Calibration (floor effect in the Python arm)

| | Python | C# | expansion |
|---|---|---|---|
| runs | 528 | 162 | 189 |
| patch applied | 82% | 94% | 88% |
| of applied, failed to compile | — | 13% | 32% |
| passed | **0%** | 48% | 23% |

Across 533 Python runs — four configurations, three models, 44 instances, plus
a five-instance probe using a substantially more capable model — no patch
repaired a defect. This is not attributable to harness failure: 82% of those
patches parsed and applied cleanly.

The design sets a calibration band — above 80% success the bugs are too easy,
below 10% too hard, with the 50-line cap as the lever. C# lands inside it;
Python at zero falls through the floor. The cap was not changed, because the
two confounds a cap would address were both rejected: training contamination
is excluded by the sampling window, and instance size by restriction, since
Python remains at 0 of 132 runs over the 11 instances whose fixes span five
lines or fewer.

**Where the Python failures sit.** The 132 Python baseline runs (44 instances
× 3 models) sort into the categories this design anticipates:

| category | runs (of 132) | % of 132 |
|---|---|---|
| patch would not apply | 31 | 23% |
| applied, but edited lines the developer never touched | 60 | 45% |
| right lines, wrong fix | 41 | 31% |
| **total** | **132** | **100%** |

The fourth category — a patch that passes while changing behaviour — cannot
arise here because nothing passed; it is measured on the C# arm in section 4.5.
The largest single category is *wrong location*, even though the prompt names
the location. The classification is by hand over the saved patches and is
recorded in `data/analysis/failure_taxonomy_python.json`.

The consequence is that the Python arm cannot rank techniques, since a floor
effect at zero renders all configurations tied. The technique comparison
therefore rests on the C# arm alone.

### 4.3 Technique at matched budget (C3)

| configuration | calls | passed | rate |
|---|---|---|---|
| baseline, no test output | 1 | 10/27 | 37% |
| baseline | 1 | 11/27 | 41% |
| context | 1 | 13/27 | 48% |
| sample | 3 | 14/27 | 52% |
| blind retry | 3 | 15/27 | 56% |
| feedback (told which check failed) | 3 | 15/27 | **56%** |

Pass rate increases with the number of attempts. The final two rows are
identical: both issue three calls within one conversation, and the difference
between them is that the latter also reports which check the previous patch
failed. That information produced no improvement.

**The C# arm was then expanded, not replicated.** The benchmark was grown from
9 instances to 30 across 8 repositories (`data/screening/benchmark_expansion_draft.csv`),
with the 9 frozen instances deliberately kept in so that the single-call rate
could be checked at larger *n*, and baseline, feedback and the blind-retry
ablation were re-run over all of them by `scripts/run_csharp_expanded.bat`.
`context` was not re-run, so the expansion compares attempts and explanation
only.

Of the 270 cells that implies, 54 never ran: six of the 30 instances were
skipped at setup because a pre-fix build that had succeeded at validation no
longer succeeded months later (see *Dependencies moved under the benchmark* in
section 7). Screening then rejected 3 of the 24 instances that did run, and
their 27 runs are excluded from every pass rate in this document. What remains is 189 runs
over 21 instances: the 9 frozen ones repeated and 12 of the 17 added afterwards.

Baseline 13/63 (21%), blind retry 15/63 (24%), feedback 15/63 (24%). The
equality held again at identical raw counts.

Because the expansion contains the original nine rather than avoiding them,
it is decomposed rather than read as a second independent sample. On those nine
it returned 13/27, 14/27 and 14/27 against the frozen run's 11/27, 15/27 and
15/27: the same instances, the same models, temperature 0, moving by up to two
runs, which is the only repeated measurement in the study and is the same size
as the differences between configurations. On the 12 instances the frozen set had never
contained, every configuration sat at the floor: 0/36, 1/36 and
1/36, with 92 of those 108 runs producing a patch that applied and only 45 one
that compiled.

What is claimed, therefore, is the equality, which appears at both sizes of the
arm. The levels do not transfer at all: baseline falls from 41% to 21% over the
expansion and to zero on the instances that were new. The nine frozen
instances come from four mature libraries and are markedly easier than the rest
of the C# arm, so every level reported above is a property of those nine rather
than of C# repair.

The interpretation offered is that these models permute rather than diagnose:
retrying is effective because it resamples the output distribution, whereas
diagnostic feedback is not exploited. A caveat applies: the retry message
names the failing check only and omits the compiler diagnostic, so the finding
concerns this level of feedback specifically.

### 4.4 Format compliance versus repair capability (C4)

Format compliance and repair capability are separate columns, and the largest
model is last on the first and at or above the top on the second. Frozen set
only, restricted to the four configurations **both** arms ran — `baseline`,
`context`, `sample` and `feedback` — which is 44 × 4 = 176 runs per model in
Python and 9 × 4 = 36 in C#. The two the Python arm never ran,
`no-test-output` and `blind-retry`, are excluded from both columns:

| model | size | Python format | Python applied | C# format | C# applied |
|---|---|---|---|---|---|
| Qwen2.5-Coder | 32B | 100% | 88% | 100% | 94% |
| Phi-4 | 14B | 96% | 72% | 100% | 89% |
| Llama 3.3 | 70B | **58%** | **88%** | **50%** | **97%** |

Llama is last on format by a wide margin in both languages while leading on
usable patches in C# and tying Qwen for the lead in Python at 154 of 176.

Marker malformation over every scored run — the frozen set's 528 Python and
162 C#, plus all 216 in `results_csharp_replication.csv`:

| | runs | applied | passed |
|---|---|---|---|
| markers well-formed | 758 | 87% | 13% |
| markers malformed | 148 | 81% | **16%** |

Malformed markers occurred in 16% of runs and were heavily concentrated in one
model (Llama 46%, Phi-4 2%, Qwen 1%). The 906 scored runs here are every run
the harness scored, including the 27 on instances screening later rejected,
since whether a reply obeys the edit format does not depend on whether its
instance was a genuine bug.

**How the models behave when the markers come out wrong.** Not randomly. There
are two errors only: the keyword is dropped and the bare bracket run emitted,
or the closing marker is labelled `SEARCH` instead of `REPLACE`. Counted as
marker *lines*, since one reply can carry several edit blocks, that is 79 bare
`<<<<<<<`, 52 bare `>>>>>>>` and 30 `>>>>>>> SEARCH` across the 148 malformed
runs. The separator `=======` is never malformed and the
bracket runs are always the right length and the right way round — the models
have the shape of the format and lose the words.

**Does it affect the quality of the fixes?** Pooled, recovered runs pass more
often than well-formed ones (16% against 13%), but that comparison is
confounded and is not the finding: 93% of malformed replies come from Llama,
which is also the model producing the most usable patches. Within Llama on C#:

| | runs | applied | passed |
|---|---|---|---|
| well-formed | 62 | 95% | 40% |
| malformed | 64 | 92% | 36% |

A small negative effect, about two instances. Neither other model writes
malformed output often enough to compare (Phi-4 has 7 such runs in the whole
study, Qwen 3).

On correctness rather than passing, the manual verdicts of 4.5 crossed against
formatting give 30 well-formed passing runs at 70% correct and 4 malformed at
25% correct. The direction is unfavourable but four observations settle
nothing; this is recorded as a question the study is too small to answer. Of the 148 affected runs, 28 failed to
apply, and only 8 of those failed because no block could be recovered; the
remainder failed on quoting, which is also the dominant failure mode of
well-formed output. An earlier harness revision enforced strict marker syntax. Scoring the
committed C# runs that way costs Llama 28 points — 56% down to 28% — and costs
the other two models nothing (Phi-4 stays at 26%, Qwen at 63%), because half of
Llama's replies are malformed. A regular expression, not repair ability, would
have decided where it ranked.

A complementary concern — that a marker-like line in the supplied source might
be echoed back and mis-parsed — was tested by scanning all 1,936 saved replies
with the harness parser. No such collision occurred, and the construction
procedure precludes the only realistic source of one.

**What strict scoring would have given.** Had the original strict parser been
kept, a malformed reply would have produced no patch and the run would have
failed. On the single-call configurations, where one call gives one format
verdict and the counterfactual is exact:

| configuration | as scored | strict |
|---|---|---|
| baseline, no test output | 37% | 37% |
| baseline | 41% | 33% |
| context | 48% | 41% |

The three-call configurations can only be bounded, because `format_strict` is
recorded as a maximum over a run's attempts: a 1 means *some* attempt was well
formed, not that the one which passed was.

Within that limit, the equality between blind retry and feedback in 4.3 does
not survive strict scoring: the bounds put feedback below blind retry in the
frozen set (37% against 44%) and above it in the expansion (21%
against 19%). Bounds order nothing by themselves, but they cannot both be
tight, so the two are unequal under strict scoring in at least one dataset and
the sign of the gap is not stable across them. A difference that reverses sign between datasets is noise,
and its source here is identifiable — discarding 16% of runs on a criterion
shown above to be unrelated to repair. The tolerant equality held at
identical counts. That is a reason to prefer the tolerant measure, but the
dependence is disclosed because the headline finding rests on it. Section V-D
of the report gives the full table; `src/analysis/analyze_markers.py` recomputes it.

### 4.5 Patch correctness (C5)

| verdict | patches | runs |
|---|---|---|
| correct (equivalent to the developer fix) | 15 | 22 |
| overfitted (defect remains reachable) | 4 | 8 |
| divergent (differs outside the test) | 4 | 4 |
| **total** | **23** | **34** |

Verification was restricted to single-call configurations, for which the saved
file is unambiguously the patch that passed. Weighted by run, 24% of passing
runs carried an overfitted patch; deflating the 41% baseline accordingly
yields approximately 31% genuine repair.

What predicts overfitting is a property of the test rather than of the model.
Of the eight instances with verified passes, the only two that produced an
overfitted patch are the two whose tests assert the *absence* of a symptom;
the six whose tests assert a specific outcome — a parsed value or a particular
exception — produced none. Full per-patch reasoning is given in
[`docs/verification_passing_patches.md`](docs/verification_passing_patches.md).

## 5. Reproduction

```bash
pip install -r requirements.txt     # requests, python-dotenv
cp .env.example .env                # add GITHUB_TOKEN and OPENROUTER_API_KEY
```

`.env` is excluded from version control; no credential is committed.

**Versions used.** The Python arm ran on **CPython 3.13.15**; the harness
builds one virtual environment per repository and installs pytest into it, so
no repository's dependencies affect another's. The C# arm ran on **.NET SDK
10.0.402**. Test projects commonly multi-target, so the harness pins each to
the highest framework with an installed runtime rather than letting the build
choose. For the nine instances of the frozen set it resolved to
`net10.0` seven times and `net8.0` twice; across all 26 C# instances it
resolved to `net10.0` 15 times and `net8.0` 7, and was not recorded for the
remaining 4. The two arms were executed on different machines.

Re-executing the experiments needs Python 3.11 or later and, for the C# arm,
the .NET SDK.

Every quantity reported in the report and above is recomputed from the
committed data by the following, which require no network access and no API
credentials. The one exception is the hand-classified Python failure taxonomy
in section 4.2, which is recorded as a file rather than recomputed:

```bash
python src/analysis/report_numbers.py                  # all figures cited in the report
python src/analysis/audit_report_claims.py             # assert the prose matches them; non-zero exit on any mismatch
python src/analysis/analyze_results.py --md \
       --results data/results/results_python.csv              # tiers, Python (528 runs)
python src/analysis/analyze_results.py --md \
       --results data/results/results_csharp.csv              # tiers, frozen C# (162 runs)
python src/analysis/analyze_results.py --md --screened \
       --results data/results/results_csharp_replication.csv \
       --benchmark data/screening/benchmark_full.csv          # tiers, expansion (189 runs)
python src/analysis/analyze_markers.py                 # the malformed-marker analysis
python src/analysis/verify_construction_asymmetry.py   # the construction asymmetry (C2)
python src/analysis/verify_passing_patches.py --no-fetch   # patch/developer-fix pairs (C5)
```

Omitting `--no-fetch` from the last command re-retrieves each developer fix
from its merge commit.

## 6. Repository structure

Files are grouped by responsibility: each stage of the pipeline has its code
in `src/` and its output in `data/`. Every script resolves paths from the
repository root via `Path(__file__)`, so all of them may be run from any
working directory.

```
src/        mining/       the two miners
            validation/   the fail-to-pass oracle, one per language
            screening/    evidence gathering, verdict application, benchmark assembly
            experiments/  the repair harness and its preflight checks
            analysis/     the scripts that produce every figure in the report
scripts/    the C# experiment chains (.bat) and the overnight runners (.sh, .ps1)

data/       candidates/   output of mining
            validation/   output of the oracle: what passed, and why each rejection failed
            screening/    manual verdicts and the three benchmark files
            results/      one CSV per experiment
            patches/      all 1,936 saved model replies
            devfix/       the developer's own fix per verified instance
            analysis/     derived results: the passing-patch set, the
                          correctness verdicts, the failure taxonomy

docs/       the report's companion write-ups, the slides, and generated analyses
report/     the LaTeX source, the built PDF, and the Makefile that builds it
logs/       raw run logs from mining, validation and the experiments
```

### Pipeline

| stage | script | output |
|---|---|---|
| Mining | `src/mining/mine_prs_python.py`, `src/mining/mine_prs_csharp.py` | `data/candidates/candidates_*.csv` |
| Validation | `src/validation/validate_candidates_python.py`, `src/validation/validate_candidates_csharp.py` | `data/validation/validated_*.csv`, `data/validation/drops_*.csv` |
| Screening worksheet | `src/screening/build_screening_worksheet.py` | `data/screening/screening_verdicts_frozen.csv` (two blank columns to fill in by hand) |
| Screening evidence | `src/screening/gather_screening_evidence.py --out …` | `data/screening/screening_evidence_expansion.md` |
| Screening application | `src/screening/apply_screening.py`, `src/screening/apply_screening_expansion.py` | `data/screening/benchmark_frozen.csv`, `data/screening/benchmark_full.csv`, `data/screening/screening_drops.csv`, `docs/screening_report.md` |
| Expansion assembly | `src/screening/build_expansion_benchmark.py` | `data/screening/benchmark_expansion_draft.csv`; the same rules select the 21 rows recorded in `data/screening/screening_queue.csv` |
| Preflight | `src/experiments/check_setup.py`, `src/experiments/check_expansion_setup.py` | nothing; they only report whether the machine is ready |
| Experiments | `src/experiments/run_experiments.py` | `data/results/results_*.csv`, `data/patches/`, `logs/experiments.log` |
| Analysis — outcome tiers | `src/analysis/analyze_results.py` | printed; with `--md`, `docs/analysis_outcomes_<arm>.md` |
| Analysis — marker robustness | `src/analysis/analyze_markers.py` | printed (Section 4.4) |
| Analysis — patch correctness | `src/analysis/verify_passing_patches.py` | `docs/review_passing_patches.md`, `data/analysis/passing_patches.json`, `data/devfix/*.diff` |
| Analysis — construction asymmetry | `src/analysis/verify_construction_asymmetry.py` | `docs/evidence_construction_asymmetry.md` |
| Analysis — every reported figure | `src/analysis/report_numbers.py` | printed; with `--json`, machine-readable |
| Analysis — audit of the prose | `src/analysis/audit_report_claims.py` | 294 assertions. Every table cell and in-text figure is parsed out of `report/report.tex` and out of this README, then recomputed from the CSVs, the harness source and the developer diffs — so a typo in the audit cannot pass while a document says something else. Exits non-zero on a mismatch |

`src/experiments/run_experiments.py` derives its default output file from `--lang`
(`data/results/results_python.csv`, `data/results/results_csharp.csv`), so the two arms cannot write to a
common file; `--results` overrides this.

### Benchmark data

| file | rows | contents |
|---|---|---|
| `data/candidates/candidates_python.csv` | 72 | mined Python pull requests |
| `data/candidates/candidates_csharp_pass1.csv` | 30 | mined C#, first pass |
| `data/candidates/candidates_csharp_pass2_raw.csv` | 201 | mined C#, expansion, before repository exclusion |
| `data/candidates/candidates_csharp_pass2.csv` | 138 | mined C#, expansion, after excluding Humanizer |
| `data/validation/validated_python.csv` | 52 | satisfied the oracle |
| `data/validation/validated_csharp_pass1.csv` | 10 | satisfied the oracle |
| `data/validation/validated_csharp_pass2.csv` | 47 | satisfied the oracle |
| `data/validation/drops_python.csv` | 20 | rejected at validation, with reason |
| `data/validation/drops_csharp_pass1.csv` | 20 | rejected at validation, with reason |
| `data/validation/drops_csharp_pass2.csv` | 93 | rejected at validation, with reason |
| `data/screening/screening_verdicts_frozen.csv` | 62 | manual verdicts, frozen set |
| `data/screening/screening_drops.csv` | — | rejected at screening, with rationale |
| `data/screening/screening_worksheet.numbers` | — | the Apple Numbers worksheet the manual verdicts were recorded in |
| `data/screening/benchmark_frozen.csv` | **53** | **the frozen benchmark** (44 Python, 9 C#) |
| `data/screening/benchmark_expansion_draft.csv` | 74 | intermediate; frozen set plus expansion candidates |
| `data/screening/benchmark_full.csv` | **70** | **the complete benchmark** (44 Python, 26 C#) |

### Experimental results

| file | runs | contents |
|---|---|---|
| `data/results/results_python.csv` | 528 | Python, frozen set: 4 configurations × 3 models × 44 instances |
| `data/results/results_csharp.csv` | 162 | C#, frozen set: 6 configurations × 3 models × 9 instances |
| `data/results/results_csharp_replication.csv` | 216 | The expanded C# arm. The filename says *replication* for historical reasons; it is an extension, since it repeats the 9 frozen instances alongside new ones. 189 runs over 21 instances count in this document (the 9 frozen ones repeated plus 12 added afterwards); 27 runs on 3 instances screening later rejected are excluded |
| `data/results/results_ablation_title_only_python.csv` | 415 | **superseded.** Early runs over 52 instances, made before commit `10f139d` added the linked issue to the prompt; the description was the pull-request title alone. Not an ablation of the final design, and not reported |
| `data/results/results_ablation_title_only_csharp.csv` | 60 | **superseded.** The same early configuration, 10 C# instances |
| `data/results/results_prescreening_superseded.csv` | 168 | **superseded.** Executed before screening finished, so it covers instances later rejected |
| `data/results/results_probe_deepseek.csv` | 5 | a substantially stronger model on five Python instances |
| `data/results/progress_ablation_title_only.json` | — | resume checkpoint written during the title-only ablation |

Three files are marked **superseded**: they were produced by earlier
configurations of the harness and no figure in the report comes from them.
They are kept because the project's own account of its measurement defects
depends on the before-and-after being inspectable.

Columns: `applied`, `compiled` and `passed` record the three outcome tiers;
`format_strict` records marker compliance independently of whether a patch was
recoverable; `match_mode` records which of the four matching tiers applied the
patch; `reason` records the failure cause.

`data/patches/` holds all 1,936 saved model replies, named
`<lang>_<repo>_<pr>_<model>_<configuration>[_a<n>|_s<n>].txt`. `devfix/`
holds the developer fix for each verified instance as a unified diff.

### Documents

| file | contents |
|---|---|
| [`report/report.tex`](report/report.tex), `report/report.pdf` | the final report, IEEE conference format |
| [`docs/slides.pdf`](docs/slides.pdf) | the final presentation, 12 slides, **exactly as delivered on 2 December and deliberately not revised since** |
| `docs/slides-final.pptx` | the same deck as PowerPoint |

The deck describes the 21-instance C# run as a *replication* that the null
result "replicated on". That wording is superseded: the run repeats the nine
frozen instances alongside twelve new ones, so it is an expansion rather than
an independent replication, and the report decomposes it on that basis
(section 4.3). The deck's figures themselves are unchanged and correct. It is
left as presented because it is the record of the presentation, not a second
copy of the report.
| [`docs/verification_passing_patches.md`](docs/verification_passing_patches.md) | per-patch correctness analysis (C5) |
| [`docs/method-qa.md`](docs/method-qa.md) | methodological questions and answers |
| [`docs/screening_notes_expansion.md`](docs/screening_notes_expansion.md) | screening notes for the expansion set |
| `docs/screening_report.md` | generated: the construction funnel |
| `docs/analysis_outcomes_python.md`, `docs/analysis_outcomes_csharp.md`, `docs/analysis_outcomes_csharp_replication.md` | generated: outcome tiers by configuration and model, one file per arm. The third covers the expansion's 189 screened runs, not the 216 in its raw file; regenerate it with the `--screened --benchmark data/screening/benchmark_full.csv` form shown in section 5 |
| `docs/evidence_construction_asymmetry.md` | generated: C2 checked against the data |
| `docs/review_passing_patches.md` | generated: patch and developer-fix pairs |
| `data/analysis/passing_patch_verdicts.csv` | the 34 manual correctness verdicts, one row per passing run |
| `data/analysis/passing_patches.json` | generated: the 23 distinct passing patches, machine-readable |
| `data/analysis/failure_taxonomy_python.json` | classification of Python failure modes |

### Runners and logs

The runners in `scripts/` are convenience wrappers that invoke
`src/experiments/run_experiments.py` for a whole arm. They were used to launch
the overnight batches and record nothing the CSVs do not.

| file | contents |
|---|---|
| `scripts/run_csharp.bat`, `scripts/run_csharp_expanded.bat` | the frozen C# set and the expanded C# arm, as run on Windows |
| `scripts/overnight_pc.ps1`, `scripts/overnight_mac.sh` | overnight batch launchers, with preflight checks |
| `logs/mining_csharp_pass2.log` | raw output of the C# expansion mining |
| `logs/validation_python.log`, `logs/validation_csharp.log` | raw output of the oracle, per candidate |
| `logs/experiments.log`, `logs/experiments_csharp.log` | raw output of the experiment runs, per call |

The logs are retained as provenance: append-only records of what was run and
when. Every figure in the report is computed from the CSVs, not from these.

## 7. Threats to validity

Stated in full in Section VI of the report; summarised here.

**Statistical power.** Nine C# instances across three models places every
main-experiment figure on 27 runs, where a single changed outcome moves a
percentage by 3.7 points. The 21-instance expansion reduces this to 1.6
points. One run was executed per configuration per instance at temperature 0,
so the matrix carries no variance estimate; the one repeat that does exist, the
nine frozen instances re-run in the expansion, moved by up to two runs out
of 27, which is the size of the technique differences themselves.
Technique differences are reported as descriptive and no significance is
claimed.

**Repository confound.** Three Python repositories are compared against eight
C# repositories, selected independently and maintained by different teams
under different testing conventions. The breadth is also narrower than the
benchmark's 11 repositories suggest: the Python arm's 44 instances come from 3
repositories and the main C# arm's 9 from 4, so every headline C# figure rests
on four projects. The expansion reaches 8 repositories but contains
those same nine instances, and the 12 outside them return almost no passes, so
breadth and difficulty move together and cannot be separated here. No finding
here can be attributed to the language in isolation. Matched repository pairs across languages constitute
the design required to support such a claim and are proposed as future work.

**Dependencies moved under the benchmark.** Six of the 30 instances in the
expanded C# arm could not be run at all: a pre-fix build that had succeeded at
validation failed at experiment time, because a transitive `xunit` change
removed `Xunit.Abstractions` on four `MediatR` instances, a `net6.0` build no
longer resolved `ConfigurationManager`, and an analyzer rule (`MA0183`) had
been promoted to an error. Nothing in those repositories changed; the package
graph above them did. A repository-derived C# benchmark therefore decays unless
its restores are pinned, which this harness does not do beyond selecting a
target framework. The skips are in `logs/experiments_csharp.log`.

**Floor effect.** The Python arm returns zero uniformly and therefore
contributes nothing to the technique comparison.

**Sampling bias.** Source changes were capped at 50 lines and only pull
requests introducing a test are eligible, so large fixes and untested fixes
are excluded by construction. All eleven repositories are widely used,
well-tested libraries.

**Disclosed assumptions.** Perfect fault localisation, tolerant patch
matching, lenient marker parsing and disabled NuGet auditing each render the
task easier or the results more reproducible than a strict formulation would
permit. Each is recorded as a column in the results so that its effect can be
isolated.

**Oracle reliability.** One suite is not deterministic. Three Polly cells —
the same instance, model and configuration each time — returned
`regression_in_suite` in one batch and a pass in another (`#2827` under the
no-test-output ablation, `#2953` and `#3220` between the frozen run and an
earlier one). Test flakiness is a recognised hazard of repository-derived
benchmarks and was not systematically quantified.

**Unmatched temperature.** The sampling configuration runs at temperature 0.8
while all others run at 0, which is necessary for distinct draws but means
that row is not budget-matched in every respect.

**Partial verification.** Patch correctness was assessed for single-call
configurations only; overfitting rates under retry and sampling are unknown.

**The provider behind each model was not fixed.** OpenRouter does not host
the models; it forwards each request to one of several companies that do,
chosen by availability. Those companies run the weights at different
quantisations and may serve different revisions, so asking for
`microsoft/phi-4` twice can mean two slightly different copies. No provider
was specified, so a run repeated later is not guaranteed the same one.

**Responses are cached**, keyed on model, messages, attempt index and
temperature. The study is internally reproducible from its cache, which is not
committed. A clean checkout re-queries: the sampling configuration runs at
temperature 0.8 so its draws will differ, and even the temperature-0
configurations are only approximately reproducible, since commercial inference
is not bit-deterministic at zero.

**Defects in the measurement itself.** Six harness defects were found during
the study, all of them silent: whole files sent instead of the localised
region; strict edit-block parsing that ranked the largest model last on C#,
where half its replies are malformed; PR descriptions used as issue text,
enough of which named the developer's fix to leak it on roughly a quarter of
the frozen set; a NuGet restore cached per repository rather than per
framework, which silently skipped nine cells across three of the nine C#
instances; validity recorded from the last attempt rather than any attempt;
and a miner with no request timeout.
Three of the six changed reported numbers. Section VI-A of the report gives
each one and what it would otherwise have been written up as.

## 8. References

1. R. Just, D. Jalali and M. D. Ernst. Defects4J: A database of existing
   faults to enable controlled testing studies for Java programs. *ISSTA*,
   2014.
2. R. Widyasari et al. BugsInPy: A database of existing bugs in Python
   programs to enable controlled testing and debugging studies. *ESEC/FSE*,
   2020.
3. A. Silva, N. Saavedra and M. Monperrus. GitBug-Java: A reproducible
   benchmark of recent Java bugs. *MSR*, 2024.
4. C. E. Jimenez et al. SWE-bench: Can language models resolve real-world
   GitHub issues? *ICLR*, 2024.
5. I. Bouzenia, P. Devanbu and M. Pradel. RepairAgent: An autonomous,
   LLM-based agent for program repair. *ICSE*, 2025.
6. Z. Qi, F. Long, S. Achour and M. Rinard. An analysis of patch plausibility
   and correctness for generate-and-validate patch generation systems.
   *ISSTA*, 2015.
7. E. K. Smith, E. T. Barr, C. Le Goues and Y. Brun. Is the cure worse than
   the disease? Overfitting in automated program repair. *ESEC/FSE*, 2015.

The complete bibliography appears in the report.

## 9. Disclosure of AI assistance

In accordance with the course policy, the use of generative AI is disclosed in
full at the end of the report. In summary:

**The project is the author's.** The research question — that one construction
and evaluation pipeline run over two languages would show where the language
asserts itself — is the author's, as was the decision to abandon an earlier
topic partway through the semester and pursue this one.

**The working pattern was iterative.** Claude (Anthropic) was used as a
programming and writing assistant throughout. The author set the direction and
the constraints; Claude proposed designs and implementations; the author
evaluated, challenged and frequently redirected or rejected them. Some
conclusions came out of that argument rather than from either side alone —
Result 1 began as the author's objection that dropping a pull request because
a feature's test fails against pre-fix code seemed arbitrary.

**The design was refined, not fixed at the outset.** It began as a
single-language baseline and became a two-language comparison once the
construction asymmetry appeared. The benchmark was frozen at 53 before any
model ran, and the instances added later are reported separately rather than
pooled, as an expansion of the C# arm. Tolerant matching replaced strict parsing after strict
scoring was found to misrank the models. The manual patch verification was
added after the pass rates were in hand, and section 4.4 was extended in
response to a question raised at the final presentation.

**Done without model assistance:** the choice of research question and
experimental design; the manual screening of all 83 queued candidates with
every verdict and its written justification; the correctness judgements in
4.5; and running the C# arm, which was executed on separate hardware.

**The three evaluated models** are the subjects of the experiment and had no
part in producing the analysis.

## 10. License

The code, documentation and generated analysis in this repository are released
under the MIT License; see `LICENSE`.

Two kinds of content in `data/` are not the author's own and are included for
reproducibility rather than redistribution:

- `data/devfix/*.diff` holds the developers' own fixes, extracted from the
  upstream repositories named in each filename. Each remains under the licence
  of the project it came from, and each is identified in
  `data/screening/benchmark_full.csv` by repository, pull request number and
  merge commit so it can be fetched from the source rather than taken from
  here.
- `data/patches/` and `data/results/` hold the output of the three evaluated
  models, recorded as experimental measurements.

The CSVs under `data/` also carry pull request titles and issue titles
retrieved from the GitHub API, quoted as evidence for the screening verdicts.
