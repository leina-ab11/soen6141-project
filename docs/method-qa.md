# Method Q&A — the four questions you will be asked

Every number below was read out of the pipeline code or the result CSVs on
2026-12-01, not from memory. Where a figure comes from a file, the file is
named so you can open it live if challenged.

---

## 1. "How did you validate the instances?"

**The one-sentence answer.** Every instance had to fail the PR's tests against
the pre-fix code and pass them against the fixed code, with both runs executed
on a local clone — not inferred from the diff.

This is the fail-to-pass criterion from BugsInPy and Defects4J. A bug nobody
can demonstrate is not a benchmark instance.

### What actually ran, C# (`src/validation/validate_candidates_csharp.py`, `validate()`)

Six steps per candidate, all against a real clone:

1. `git checkout <merge>~1` — the source as it was **before** the fix
2. `git checkout <merge> -- <test files>` — bring in **only** the PR's tests,
   so the new tests sit on top of the old code
3. Locate the test `.csproj`, pick a target framework actually installed on
   the machine, parse the `[Fact]` / `[Theory]` method names out of the test
   files, and build a `--filter FullyQualifiedName~A|FullyQualifiedName~B…`
   expression. **`dotnet test` filters by test name, not file path**, which is
   why the names have to be parsed.
4. `dotnet restore` + `dotnet build` → must succeed. If not: dropped as
   `build_failed_prefix`.
5. `dotnet test --filter <expr>` → **must FAIL.** If the tests pass here the
   candidate is dropped as `tests_pass_before_fix` — it means the tests do not
   actually exercise the bug.
6. `git checkout <merge>` (the fixed source), rebuild, run the same filter →
   **must PASS.** Only then is it recorded `validated / fail_to_pass`.

**If asked "did you actually run the C# tests, or just compile them?" — both.**
The build is step 4; the tests are executed in steps 5 and 6. The verdict
`tests_pass_before_fix` could not exist if the tests weren't run.

### What actually ran, Python (`src/validation/validate_candidates_python.py`)

Same shape, with pytest: a per-repo venv, the package installed editable so a
`git checkout` makes the new code live, then `pytest -x -q <the PR's test
files>` before the fix (must fail) and after (must pass).

One Python-specific wrinkle worth owning: some instances are recorded as
`fail_to_pass_via_collection_error` — the pre-fix failure was an import or
collection error rather than an assertion failure. That still satisfies
fail-to-pass, but it is a weaker demonstration and it is recorded separately
rather than hidden.

### The independent check

I reproduced one instance end to end by hand — `pallets/click#3860`. The
pre-fix test fails, the developer's fix makes it pass (116 passed), and the
full suite stays green (2,099 passed). That confirms the harness agrees with
a manual run.

---

## 2. "On what basis were the instances picked?"

**The one-sentence answer.** A fixed repository list, merged PRs only, each
touching both a test file and a source file, with a fix of 50 source lines or
fewer — and every subsequent filter is mechanical and written down.

### The mining filters (`mine_prs_csharp.py`)

- **A fixed repo list, chosen before mining**, all xUnit: FluentValidation,
  Polly, serilog, AutoMapper. Chosen for being real, actively maintained
  libraries with runnable suites — not sampled from GitHub at large, which
  would have made the clone-and-build cost unmanageable.
- **Merged PRs only** (`merged_at` non-null), newer than a cutoff date.
  Closed-unmerged PRs are not fixes.
- **Must touch at least one test file and at least one source file.** A PR with
  no test cannot give a fail-to-pass oracle; a test-only PR has nothing to repair.
- **`MAX_SOURCE_LINES = 50`.** Larger fixes are architectural changes, not
  single defects.
- **Test files identified by .NET path convention** — `tests/`, `Foo.Tests/`,
  `FooTests.cs`, `*.Spec.cs`.
- **Generated files excluded from "source"** — `obj/`, `bin/`,
  `*.designer.cs`, `AssemblyInfo.cs`, `GlobalUsings.cs`.

### For the expanded arm, two more rules — both fixed before any model ran

- **Mechanical exclusions:** release PRs (a version-numbered title bundles many
  changes), reverts (the defect is the previous PR, not released code), and
  signature-duplicates — same test files, same source files, same changed-line
  count, which catches a PR and its backport.
- **A 6-per-project cap**, most recently merged first, so no single project
  dominates. NLog alone supplied 32 of 47 validated candidates; without the cap
  the arm would have measured NLog.

**The property that matters, and say it out loud:** no filter at any stage looks
at a result. A benchmark whose membership was decided after seeing which
instances passed is not a benchmark.

---

## 3. "How did the screening process work?"

**The one-sentence answer.** Validation proves a bug is *demonstrable*; it
cannot prove it is a *bug*. A feature with a new test also fails before and
passes after. So every validated instance was read by hand against one question.

### The question

> **Was the old behaviour wrong, or merely absent?**

Wrong → a defect, belongs in a repair benchmark. Absent → a feature request,
does not. Every verdict in `data/screening/screening_verdicts_frozen.csv` and `data/screening/screening_evidence_expansion.md` carries a
written reason answering that question.

### How the evidence was gathered (`src/screening/gather_screening_evidence.py`)

Per candidate, from the GitHub API: the changelog entry the PR added and how it
is **worded** (projects classify their own changes), whether docs were touched,
the linked issue's title **and body**, the public members added, the names of
the tests added, and the source diff. The tool prints a *suggestion*; a human
reads the evidence and decides.

### Two things to volunteer before you are asked

**The screening tool did not transfer between ecosystems.** It was calibrated on
click, rich and requests, which keep `CHANGES.rst`. None of NLog,
FluentAssertions, MediatR or Dapper keeps an in-repo changelog — they use GitHub
Releases. The tool's heaviest signal was absent for all 47 expansion
candidates, and every one came back UNDECIDED. It was recalibrated: the
documentation signal became neutral (in .NET the docs cover configuration, so a
doc change accompanies a fix as readily as a feature) and the linked issue was
weighted up (it is the only pre-fix evidence that exists).

**The recalibration then produced a false positive, and it was caught by
reading.** NLog#6348 was suggested "keep (clear)" because the reporter wrote
*"Instead of having to do this…"* and the pattern matched `instead of`. The
issue is a feature request — *"it could be nice one could also do this"*, with a
working work-around. It was dropped. The remaining suggestions were then
re-audited; only that one rested on the false trigger.

### The drops, and why each went

| arm | dropped | ground |
|---|---|---|
| NLog#6348 | feature request | *"it could be nice one could also do this"*, existing work-around |
| NLog#6378 | duplicate root cause | author's own follow-up sweep of #6377; same one-token `StringComparison` fix |
| FA#3198 | message verbosity | the assertion's verdict was always correct; 1 item → an arbitrary 10, and the oracle asserts that constant |
| MediatR#1163 | added diagnostic | adds a `LogWarning` where none existed; the expiration error it fell through to was correct |

Screening was committed to git **before** any expansion result was inspected
(`1333ea4`, 2026-12-01 15:25). That timestamp is the evidence for the ordering.

---

## 4. "What are the percentages, and where do the numbers come from?"

**The one-sentence answer.** Every percentage is computed by `src/analysis/analyze_results.py` from
`data/results/results_python.csv`, which holds one row per (instance, model, technique) with the
three outcome tiers recorded per row. Nothing is calculated by hand.

### The funnel — every number here is a `wc -l` on a file in the repo

| stage | Python | C# (original) | C# (expansion) |
|---|---|---|---|
| mined candidates | 72 | 30 | 201 |
| after removing a project that would not build | — | — | 140 |
| passed the fail-to-pass oracle | 52 | 10 | 47 |
| after mechanical rules + 6-per-project cap | — | — | 21 |
| survived manual screening | **44** | **9** | **17** |

Two of Humanizer's candidates had already gone through the oracle before the
project was removed, which is why the expansion column reads 140 and the
candidate file holds 138.

Frozen benchmark: **53 instances** (44 + 9) — every result in the deck.
C# arm after the expansion: **26 instances** across 8 projects.

### The expansion, per repository (`data/candidates/candidates_csharp_pass2.csv` vs `data/validation/validated_csharp_pass2.csv`)

| repository | mined | validated | rate |
|---|---|---|---|
| NLog | 76 | 32 | 42% |
| FluentAssertions | 19 | 6 | 32% |
| MediatR | 13 | 6 | 46% |
| Dapper | 15 | 3 | 20% |
| RestSharp | 15 | **0** | 0% |
| **total** | **138** | **47** | **34%** |

Two things to have ready.

**Two of the six new projects contributed nothing.** One was removed before
validation because it would not build at all; RestSharp produced 15 candidates
and not one survived the oracle. The expanded arm therefore draws on four new
repositories, not six — which is why the C# arm spans 8 projects, not 10.

**NLog supplied 76 of 138 candidates and 32 of 47 validated.** That is the
entire justification for the 6-per-project cap: without it the expanded arm
would have been 68% NLog, measuring one project's defects rather than C#'s.

### Why candidates were dropped at validation — ask for this and you can answer it

**Python, 20 dropped of 72** (`data/validation/drops_python.csv`): 7 `tests_pass_before_fix`,
7 `tests_not_passing_after_fix(fail)`, 4 `tests_not_passing_after_fix(collect)`,
1 `no_tests_collected`, 1 `error_running_tests_prefix`.

**C#, 20 dropped of 30** (`data/validation/drops_csharp_pass1.csv`): 11 `tests_pass_before_fix`,
7 `build_failed_prefix`, 2 `no_test_methods_parsed`.

**Combined, 40 dropped of 102** — evenly split, 20 per arm. The commonest
reason across both is `tests_pass_before_fix`, **18 times**: the test passed
even against the old code, so it never exercised the bug.

Those **7 `build_failed_prefix`** are Finding 1: the C# compiler rejected seven
candidates with no human effort. The Python pipeline removed **0 of 9**
equivalents automatically — they had to be caught by reading.

### The sample sizes behind each percentage

The frozen C# arm is **9 instances × 3 models = 27 runs per configuration**,
six configurations, **162 runs total**. So:

- one (instance, model) cell = **3.7 percentage points**
- one instance across all three models = **11.1 percentage points**

| configuration | passed | of 27 |
|---|---|---|
| baseline | 41% | 11 |
| context | 48% | 13 |
| sample | 52% | 14 |
| feedback | 56% | 15 |
| blind-retry ablation | 56% | 15 |
| no-test-output ablation | 37% | 10 |

**Say the denominators.** "56% versus 56%" is fifteen runs versus fifteen runs.
That is why the claim defended is the *equality*, not the exact percentages,
and why the arm was extended (section 5).

Python: **44 instances × 3 models × 4 techniques = 528 runs**, $1.07, and
**0 passed** under every condition. The applied rates by technique are 77%
baseline, 74% context, 84% feedback and 94% sample, from the `applied` column
of the same file.

### Numbers that are not percentages of runs

- **13% compile-tier deaths** — 20 of 152 *applied* C# patches failed to
  compile. Denominator is applied patches, not runs.
- **45% wrong-lines** — of 132 Python baseline runs, the share that applied
  cleanly but edited lines the developer never touched, despite perfect fault
  localisation. From the failure taxonomy over the saved patches in `data/patches/`.
- **Median fix size** — Python 14.5 lines against C# 3 over the nine
  main-experiment instances (8.5 across all 26 C# instances), from
  `source_lines_changed`. This is why the analysis carries
  a size-matched cut: Python is still 0 restricted to fixes of ≤5 lines.

---

## The three answers to have ready for the hardest follow-ups

**"Isn't n=9 too small?"** Yes, and that is why the headline is a null result
about an equality rather than a claim about a magnitude, why `limits` states
that one instance moves a figure 11 points, and why the arm was extended to 21
instances across 8 projects.

**"How do you know the models actually fixed the bugs?"** The oracle says the
tests pass; it cannot say the patch is right, so I read them. The 78 passing
runs reduce to the 34 from single-call configurations, where the saved file is
unambiguously the patch that passed, and to 23 distinct patches across 8
instances. Against the developer's own fix: **15 correct, 4 overfitted, 4
divergent** (`docs/verification_passing_patches.md`). AutoMapper#4645 passes
but puts licence validation back on the thread pool, the exact dependency the
developer's fix was written to avoid; Polly#2638's passing patches
special-case `int.MaxValue` and still overflow for any other pair. Weighted by
run, 24% of passing runs carried an overfitted patch.

**"Could your own harness be wrong?"** It was, six times, and each one changed a
result. Whole files in prompts instead of localised windows; strict edit-block
parsing, which on the committed C# runs costs llama 28 points (56% to 28%) and
the other two models nothing; PR bodies naming the developer's fix on enough
instances to leak it on roughly a quarter of the frozen set; a restore cache
keyed on the repo but not the framework, which silently skipped nine cells
across three of the nine C# instances; validity recorded from the last attempt
instead of any attempt; and a miner with no request timeout. All six were found because a number looked
implausible — none of them crashed.

---

## 5. The expansion — 21 screened C# instances, 189 runs (2026-12-01)

### Read this first: the batch ran against the pre-screening benchmark

The batch was launched around noon; screening was not committed until 15:25
(`1333ea4`). It therefore ran `data/screening/benchmark_expansion_draft.csv`, not `data/screening/benchmark_full.csv`,
and covered **24 instances**: 21 of the 26 screened keepers, plus **3 PRs that
screening later removed** (NLog#6348, NLog#6378, FluentAssertions#3198).
Five keepers were never run (FA#3150, FA#3151, MediatR#1156, #1171, #1174).

**Every figure below is computed over the 21 keepers only — 189 runs.** The
three non-bugs are excluded. As it happens they contributed **zero** passes, so
the pass counts are identical either way; only the denominators change.

**Say this before anyone asks: the 21 are not an independent set.** Nine of
them are the frozen instances re-run, and only 12 are new. The batch was
designed that way, to check the single-call rate at larger *n* — the runner's
own header says `does the single-shot rate hold at n=30?`. See the
decomposition below.

Two things this ordering gets you, and say them in this order:

1. **The screening could not have been influenced by the results**, because it
   was committed before any of them were looked at. That is the property that
   matters, and the git timestamp proves it.
2. **The reported figures are over the screened benchmark**, because the
   non-bugs were filtered out afterwards by instance id — a mechanical filter,
   not a judgement made with the results in view.

If asked why five keepers are missing: they were in the batch and the harness
skipped them. `logs/experiments_csharp.log` records
`SKIP: setup failed - pre-fix build failed` for all five, plus NLog#1163, 54
cells in total. A transitive `xunit` change had removed `Xunit.Abstractions`
on the four MediatR instances, a net6.0 build no longer resolved
`ConfigurationManager`, and the Meziantou analyzer rule `MA0183` had been
promoted to an error. Nothing in those repositories changed; the package graph
above them did. Re-running them needs the restores pinned first.

### What held

| configuration | passed | of 63 | the frozen nine (of 27) |
|---|---|---|---|
| baseline — 1 try | 13 | **21%** | 11 — 41% |
| feedback — 3 tries, told why | 15 | **24%** | 15 — 56% |
| blind-retry — 3 tries, not told why | 15 | **24%** | 15 — 56% |

**The equality held again.** Feedback and blind-retry are not merely the same
percentage — they are the same **15 passes**, as they were the same 15 of 27
on the frozen set. But decompose it before anyone else does: on the nine
repeated instances this run gave 13/27, 14/27 and 14/27 against the frozen run's
11/27, 15/27 and 15/27, the same instances and models at temperature 0 moving
by up to two runs. On the 12 instances that were new, every configuration sat
at the floor: 0/36, 1/36 and 1/36. The equality is real at both sizes; the 12
new ones tie because nothing passes, which is not the same evidence.

**The magnitudes did not transfer.** Baseline fell 41% → 21%. Say it before
anyone finds it: nine instances from four mature libraries were easier than
twenty-one across eight. This is exactly why the deck defends the *ordering*
and not the spacing.

### The three tiers, 21 keepers

| configuration | applied | compiled | passed |
|---|---|---|---|
| baseline | 81% | 56% | 21% |
| feedback | 92% | 60% | 24% |
| blind-retry | 92% | 65% | 24% |

Of **167 applied** patches, **53 would not compile — 32%**, against 13% on the
frozen set. Python's equivalent is zero because the tier does not exist there.
Quote both: the structural claim is the tier's existence, not its size.

### Per model, 63 runs each

| model | strict format | applied |
|---|---|---|
| llama-70b | **43%** | **90%** |
| phi-4 | 100% | 81% |
| qwen-coder-32b | 95% | 94% |

Llama obeys the format on under half its replies and still produces the most
usable patches — the same inversion as Python, now in the other language.

### Pass rate by fix size (the 21 keepers, same scope as every other figure here)

| fix size | runs | applied | passed |
|---|---|---|---|
| 1–5 lines | 90 | 89% | **33%** |
| 6–15 lines | 63 | 87% | 11% |
| 16+ lines | 36 | 89% | 17% |

Small fixes pass three times as often — which supports the size-matched cut:
Python stays at 0 even restricted to ≤5-line fixes, where C# is at its best.

### Reproducing these numbers

```
python -c "
import csv
B=lambda v:str(v).strip().lower() in ('true','1','yes')
res=list(csv.DictReader(open('data/results/results_csharp_replication.csv')))
keep={(s['repo'],str(int(s['pr_number']))) for s in csv.DictReader(open('data/screening/benchmark_full.csv')) if s['lang']=='csharp'}
K=[r for r in res if (r['repo'],str(int(r['pr_number']))) in keep]
for t in ['baseline','feedback','feedback+blind-retry']:
    rows=[r for r in K if r['technique']==t]
    print(t, sum(B(r['passed']) for r in rows), 'of', len(rows))"
```
