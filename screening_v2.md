# Screening the expanded C# arm

21 instances reviewed. 17 kept, 4 dropped.

Screening was done before any result of the replication run was
inspected; the commit that added this file is the timestamp. Each
verdict answers one question: was the old behaviour *wrong*, or
merely *absent*? Wrong is a defect and belongs in a repair
benchmark. Absent is a feature request and does not.

No in-repo changelog exists for any of these four projects, so the
evidence was the linked issue where one existed (9 of 21), and
otherwise the diff and the names of the tests added.

## Kept

- **DapperLib/Dapper#2218** — a race with CollectCacheGarbage let a second GetCacheInfo
- **DapperLib/Dapper#2274** — the original exception from an unbuffered grid read was replaced by a later one and lost, so the caller saw the wrong failure - issue #2092, ReadUnbufferedAsync hiding exceptions
- **DapperLib/Dapper#2279** — a getter-only property passed null into ILGenerator.Emit, surfacing as ArgumentNullException with the internal parameter name "meth" instead of a usable error - issue #1148
- **NLog/NLog#6308** — expando and header dictionary keys were written unescaped,
- **NLog/NLog#6376** — a successful FlushAsync left a faulted timeout task unobserved, raising TaskScheduler.UnobservedTaskException in the host app - wrong behaviour
- **NLog/NLog#6377** — ignoreCase highlighting failed under tr-TR because the comparison was culture-sensitive; the non-ignoreCase branch was already ordinal - wrong behaviour, not missing behaviour
- **NLog/NLog#6380** — condition literals threw OverflowException at parse time, including -2147483648 which is inside Int32 range; comparisons already promoted to long while literal parsing did not - wrong behaviour
- **fluentassertions/fluentassertions#3067** — a single InternalTraceWriter was reused across assertions when WithTracing was set globally, so traces accumulated between assertions and corrupted under concurrent use - issue #2619
- **fluentassertions/fluentassertions#3150** — formatting a nested collection whose first element is empty
- **fluentassertions/fluentassertions#3151** — Be() threw FormatException instead of reporting the
- **fluentassertions/fluentassertions#3282** — HaveProperty and NotHaveProperty both returned the opposite
- **fluentassertions/fluentassertions#3354** — marked as a bug and it fixes manually constructed jsonNode
- **jbogard/MediatR#1156** — Assembly.DefinedTypes threw ReflectionTypeLoadException on F# assemblies, so AddMediatR() failed during DI registration and the app would not start - replaced with a loadable-types fallback. Evidence is the diff only: no linked issue and a one-line PR body.
- **jbogard/MediatR#1171** — a blank or whitespace LicenseKey was treated as configured, so validation logged FATAL for a key the user had simply left empty - issue #1170
- **jbogard/MediatR#1174** — Mediator's constructor blocked on Task.Run(...).GetResult()
- **jbogard/MediatR#1190** — valid license key was reported as corrupted when the host app
- **jbogard/MediatR#1197** — the guard checked MaxGenericTypeParameters > 0 instead of MaxGenericTypeRegistrations > 0, so the documented disable value of 0 threw instead of disabling - reporter confirmed in issue #1196

## Dropped

- **NLog/NLog#6348** — issue #4964 is a feature request — "it could be nice one
- **NLog/NLog#6378** — same root cause as #6377, the author's own follow-up sweep of the identical StringComparison defect at a second code site. One bug, one instance.
- **fluentassertions/fluentassertions#3198** — the assertion's verdict was always correct — only the
- **jbogard/MediatR#1163** — adds a LogWarning where none existed when a perpetual license has no build date. The expiration error it fell through to was correct; only the diagnostic was absent. New capability, not corrected behaviour.
