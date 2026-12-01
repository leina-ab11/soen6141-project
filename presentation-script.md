# Presentation script — 12 minutes

*One Pipeline, Two Languages: A Program Repair Benchmark in Python and C#*

SOEN 6141 · Leina Abdelwahab · 2 December 2026

**Slot: 15 minutes, strictly timed. 12 to present, 3 for questions.**

Each slide carries a budget and a cumulative clock. Behind the clock means
you are running long — the cut plan is at the end. Depth you cut from the talk
lives in `method-qa.md`; that is what the 3 minutes of questions are for.

---

## 1. One Pipeline, Two Languages
**15s — be off this slide by 0:15**

One sentence, then move: I built the same bug-fixing benchmark twice, once in Python and once in C#, using one pipeline — and the two languages did not behave the same way.

Do not read the title aloud.

---

## 2. If you build the same benchmark twice, in two languages, with one pipeline — do you get the same thing?
**60s — be off this slide by 1:15**

Every repair benchmark is single-language: Defects4J is Java, BugsInPy and SWE-bench are Python. Good benchmarks, but none can tell you whether the language changes how a benchmark behaves.

And comparing two existing ones compares their authors, not their languages — different teams, years, selection rules, oracles.

A controlled comparison needs one pipeline with only the language varying. That is what I built.

---

## 3. The test comes from after the fix. The code comes from before it.
**90s — be off this slide by 2:45**

Step 2 is the trick, so say it slowly: the tests come from the FIXED commit, the source from the commit BEFORE it. Old buggy source, developer's new test, same working tree.

So the test fails — it was written to catch this bug. Swap in the fixed source and it passes. Fail either check and the candidate is gone. Forty of a hundred and two were — twenty Python, twenty C# — and the commonest reason, eighteen of them, was the test passing even against the old code.

Then a step the oracle cannot do. A feature with a new test ALSO fails then passes. So I read all 62 by hand: was the old behaviour wrong, or merely absent? Both examples on screen are real ones.

If asked: yes, the tests ran in both languages.

**If asked about the 40 of 102** — the drop reasons, from `drops.csv` and
`drops_csharp.csv`. Say the mechanism first, because the obvious reading is wrong:
it is *not* that the buggy code passed the project's test suite. It is that the
pull request's **own new test** passed when run against the old code — so that
test never exercised the bug, and the candidate gives me no oracle. Of the 40:

| reason | n | what it means |
|---|---|---|
| `tests_pass_before_fix` | **18** | the PR's new test passed against the old code — never touched the bug (7 Python + 11 C#) |
| `tests_not_passing_after_fix` | 11 | still failed *after* the developer's fix — flaky, environment-dependent, or needs more of the PR than the test files |
| `build_failed_prefix` | 7 | the project would not compile with the new tests on the old source (C# only — this is Finding 1) |
| `no_test_methods_parsed` | 2 | no `[Fact]` / `[Theory]` method names to build a `--filter` from |
| `no_tests_collected` | 1 | pytest collected nothing |
| `error_running_tests_prefix` | 1 | the pre-fix run errored out rather than failing |

Two things worth volunteering: the split is **exactly 20 and 20**, which is a
coincidence and I say so; and a 61% C# drop rate against 28% in Python is not a
language claim — the C# oracle is simply stricter, because it has a compile step
to fail at.


---

## 4. Same pipeline, same rules. Very different yields.
**90s — be off this slide by 4:15**

The benchmark is 70 instances across 11 repositories. Three in Python — click,
rich, requests. Eight in C# — AutoMapper, Dapper, FluentAssertions,
FluentValidation, MediatR, NLog, Polly, Serilog.

Then say the word **frozen**, because it is the one that protects the result:
every number in this deck is measured on the **53** instances that existed
before I ran a single model — 44 Python and 9 C#. The other 17 are C# instances
added last week, after the experiment, and they are running as a separate
replication.

**If asked why not all 70:** because you do not add instances to a benchmark
mid-experiment. Choosing new instances while you can already see which ones your
models pass means choosing data that flatters the result. The set was frozen
first; the additions are reported separately.

The 231 C# candidates are two passes: 30 from the four original repos, then 201
more from six further projects. Four of those six survived — one would not build
at all, and RestSharp gave 15 candidates of which none passed the oracle — which
is why the arm spans 8 repositories and not 10.

Now the finding. A feature's test calls the thing the pull request just added. In C# that will not compile, so it is dropped before a test runs — seven times, for free. In Python it runs, raises ImportError, and ImportError is a failure, which is exactly what my oracle wants. The feature sails through looking like a perfect bug.

Four of those seven were features, three were CI changes. Not claiming the language caused it — different repositories.

---

## 5. Four ways of asking. Three ways of failing.
**75s — be off this slide by 5:30**

Left column, what the model was given. Budgets matched on purpose: baseline and context both get one call, so any gap is the information not the compute. Feedback and sample both get three, which separates being told why from simply getting more shots.

Right column is what lets me see anything. Most papers report one number. Applied: did the edit land. Compiled: is it legal code — C# only. Passed: does it fix the bug.

Three open-weight models, 14 to 70 billion parameters, temperature zero.

**If asked how "applied" was decided** — this is the mechanism, and slide 12
(backup) has it on screen if you want to show it.

The model does not emit a diff and it does not rewrite the file. It must
**quote the lines it wants replaced**, in a SEARCH/REPLACE block:

```
<<<<<<< SEARCH
(lines copied verbatim from the source)
=======
(the replacement lines)
>>>>>>> REPLACE
```

**Applied** means every SEARCH block was located in the file and the
replacement written to disk. Locating is four attempts, loosest last, in
`locate()`:

1. **exact** — the string occurs once
2. **trailing whitespace ignored**
3. **indentation and tabs ignored**
4. **all whitespace ignored** — last resort, needs 2+ real lines

Which tier succeeded is recorded per patch as `match_mode`, so the share
resting on loose matching is reportable rather than hidden. A block that
matches in **two** places is refused as `ambiguous` rather than guessed —
guessing would corrupt the file silently and the test result would be
meaningless.

Two things to volunteer here:

**Why not just let the model rewrite the file.** Then "applied" is trivially
always true and the tier tells you nothing. Quoting is what makes failure to
apply measurable — and it turned out to be where the three models differ most.

**This matcher is harness defect number one.** Strict parsing took Llama from
20% to 60% on C# once relaxed. The tolerance is not generosity; it is the
difference between measuring repair and measuring transcription accuracy.

---

## 6. Three open models. Two separate skills.
**75s — be off this slide by 6:45**

Two separate skills. Obeying the format is writing the edit block the way I asked. Quoting is copying real lines accurately enough to locate.

When they fail to apply, all three fail the same way — the lines they quoted are not in the file. Where they differ is format: 100, 98, 50 percent.

Llama, the largest, obeyed half the time and still produced the most usable patches. So scoring strictly ranks it last and scoring tolerantly ranks it first.

Every number here is a column in results.csv, not a judgement.

---

## 7. One pipeline. One benchmark works, one doesn't.
**60s — be off this slide by 7:45**

The headline. Same pipeline, same models, same prompts. C# 41 percent — eleven of twenty-seven runs. Python zero of a hundred and thirty-two.

If I had built only the Python arm I would have concluded these models cannot repair bugs. Only the C# arm, that they can, four times in ten.

The table is the credibility. A zero from one run is a bug you did not chase. Nine hundred and forty-eight runs at zero is a finding.

The fifth row is an earlier pass over the larger pre-screening set of 52 instances, with the title only and no test output. I report it separately because the instance count differs — it is not the same denominator as the other four.

---

## 8. Attempts buy repairs. Explanations don't.
**75s — be off this slide by 9:00**

Five bars. **Do not read the numbers out** — walk down them and let the lengths
do the work.

- **1 try** — 41%. The control.
- **1 try, plus the failing test's source** — 48%.
- **3 tries, each starting fresh** — 52%.
- **3 tries, each seeing the ones before it** — 56%.
- **…and told why each one failed** — 56%.

Then stop on the last bar and let them look. *Same three tries, same
conversation — but this time I also hand it the compiler error and the failing
assertion. I tell it exactly why each patch failed.* **Same length.**

So every point of the gain is more tries, and being told *why* is worth zero.
That is the opposite of what the repair literature assumes. These models
permute; they do not diagnose.

And it is the one result that did not split by language — in Python all five
bars are 0%.

**Then the orange line, and deliver it as the strongest thing you have.** The
replication finished tonight: **21 further C# instances, 189 runs.** 21% for one
try, 24% for three, 24% for three with the explanation. Not just the same
percentage — **the same 15 passes out of 63, both times.**

Be straight about what did *not* replicate: the magnitudes. Baseline fell from
41% to 21%, because nine instances from four mature libraries were easier than
twenty-one across eight. **The equality is the claim; the percentages never
were.**

**If asked why 21 and not 26:** the batch was launched before screening was
finished, so it ran the pre-screening list. 21 of the 26 keepers were covered;
the other five were screened in after it started. Three PRs that screening
later removed were in the batch and are excluded from every figure — they
contributed zero passes, so the counts are unchanged either way. The screening
was committed before any result was looked at, which is the property that
matters, and the git timestamp proves it.

---

## 9. Six defects in my own code. Every one changed a result.
**75s — be off this slide by 10:15**

Three cards on screen, three more named in one line. Take the first card
properly, because nobody here knows what an edit block is: to change a file the
model has to quote the lines it wants replaced, between markers I specify.

**Card 1 — my parser was too strict.** Llama got the fix right and the
punctuation wrong: dropped a keyword, swapped two markers. My parser threw the
whole response away as unusable. Relaxed it, and Llama went from twenty percent
to sixty. Worst model in the study to best. Same replies, only my regular
expression changed.

**Card 2 — my prompt leaked the answer.** I was putting the pull request
description in as background. A developer writes that after finishing the fix,
and on fifteen of fifty-three it named the exact method they added. I was asking
the model to solve a problem and handing it the solution. The rule I settled on:
written before the fix is fair, written by the person who wrote it is not.
Issue reports in, PR descriptions out.

**Card 3 — my scoring read the wrong try.** With three attempts allowed I was
recording whether the *last* one worked rather than whether *any* did. A model
that fixed the bug on attempt two and broke it again on three scored zero.
Seventy-three to eighty-four percent once read correctly — no reruns, same data.

Then the line that matters. **None of the six crashed.** Every one was found
because a number looked wrong — Llama below Phi-4, three attempts below one, a
repository with no results at all. If I had trusted my own summary table I would
have reported all six.

The literature worries about training contamination, whether the model memorised
the fix. My date window handles that. This is contamination in my own code, and
nobody checks for it.

---

## 10. What I can't claim
**60s — be off this slide by 11:15**

Weaknesses before anyone asks.

Nine instances: one changing outcome moves a figure eleven points. Different repositories, so I cannot attribute anything to the language itself. And half my data is silent — every technique scored zero on Python, so 44 instances and 528 runs say nothing about techniques.

Two things I checked and ruled out. Contamination: both arms sit entirely after all three model cutoffs. Fix size: Python is still zero restricted to fixes of five lines or fewer.

---

## 11. Where it lands
**45s — be off this slide by 12:00**

Two findings, and keep them apart.

Structural: three stages diverged, one mechanism underneath — the compile step turns vague, late failures into precise, early ones.

And one that did not split by language: nothing beat trying three times.

The replication finished tonight on 21 further instances and 189 runs: 21, 24,
24. The equality held at more than twice the sample; the magnitudes did not.
The design I would actually want is matched repository pairs.

Do not apologise for the Python zero. End on the mechanism. The zero is evidence.

---

## Slide 12 — backup, not presented

After the close there is one backup slide: the real prompt on the left, the
edit-block format and the three outcome tiers on the right. **Do not advance
into it.** It exists so that "what did the prompt look like?" or "what counts
as applied?" is answered by showing rather than describing. Know it is there
and that it is one arrow-press away.

## Timing

1026 words of notes, 12:00 of budget, 11 presented slides + 1 backup.
Words alone are 7.9 min at 130 wpm; the rest is pauses and time on
the tables. If a first rehearsal comes in at 9 minutes, that is correct.

## If you are running long

Checkpoint at **6:00** — you should be starting slide 7 (Results).

1. **Skip slide 6, the models.** Most self-contained, and "which models" is a
   Q&A question. Buys 75s.
2. **Compress slide 5** to the left column only. Buys 40s.
3. **Cut the ruled-out items on slide 10**, keep the three weaknesses. Buys 25s.

Never cut 7, 8 or 11 — the headline, the ablation, the close.

## The three things to land

1. One pipeline, two languages: 44 Python instances, 9 C#. The C# compiler
   rejected 7 non-bugs for free; the Python pipeline rejected 0.
2. Same models, same prompts: C# baseline 41% (11 of 27 runs), Python 0 of 948
   runs across every condition tried.
3. At equal budget nothing beat trying three times — the explanation was worth
   0 points, on 9 instances and again on the 21-instance replication (15 of 63
   passes either way). And six defects in my own harness changed the results.

