# Screening report

Screened 62 validated instances by hand. Kept 53, excluded 9.

## Final benchmark

| Language | Repository | Instances |
|---|---|---|
| csharp | App-vNext/Polly | 4 |
| csharp | AutoMapper/AutoMapper | 1 |
| csharp | FluentValidation/FluentValidation | 3 |
| csharp | serilog/serilog | 1 |
| python | Textualize/rich | 11 |
| python | pallets/click | 29 |
| python | psf/requests | 4 |
| **csharp** | **total** | **9** |
| **python** | **total** | **44** |

## Exclusions

| Reason | n |
|---|---|
| Adds a SelfLog diagnostic warning that did not previously exist. No prior behaviour was incorrect - extra arguments were silently accepted by design, and the change introduces new diagnostic output rather than correcting a result. | 1 |
| Followup to #1572, which added get_pager_file. Adds that feature's test suite and reworks its implementation. The changelog records no fix - it only appends :pr:3405 to the existing 'Add click.get_pager_file' entry - and the feature was still unreleased (versionadded moved 8.2 -> 8.4), so no user could encounter it. | 1 |
| test management: skips a flaky test on one platform/interpreter combination | 1 |
| feature: adds a new help parameter to click.argument() (#2983) | 1 |
| merge commit, not a bug fix | 1 |
| backport of #3504 to the stable branch; duplicate of a change already in the set | 1 |
| Adds incremental flushing so pager output appears as it is produced. The prior behaviour - buffering until completion - was the existing design and produced correct output; this changes responsiveness, not correctness. | 1 |
| feature: adds a new public method Option.get_help_spec (#2516) | 1 |
| Changes the design of the positional-arguments help section and alters Argument.get_help_record's return contract from 'tuple | None' to 'tuple'. The changelog describes new behaviour ('lists every argument', 'always returns a tuple'), in contrast to the explicit 'Fix' and 'no longer' entries for real defects in the same release. Documentation was updated in two files. | 1 |

Full record in `data/screening/screening_drops.csv`.

## Non-bug instances admitted by the oracle

Of the instances that passed the fail-to-pass oracle, 8 Python and 1 C# turned out not to be bug fixes on manual inspection.

