# Manual verification of passing C# patches

A patch that makes the failing test pass is not necessarily a correct fix. This
is the *patch overfitting* problem: the oracle is a test, and a test is a
sample of the intended behaviour, not a specification of it. Every pass rate in
this project is therefore an **upper bound** on the repair rate until the
patches behind it have been read.

This file records that reading.

## Method

**Unit of analysis.** The 162-run C# main experiment (`data/results/results_csharp.csv`)
contains 78 passing runs, but they are not 78 patches: models converge, and the
same edit is produced under several configurations. The unit here is the
**distinct patch**, not the run.

**Scope.** Only the single-call techniques — `baseline`, `context` and
`baseline+no-test-output` — are verified. For those the saved file in
`data/patches/` *is* the patch that passed, with no ambiguity. `feedback` and
`sample` write one file per attempt or draw and the results CSV does not record
which attempt won, so including them would mean guessing which edit was
responsible for the pass. That subset is 34 passing runs, collapsing to
**23 distinct patches across 8 instances**.

**Comparison.** For each instance the developer's own fix was obtained with the
same command the harness uses for localisation,
`git diff <merge_commit>~1 <merge_commit>`, and read against each model patch.
Judgements were made on the source semantics, not on the test outcome, which is
already known to be a pass in every case.

**Categories.**

| verdict | meaning |
|---|---|
| **correct** | semantically equivalent to the developer's fix, or a different expression of the same repair with no behavioural difference |
| **overfitted** | passes the test while leaving the reported defect reachable by inputs the test does not exercise |
| **divergent** | a real repair of the reported defect, but with behaviour differing from the developer's fix on cases outside the test |

## Result

| | patches | share |
|---|---|---|
| correct | 15 | 65% |
| overfitted | 4 | 17% |
| divergent | 4 | 17% |
| **total** | **23** | |

Weighted by run rather than by patch: of the 34 unambiguous passing runs,
**22 (65%) carried a correct patch, 8 (24%) an overfitted one and 4 (12%) a
divergent one.**

Two of the eight instances — `Polly#2638` and `AutoMapper#4645` — admit a
passing patch that leaves the bug reachable. For `AutoMapper#4645`, *every*
passing patch in this subset is incomplete.

### Implication for the headline numbers

The C# baseline pass rate of 41% is an upper bound. Deflating it by the 24%
overfitting rate observed in this subset gives roughly **31% genuinely
repaired**. That is an estimate, not a measurement: it extrapolates from the
single-call subset to the retry and sampling configurations, which were not
verified. The defensible statement is the direction and the order of magnitude —
about a quarter of the passes in this benchmark are not repairs.

## Patch-by-patch verdicts

### App-vNext/Polly#2638 — integer overflow in `BulkheadSemaphoreFactory`

Developer fix: widen to `long` before `Math.Min`, then narrow back —
`(int)Math.Min((long)maxQueueingActions + maxParallelization, int.MaxValue)`.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | qwen/baseline, qwen/context | **overfitted** | Guards only the exact value: `maxQueueingActions == int.MaxValue ? int.MaxValue : Math.Min(maxQueueingActions + maxParallelization, int.MaxValue)`. The addition still overflows for any other pair whose sum exceeds `int.MaxValue` — `maxQueueingActions = int.MaxValue - 1, maxParallelization = 5` throws exactly as before. It passes because the test uses `int.MaxValue` literally. |
| 2 | llama/context | **overfitted** | Same guard, same gap. |
| 3 | qwen/baseline+no-test-output | **correct** | `(long)maxQueueingActions + maxParallelization > int.MaxValue ? int.MaxValue : maxQueueingActions + maxParallelization`. The comparison is evaluated in `long`, and the `int` addition in the false branch is reached only when the sum is provably within range. Equivalent to the developer's fix. |

This instance is the clearest illustration in the benchmark: three patches, all
passing, and two of them do not fix the bug.

### App-vNext/Polly#2827 — `TimeoutRejectedException` lost the timeout value

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | qwen/baseline+no-test-output | **correct** | Character-for-character identical to the developer's fix, in both `AsyncTimeoutEngine.cs` and `TimeoutEngine.cs`: passes `timeout` to the constructor overload that records it. |

### App-vNext/Polly#2953 — continuation deadlock in `ScheduledTaskExecutor`

Developer fix: construct the `TaskCompletionSource` with
`TaskCreationOptions.RunContinuationsAsynchronously`, so a waiter's
continuation cannot run inline on the completing thread.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | qwen/baseline | **divergent** | Replaces the `await` in the executor loop with `GetAwaiter().OnCompleted(...)`. The deadlock does disappear — the continuation no longer runs inline — but the loop no longer waits for the task before dequeuing the next, so the executor's serialisation guarantee is lost. It is a different repair with wider consequences, not the developer's. |

### App-vNext/Polly#3220 — null outcome in `FaultGenerator`

Developer fix: `generatorDelegate(args.Context)?.Exception`.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | phi-4/baseline | **correct** | `is { Exception: { } exception } ? exception : (Exception?)null` — yields `null` when the outcome is null and when its `Exception` is null; same observable result. |
| 2 | phi-4/context | **correct** | `is { } outcome ? outcome.Exception : (Exception?)null` — a direct rewriting of `?.` |
| 3 | phi-4/baseline+no-test-output | **correct** | As patch 1 without the redundant cast. |

### AutoMapper/AutoMapper#4645 — deadlock from licence validation on the construction path

Developer fix: move validation to a **dedicated** thread with
`Task.Factory.StartNew(..., TaskCreationOptions.LongRunning, TaskScheduler.Default)`,
wrap it in `try/catch`, and separately remove the nested `Task.Run(...).GetAwaiter().GetResult()`
inside `LicenseAccessor`. The developer's own comment names the cause: a
cold-start thread-pool starvation while the DI container's build lock is held.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | qwen/baseline, qwen/context, qwen/baseline+no-test-output | **overfitted** | Wraps the call in plain `Task.Run`, which schedules on **the thread pool** — the resource the developer's comment identifies as starved. `LicenseAccessor.cs` is untouched, so the nested blocking wait on a pool thread remains. The constructor returns promptly, which is all the test asserts, while the starvation deadlock is still reachable. No exception handling, so a validation failure becomes an unobserved task exception. |
| 2 | llama/baseline, llama/context | **overfitted** | Identical approach and identical gap. |

Five of the twelve passing runs on this instance come from these two patches.
The test asserts that construction does not block; both patches satisfy exactly
that assertion and nothing more.

### FluentValidation/FluentValidation#2370 — `IComparer` sign assumption

Developer fix: `comparer.Compare(to, from) == -1` → `< 0`, with a comment that
`IComparer<T>` guarantees only the sign.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | qwen/baseline, phi-4/baseline, phi-4/context, qwen/b+nto, phi-4/b+nto | **correct** | The developer's change exactly. |
| 2 | llama/baseline, llama/context | **correct** | The same change; differs only in reproduced indentation. |
| 3 | qwen/context | **correct** | The same change, condition line only. |
| 4 | llama/baseline+no-test-output | **correct** | The same change. |

All five models-configurations converge on the developer's one-token fix. This
is the easiest instance in the benchmark and the only one where every passing
patch is correct and identical.

### FluentValidation/FluentValidation#2372 — `IsChildChainOf` prefix bug

Developer fix: replace `ToString().StartsWith(parentChain.ToString())` with an
element-wise ordinal comparison of the member-name lists. An empty parent chain
is a prefix of everything, so the loop does not execute and the method returns
`true`.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | qwen/baseline, qwen/baseline+no-test-output | **correct** | Element-wise comparison over `_memberNames`; `!=` on `string` is ordinal in C#, matching the developer's `StringComparison.Ordinal`. |
| 2 | llama/baseline | **divergent** | Element-wise, but guards `parentChain._memberNames.Count == 0` and returns **false**. The developer's version returns **true** for an empty parent chain. Repairs the reported defect; disagrees on an edge case the test does not cover. |
| 3 | qwen/context | **correct** | Element-wise comparison. |
| 4 | llama/context | **correct** | Element-wise comparison via local aliases. |
| 5 | phi-4/context | **divergent** | Keeps `StartsWith` and adds a separator check, so `Parent.ChildOther` no longer matches `Parent.Child`. It repairs the reported defect, but it depends on `ValidatorOptions.Global.PropertyChainSeparator` and on `ToString()` formatting rather than on the member list, and an empty parent chain again yields `false`. |
| 6 | llama/baseline+no-test-output | **divergent** | As patch 2: same empty-parent-chain disagreement. |

### serilog/serilog#2247 — `int.MinValue` alignment overflow

Developer fix: after `int.TryParse`, return a `TextToken` when
`width == int.MinValue`, because it has no positive counterpart.

| # | runs | verdict | reason |
|---|---|---|---|
| 1 | llama/baseline, llama/context | **correct** | Folds `|| width == int.MinValue` into the `TryParse` condition. Both branches return `new TextToken(rawText)`, so this is the developer's fix restructured. |
| 2 | qwen/context | **correct** | The same fold. |
| 3 | phi-4/baseline+no-test-output | **correct** | The same fold, condition line only. |

## What this changes about the project's claims

1. **Pass rates are upper bounds, and the gap is measurable.** About a quarter
   of passes in the verified subset are not repairs. This is reported alongside
   every C# figure rather than as a footnote.

2. **Overfitting is concentrated, not uniform.** It appears on the two
   instances whose tests assert a *symptom* — "does not throw for this input",
   "constructor returns promptly" — rather than the repaired behaviour. The
   instances whose tests pin the value (`#2370`, `#2247`, `#2827`) produced no
   overfitted patch at all. The property that predicts overfitting is a
   property of the **test**, not of the model.

3. **The ranking of techniques is unaffected.** Overfitted patches are spread
   across `baseline`, `context` and `baseline+no-test-output` alike, so there
   is no reason to think the equal-budget comparison in Result 3 is distorted
   by them. It cannot be ruled out for `feedback` and `sample`, which were not
   verified; that is stated as a limitation.

4. **No model is cleaner than another.** Overfitted patches came from qwen
   (4 runs) and llama (3 runs); phi-4 contributed none here, but it also
   produced far fewer passes. With eight instances the difference is not
   interpretable.

## Reproducing this

```
python src/analysis/verify_passing_patches.py          # regenerates the patch/fix pairs below
```

The developer fixes are fetched per instance from the merge commit recorded in
`data/candidates/candidates_csharp_pass1.csv`; the model patches are read from `patches/` and parsed
with the harness's own `parse_blocks`, so what is compared here is exactly what
the harness applied.
