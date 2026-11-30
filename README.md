# One Pipeline, Two Languages: A Program Repair Benchmark in Python and C#

SOEN 6141 — AI-Driven Software Improvement and Repair
Leina Abdelwahab, Concordia University, Fall 2026

A benchmark of recent, real bug fixes for evaluating LLM-based automated
program repair, built twice — once in Python and once in C# — using the
same mining pipeline and the same executable oracle.

> **Note on the title.** `SOEN 6141 - Project Proposal.pdf` was submitted
> under the earlier title *"Can LLMs Fix Bugs They Haven't Seen?"*, which
> framed the project around data contamination. It is kept unchanged as a
> record of what was proposed. The project was retitled after the
> cross-language comparison turned out to be the stronger contribution
> (see **Findings**).

---

## What this is

Reported repair rates for LLMs mostly come from Defects4J (2014),
BugsInPy (2020) and SWE-bench (2023). All three are public on GitHub with
the developer's fix in the commit history, and the models were trained on
public code — so a high score may reflect recall rather than repair.

This benchmark mines bug fixes merged **after** the evaluated models'
published training cutoffs, and decides correctness by running the
developer's own test rather than by inspection.

The same pipeline is applied to two languages. That turns out to matter:
the oracle does not catch the same things in both.

---

## Current status

| | Python | C# |
|---|---|---|
| Repositories | 3 | 4 |
| Merge window | 2026-01-22 → 2026-09-21 | 2025-06-10 → 2026-09-27 |
| Candidates mined | 72 | 30 |
| **Passed the oracle** | **52** | **10** |
| Dropped | 20 | 20 |

**Candidates per repository**

| Python | | C# | |
|---|---|---|---|
| pallets/click | 48 | App-vNext/Polly | 15 |
| Textualize/rich | 14 | FluentValidation | 6 |
| psf/requests | 10 | serilog | 5 |
| | | AutoMapper | 4 |

**Validated per repository**

| Python | | C# | |
|---|---|---|---|
| pallets/click | 37 | App-vNext/Polly | 4 |
| Textualize/rich | 11 | FluentValidation | 3 |
| psf/requests | 4 | serilog | 2 |
| | | AutoMapper | 1 |

**Drop reasons**

| Python | n | C# | n |
|---|---|---|---|
| tests_pass_before_fix | 7 | tests_pass_before_fix | 11 |
| tests_not_passing_after_fix (fail) | 7 | build_failed_prefix | 7 |
| tests_not_passing_after_fix (collect) | 4 | no_test_methods_parsed | 2 |
| error_running_tests_prefix | 1 | | |
| no_tests_collected | 1 | | |

### Not done yet

- **Manual screening for bug-fix intent.** Neither pool has been screened.
  This is the next step and the headline finding is the argument for it.
- Per-repository and per-language caps to balance the two strata.
- Baseline and technique runs.

---

## The oracle

An instance is valid only if, using the pull request's own tests:

1. at the commit **before** the fix, the test **fails**, and
2. at the merge commit, the test **passes** and the existing suite stays green.

The same two checks later judge a model-generated patch instead of the
developer's. Environments are pinned; every dropped candidate is recorded
with a reason, and the drop taxonomy separates *unusable instance* from
*harness failure*.

Follows the reproducibility criterion of BugsInPy (Widyasari et al.,
ESEC/FSE 2020).

---

## Findings so far

### 1. The higher yield is the worse benchmark

Seven C# candidates were dropped at `build_failed_prefix`. Every one was a
feature PR: the new test calls an API that does not exist at the pre-fix
commit, so the project will not compile and the instance is rejected
before any test runs.

Python has no compile step. The module imports, the test collects, it
raises `AttributeError`, fails — then passes after the fix. That is
indistinguishable from a genuine bug at every stage of the oracle.

Among the 52 validated Python instances, at least seven are not bug fixes,
identifiable from the title alone:

| PR | Title | What it is |
|---|---|---|
| click #3479 | Merge stable into main | a merge commit |
| click #3508 | Backport #3504 from `main` to `stable` | a backport |
| click #3405 | `click.get_pager_file`: add tests | test-only |
| click #3470 | Skip flaky pager test on macOS | a test skip |
| click #3821 | Add `Option.get_help_spec` | feature |
| click #3534 | Support incremental output in the pager | feature |
| click #3473 | Add help parameter to arguments | feature |

A merge commit passed a bug-fix oracle. **Manual screening is
load-bearing in Python in a way it is not in C#.**

### 2. A benchmark is only as reproducible as the services it depends on

All five Serilog candidates initially failed at restore with `NU1903` — a
NuGet security advisory promoted to an error. The audit queries a **live**
database, so the same commit restored cleanly when merged and failed
months later with no change to the code.

Resolved by forcing `-p:NuGetAudit=false`. This is a deliberate
methodological decision, recorded here and in threats to validity: a check
whose result varies with wall-clock time was disabled.

### 3. Early yield measures your harness, not your data

On the first C# run, 8 of 19 drops were the harness failing rather than
the data being unusable. Two one-line MSBuild properties took that
category to zero. Serilog and Polly between them produced 6 of the 10 C#
instances, and both looked worthless after the first run.

---

## Reproducing

### Prerequisites

- Python 3.10+
- .NET SDK 10.0.4xx or later (Polly pins `10.0.402` via `global.json`)
- git

```bash
python3 -m pip install requests python-dotenv
```

### Credentials

Create a `.env` in the repository root (it is gitignored):

```
GITHUB_TOKEN=ghp_...            # classic PAT, no scopes needed
OPENROUTER_API_KEY=sk-or-v1-... # only needed for the model runs
```

### Pipeline

```bash
# 1. Mine candidates
python3 script.py                                  # Python  -> candidates.csv
python3 mine_prs_cssharp.py --since 2025-06-01     # C#      -> candidates_csharp.csv

# 2. Validate against the oracle (start small)
python3 validate_candidates.py --limit 2
python3 validate_candidates.py                     # -> validated.csv, drops.csv

python3 validate_candidates_csharp.py --limit 2
python3 validate_candidates_csharp.py              # -> validated_csharp.csv, drops_csharp.csv
```

Both validators are resumable: results are written after every candidate
and already-recorded candidates are skipped on a rerun. To retry drops
caused by a fixed environment problem, delete the relevant drops file
first.

Clones and virtual environments are created under `work/` and
`work_csharp/`, both gitignored. Expect the first run of each to be slow.

---

## Repository layout

```
script.py                      Python candidate miner (GitHub API)
mine_prs_cssharp.py            C# candidate miner
validate_candidates.py         Python fail-to-pass oracle (pytest)
validate_candidates_csharp.py  C# fail-to-pass oracle (dotnet test)

candidates.csv                 mined Python candidates
candidates_csharp.csv          mined C# candidates
validated.csv                  Python instances that passed the oracle
validated_csharp.csv           C# instances that passed the oracle
drops.csv                      rejected Python candidates, with reasons
drops_csharp.csv               rejected C# candidates, with reasons
validation.log                 full Python validation output
validation_csharp.log          full C# validation output

SOEN 6141 - Project Proposal.pdf   as submitted, under the earlier title
```

### C#-specific harness notes

- **Framework pinning.** Test projects multi-target
  (`net8.0;net9.0;net10.0`). The harness reads `<TargetFrameworks>`,
  intersects with installed runtimes, picks the highest, and pins build
  and test to it — so the oracle runs on one configuration. The chosen
  framework is recorded per instance.
- **Test selection.** `dotnet test` filters by test *name*, not file path,
  so the harness parses `[Fact]` / `[Theory]` / `[Test]` / `[TestMethod]`
  attributes out of the PR's test files and builds a `--filter`
  expression. A parsing miss is recorded as `no_test_methods_parsed`, kept
  separate from genuine attrition.
- **Forced MSBuild properties.** `-p:NuGetAudit=false` (see Finding 2) and
  `-p:CollectCoverage=false` (coverlet 6.0.4 crashes under .NET 10 and is
  irrelevant to whether a patch works).

---

## Models

Three open-weight models, three families, all accessed through OpenRouter.
All training cutoffs predate the earliest instance in either window.

| Model | Family | Size | Cutoff | $/1M in · out |
|---|---|---|---|---|
| `qwen/qwen-2.5-coder-32b-instruct` | Alibaba | 32B | Jun 2024 | 0.66 · 1.00 |
| `meta-llama/llama-3.3-70b-instruct` | Meta | 70B | Dec 2023 | 0.10 · 0.32 |
| `microsoft/phi-4` | Microsoft | 14B | Jun 2024 | 0.07 · 0.14 |

One code-specialised model against two general-purpose ones, so
specialisation and scale can be separated. Context is capped at 16K across
all three, the minimum any of them supports.

---

## Known limitations

- **Neither pool is screened yet.** The Python set is known to contain
  non-bug instances (Finding 1).
- **click is ~70% of the Python side.** Without a per-repository cap, a
  "cross-language comparison" is largely a click-versus-C# comparison.
- **The compile tier may over-reject.** It would also reject a legitimate
  bug fix whose test uses a helper added in the same PR. Not yet measured,
  and it bounds how strongly Finding 1 can be stated.
- **PR-level granularity.** Instances compare `merge_commit~1` against
  `merge_commit`, treating a pull request as one atomic change. For
  repositories that rebase-merge multi-commit PRs, `~1` may be an
  intermediate commit of the same PR rather than the pre-PR state. Not yet
  verified across the instance set.
- **Post-cutoff dates reduce the likelihood of memorisation; they do not
  prove reasoning.** Pattern generalisation from training is neither
  excluded nor should it be — only instance-level recall is.
- **Small benchmark.** At the intended size, a two-instance difference
  between techniques is within noise.
