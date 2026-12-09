# Finding 1 - evidence

## C#: dropped automatically at the build step (7)

- FluentValidation/FluentValidation#2358 [reads as feature] - feat(PropertyChain): add GetParentChain() to PropertyChain.cs
- App-vNext/Polly#3140 [reads as feature] - feat(extensions): add EnableReloads overload accepting custom IOptionsMonitor
- App-vNext/Polly#3231 [unclear] - Fix flaky test
- App-vNext/Polly#3094 [reads as feature] - Adds caller cancellation token propagation in hedging and timeout strategies
- App-vNext/Polly#2723 [unclear] - xunit v3 preparation
- AutoMapper/AutoMapper#4634 [reads as feature] - Support LicenseKey via environment variable fallback
- AutoMapper/AutoMapper#4583 [unclear] - Fix release pipelines

**4 of 7** have titles that read as additions rather than fixes.

Open the ones marked unclear before you present this number.


## Python: survived the oracle, dropped by you

Validated Python instances: **52**
Of those, failed only via a collection/import error: **2**
Dropped during manual screening: **8**

Overlap - collection-error instances that you also judged not to be bug fixes: **2 of 2**

- pallets/click#3479 - Merge stable into main
- pallets/click#3470 - fix: Skip flaky pager test on macOS with free-threaded Python 3.14t

## What to say in the talk

Report the two counts that are solid: how many C# candidates the build step removed without human involvement, and how many Python non-bug PRs the oracle accepted and manual screening had to catch.

Do not claim the language caused it. The repos differ as well as the languages, and that confound belongs in threats to validity.