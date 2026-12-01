# Presentation script — 12 minutes

*One Pipeline, Two Languages: A Program Repair Benchmark in Python and C#*

SOEN 6141 · Leina Abdelwahab · 2 December 2026

**Slot: 15 minutes, strictly timed. 12 to present, 3 for questions.**

Each slide carries a budget and the clock you should be off it by. Material
marked **IF ASKED** is not in the talk — it is for the 3 minutes of questions.
Deeper answers are in `method-qa.md`.

**The three things that must land, whatever else gets cut:**

1. One pipeline, two languages. 70 instances, 11 repositories. The C# compiler
   rejected 7 non-bugs for free; the Python pipeline rejected 0.
2. Same models, same prompts: C# 41%, Python 0 of 948 runs.
3. Nothing beat trying three times. The explanation was worth 0 points —
   twice, on two different sets.

---

## 1 · One Pipeline, Two Languages
**15s — off by 0:15**

One sentence, then move: I built the same bug-fixing benchmark twice, once in
Python and once in C#, using one pipeline — and the two languages did not
behave the same way.

Do not read the title aloud.

---

## 2 · If you build the same benchmark twice, do you get the same thing?
**60s — off by 1:15**

Every repair benchmark is single-language: Defects4J is Java, BugsInPy and
SWE-bench are Python. Good benchmarks, but none can tell you whether the
language changes how a benchmark behaves.

And comparing two existing ones compares their authors, not their languages —
different teams, years, selection rules, oracles.

A controlled comparison needs one pipeline with only the language varying.
That is what I built.

---

## 3 · The test comes from after the fix. The code comes from before it.
**90s — off by 2:45**

Step 2 is the trick, so say it slowly: **the tests come from the FIXED commit,
the source from the commit BEFORE it.** Old buggy source, developer's new test,
same working tree.

So the test fails — it was written to catch this bug. Swap in the fixed source
and it passes. Fail either check and the candidate is gone. **Forty of a
hundred and two** were — twenty Python, twenty C# — and the commonest reason,
**eighteen**, was the PR's own new test passing even against the old code.

Then a step the oracle cannot do. A feature with a new test ALSO fails then
passes. So I read all 62 by hand: **was the old behaviour wrong, or merely
absent?** Both examples on screen are real ones.

**IF ASKED — yes, the tests ran in both languages.** `tests_pass_before_fix`
could not exist otherwise.

**IF ASKED — the 40 drops.** Lead with the mechanism, because the obvious
reading is wrong: not that the buggy code passed the project's suite, but that
the PR's *own new test* passed against the old code, so it never touched the
bug.

| reason | n |
|---|---|
| the PR's new test already passed | **18** |
| still failed after the developer's fix | 11 |
| would not compile on the old source (C# only) | 7 |
| no test method names to filter on | 2 |
| pytest collected nothing · pre-fix run errored | 1 · 1 |

Twenty and twenty is a coincidence — say so. And 67% dropped in C# against 28%
in Python is not a language claim: the C# oracle is stricter because it has a
compile step to fail at.

---

## 4 · Same pipeline, same rules. Very different yields.
**90s — off by 4:15**

The benchmark is **70 instances across 11 repositories.** Three in Python —
click, rich, requests. Eight in C# — AutoMapper, Dapper, FluentAssertions,
FluentValidation, MediatR, NLog, Polly, Serilog.

Then say the word **frozen**, because it is what protects the result: every
number in this deck is measured on the **53** instances that existed before I
ran a single model — 44 Python, 9 C#. The other 17 are C# added afterwards and
re-run tonight as a separate replication.

Now the finding, and it happens before any model is involved. A feature's test
calls the thing the pull request just added. Run it against the old code.

In **C#** the project will not compile — the method does not exist yet.
Dropped before a test runs, **seven times, for free.**

In **Python** the same test runs, raises `ImportError`, and ImportError *is* a
failure — exactly what my oracle looks for. So the feature sails through
validation looking like a perfect bug, and the only thing between it and my
benchmark is me reading the diff.

Four of the seven were features, three were CI changes. Not claiming the
language caused it — different repositories, and that is in threats to validity.

**IF ASKED — why not use all 70?** You do not add instances to a benchmark
mid-experiment. Once you can see which instances your models pass, any instance
you add is chosen with the answers visible. The set was frozen first; the
additions are reported separately.

**IF ASKED — the funnel.** 303 mined → 109 passed the oracle → 70 after
screening. Nine of the frozen 62 were features, not bugs.

**IF ASKED — why 8 C# repos and not 10?** Six new projects were mined; one
would not build at all and RestSharp produced 15 candidates of which none
survived the oracle. And NLog alone gave 76 of 138 candidates, which is why
there is a 6-per-project cap — without it the arm would have measured NLog.

---

## 5 · Four ways of asking. Three ways of failing.
**75s — off by 5:30**

Left column, what the model was given. **Budgets matched on purpose:** baseline
and context both get one call, so any gap between them is the information, not
the compute. Feedback and sample both get three, which separates *told what
went wrong* from *given more shots*.

Right column is what lets me see anything. Most papers report one number.
**Applied** — did the edit land. **Compiled** — is it legal code, C# only.
**Passed** — does it fix the bug.

Three open-weight models, 14 to 70 billion parameters, temperature zero.

**IF ASKED — how "applied" is decided.** Backup slide 12 shows it. The model
does not rewrite the file; it must **quote the lines it wants replaced** inside
markers I specify. Applied means every quoted block was found in the file and
the replacement written to disk. Locating is four attempts, loosest last —
exact, trailing whitespace, indentation, all whitespace — and which one worked
is recorded per patch, so loose matches are reportable rather than hidden. A
block matching in two places is refused as ambiguous, never guessed.

---

## 6 · Three open models. Two separate skills.
**75s — off by 6:45**

Two separate skills. **Obeying the format** is writing the edit block the way I
asked. **Quoting** is copying real lines accurately enough to locate.

When they fail to apply, all three fail the same way — the lines they quoted
are not in the file. Where they differ is format: **100, 98, 50 percent.**

Llama, the largest, obeyed half the time and still produced the most usable
patches. So scoring strictly ranks it last and scoring tolerantly ranks it
first. The same split showed up in C# tonight: 43% format, 90% applied.

**IF ASKED — why the Python arm here?** 44 instances per model against nine in
C#, so it is the larger sample for telling models apart. And since nothing
passes in Python, the only thing measurable there is validity — which is
exactly where the models differ.

---

## 7 · One pipeline. One benchmark works, one doesn't.
**60s — off by 7:45**

The headline. Same pipeline, same models, same prompts. **C# 41 percent** —
eleven of twenty-seven runs. **Python zero of a hundred and thirty-two.**

If I had built only the Python arm I would have concluded these models cannot
repair bugs. Only the C# arm, that they can, four times in ten.

The table is the credibility. A zero from one run is a bug you did not chase.
**Nine hundred and forty-eight runs at zero is a finding.**

**IF ASKED — the fifth row** is an earlier pass over the larger pre-screening
set of 52 instances, title only, no test output. Reported separately because
the denominator differs.

---

## 8 · Attempts buy repairs. Explanations don't.
**75s — off by 9:00**

Five bars. **Do not read the numbers out** — walk down them and let the lengths
do the work.

- **1 try** — 41%
- **1 try, plus the failing test's source** — 48%
- **3 tries, each starting fresh** — 52%
- **3 tries, each seeing the ones before it** — 56%
- **…and told why each one failed** — 56%

Stop on the last bar and let them look before you say anything. *"Same three
tries, same conversation — but this time I also hand it the compiler error and
the failing assertion. I tell it exactly why each patch failed."* **Same
length.**

So every point of the gain is more tries, and being told *why* is worth zero.
That is the opposite of what the repair literature assumes. **These models
permute; they do not diagnose.** And it is the one result that did not split by
language — in Python all five bars are 0%.

**Then the orange line — this is the strongest thing you have.** The
replication finished tonight: **21 further C# instances, 189 runs.** 21% for
one try, 24% for three, 24% for three with the explanation. Not just the same
percentage — **the same 15 passes out of 63, both times.**

Be straight about what did *not* replicate: the magnitudes. Baseline fell from
41% to 21%, because nine instances from four mature libraries were easier than
twenty-one across eight. **The equality is the claim; the percentages never
were.**

**IF ASKED — why 21 and not 26?** The batch was launched before screening
finished, so it ran the pre-screening list: 21 of the 26 keepers were covered,
and the other five were screened in after it started. Three PRs that screening
later removed were in the batch and are excluded from every figure — they
contributed zero passes, so the counts are unchanged either way. The screening
was committed before any result was looked at, and the git timestamp proves it.

---

## 9 · Six defects in my own code. Every one changed a result.
**75s — off by 10:15**

Three cards on screen, three more named in one line. **Spend the time on card
one**, because nobody here knows what an edit block is.

**Card 1 — my parser was too strict.** To change a file the model has to quote
the lines it wants replaced, between markers I specify. Llama got the fix right
and the markers wrong — dropped a keyword, swapped two. My parser threw the
whole response away. Relaxed it, and Llama went from **20% to 60%.** Worst
model in the study to best. Same replies, only my regular expression changed.

**Card 2 — my prompt leaked the answer.** I was putting the pull request
description in as background. A developer writes that *after* finishing the
fix, and on **15 of 53** it named the exact method they added. I was asking the
model to solve a problem and handing it the solution. The rule I settled on:
*written before the fix is fair, written by the person who wrote it is not.*

**Card 3 — my scoring read the wrong try.** With three attempts allowed I
recorded whether the *last* one worked rather than whether *any* did. A model
that fixed the bug on attempt two and broke it again on three scored zero.
**73% to 84%** once read correctly — no reruns, same data.

Then the line that matters, delivered slowly. **None of the six crashed.**
Every one was found because a number looked wrong — Llama below Phi-4, three
attempts below one, a repository with no results at all. If I had trusted my
own summary table I would have reported all six.

The literature worries about training contamination, whether the model
memorised the fix. My date window handles that. **This is contamination in my
own code, and nobody checks for it.**

---

## 10 · What I can't claim
**60s — off by 11:15**

Weaknesses before anyone asks.

**Nine C# instances.** One instance moves a figure 11 points. Tonight's
replication cuts that to 5 — and the magnitudes did move, 41% to 21%. The
equality survived; the exact percentages did not.

**Different repositories.** Three Python against eight C#. I cannot attribute
anything to the language itself.

**Half my data is silent.** Every technique scored 0% on Python, so 44
instances and 528 runs say nothing about techniques. A floor effect.

Two things I checked and ruled out. **Contamination** — both arms sit entirely
after all three model cutoffs. **Fix size** — Python is still zero restricted
to fixes of five lines or fewer.

---

## 11 · Where it lands
**45s — off by 12:00**

Two findings, and keep them apart.

**Structural:** three stages diverged — construction, calibration, evaluation —
and one mechanism explains all three. *The compile step turns vague, late
failures into precise, early ones.*

**And one that did not split by language:** nothing beat trying three times.
It replicated tonight on 21 further instances — 21, 24, 24.

The design I would actually want is matched repository pairs across the two
languages, the only thing that could attribute any of this to the language
rather than the projects.

**Do not apologise for the Python zero. End on the mechanism. The zero is
evidence.**

---

## 12 · Backup — not presented

The real prompt on the left, the edit-block format and the three outcome tiers
on the right. **Do not advance into it.** It is one arrow-press away if someone
asks what the prompt looked like or what "applied" means.

---

## If you are running long

**Checkpoint at 6:00 — you should be starting slide 7.**

1. **Skip slide 6, the models.** Most self-contained, and "which models" is a
   Q&A question. Buys 75s.
2. **Compress slide 5** to the left column only. Buys 40s.
3. **Cut the ruled-out items on slide 10**, keep the three weaknesses. Buys 25s.

**Never cut 7, 8 or 11** — the headline, the ablation, the close.

## If you finish early

Do not pad. Stop, and say: *"That's the work — happy to take questions."*
Finishing at 10:30 is a good outcome, not a short one.

## Before you walk in

- Deck open, slide 1 showing, speaker notes on your screen
- `method-qa.md` open in a second window for the Q&A
- Know that slide 12 exists and that you are not presenting it
- Rehearse twice with a timer. The first run will be long; the second will not.
