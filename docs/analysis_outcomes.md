# Results — 216 runs, $0.34, languages: csharp

## 1. Three tiers, by technique and model

| lang | technique | model | n | applied | compiled | passed |
|---|---|---|---|---|---|---|
| csharp | baseline | llama-70b | 24 | 79% | 63% | 25% |
| csharp | baseline | phi-4 | 24 | 79% | 74% | 8% |
| csharp | baseline | qwen-coder-32b | 24 | 88% | 67% | 21% |
| csharp | feedback | llama-70b | 24 | 96% | 57% | 21% |
| csharp | feedback | phi-4 | 24 | 83% | 75% | 12% |
| csharp | feedback | qwen-coder-32b | 24 | 92% | 68% | 29% |
| csharp | feedback+blind-retry | llama-70b | 24 | 96% | 65% | 29% |
| csharp | feedback+blind-retry | phi-4 | 24 | 88% | 76% | 8% |
| csharp | feedback+blind-retry | qwen-coder-32b | 24 | 92% | 73% | 25% |

`compiled` is blank for Python by design: the tier does not exist there.
That asymmetry is the project's subject, not a gap in the data.

## 2. Output format vs repair ability

`format_strict` = the response obeyed the exact edit-block format.
`applied` = the patch was usable after lenient parsing.

| model | n | strict format | applied |
|---|---|---|---|
| llama-70b | 72 | 49% | 90% |
| phi-4 | 72 | 100% | 83% |
| qwen-coder-32b | 72 | 96% | 90% |

A model low on the first column and high on the second was being
penalised for punctuation, not for being unable to repair code.

## 3. Where patches die, by language

**csharp** — 216 runs
- never applied: 26 (12%)
- applied but would not compile: 60 (32% of applied)
- compiled but failed the test: 50
- passed: 43 (20%)

## 4. Pass rate by size of the developer's real fix

A crude difficulty proxy, but it tests whether a cross-language gap is
just a difference in how hard the instances are.

| lang | fix size | runs | applied | passed |
|---|---|---|---|---|
| csharp | 1-5 lines | 99 | 89% | 30% |
| csharp | 6-15 lines | 72 | 85% | 10% |
| csharp | 16+ lines | 45 | 91% | 13% |

## 5. Size-matched comparison

Only csharp results in this file. Merge the other machine's
data/results/results_python.csv and rerun to get the cross-language cut.

## 6. Failure taxonomy

**csharp**

- `compile_failed` — 72
- `target_tests_fail` — 50
- `block1_no_match` — 20
- `regression_in_suite` — 12
- `block2_no_match` — 12
- `block1_ambiguous` — 6
- `block3_no_match` — 1

## Calibration

- **csharp** baseline pass rate 18% — well calibrated

