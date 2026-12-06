# Results — 528 runs, $1.07, languages: python

## 1. Three tiers, by technique and model

| lang | technique | model | n | applied | compiled | passed |
|---|---|---|---|---|---|---|
| python | baseline | llama-70b | 44 | 82% | n/a | 0% |
| python | baseline | phi-4 | 44 | 70% | n/a | 0% |
| python | baseline | qwen-coder-32b | 44 | 77% | n/a | 0% |
| python | context | llama-70b | 44 | 80% | n/a | 0% |
| python | context | phi-4 | 44 | 55% | n/a | 0% |
| python | context | qwen-coder-32b | 44 | 89% | n/a | 0% |
| python | feedback | llama-70b | 44 | 91% | n/a | 0% |
| python | feedback | phi-4 | 44 | 73% | n/a | 0% |
| python | feedback | qwen-coder-32b | 44 | 89% | n/a | 0% |
| python | sample | llama-70b | 44 | 98% | n/a | 0% |
| python | sample | phi-4 | 44 | 89% | n/a | 0% |
| python | sample | qwen-coder-32b | 44 | 95% | n/a | 0% |

`compiled` is blank for Python by design: the tier does not exist there.
That asymmetry is the project's subject, not a gap in the data.

## 2. Output format vs repair ability

`format_strict` = the response obeyed the exact edit-block format.
`applied` = the patch was usable after lenient parsing.

| model | n | strict format | applied |
|---|---|---|---|
| llama-70b | 176 | 58% | 88% |
| phi-4 | 176 | 96% | 72% |
| qwen-coder-32b | 176 | 100% | 88% |

A model low on the first column and high on the second was being
penalised for punctuation, not for being unable to repair code.

## 3. Where patches die, by language

**python** — 528 runs
- never applied: 94 (18%)
- applied but would not compile: **no such stage in this language**
- compiled but failed the test: 403
- passed: 0 (0%)

## 4. Pass rate by size of the developer's real fix

A crude difficulty proxy, but it tests whether a cross-language gap is
just a difference in how hard the instances are.

| lang | fix size | runs | applied | passed |
|---|---|---|---|---|
| python | 1-5 lines | 132 | 83% | 0% |
| python | 6-15 lines | 180 | 86% | 0% |
| python | 16+ lines | 216 | 79% | 0% |

## 5. Size-matched comparison

Only python results in this file. Merge the other machine's
results_python.csv and rerun to get the cross-language cut.

## 6. Failure taxonomy

**python**

- `target_tests_fail` — 403
- `block1_no_match` — 81
- `block2_no_match` — 16
- `block1_ambiguous` — 10
- `no_edit_blocks` — 10
- `block3_no_match` — 6
- `block6_ambiguous` — 2

## Calibration

- **python** baseline pass rate 0% — TOO HARD - say so and explain the floor effect

