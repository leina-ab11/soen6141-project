# Results — 189 runs, $0.28, languages: csharp

## 1. Three tiers, by technique and model

| lang | technique | model | n | applied | compiled | passed |
|---|---|---|---|---|---|---|
| csharp | baseline | llama-70b | 21 | 76% | 62% | 29% |
| csharp | baseline | phi-4 | 21 | 76% | 81% | 10% |
| csharp | baseline | qwen-coder-32b | 21 | 90% | 63% | 24% |
| csharp | feedback | llama-70b | 21 | 100% | 57% | 24% |
| csharp | feedback | phi-4 | 21 | 81% | 76% | 14% |
| csharp | feedback | qwen-coder-32b | 21 | 95% | 65% | 33% |
| csharp | feedback+blind-retry | llama-70b | 21 | 95% | 65% | 33% |
| csharp | feedback+blind-retry | phi-4 | 21 | 86% | 78% | 10% |
| csharp | feedback+blind-retry | qwen-coder-32b | 21 | 95% | 70% | 29% |

`compiled` is blank for Python by design: the tier does not exist there.
That asymmetry is the project's subject, not a gap in the data.

## 2. Output format vs repair ability

`format_strict` = the response obeyed the exact edit-block format.
`applied` = the patch was usable after lenient parsing.

| model | n | strict format | applied |
|---|---|---|---|
| llama-70b | 63 | 43% | 90% |
| phi-4 | 63 | 100% | 81% |
| qwen-coder-32b | 63 | 95% | 94% |

A model low on the first column and high on the second was being
penalised for punctuation, not for being unable to repair code.

## 3. Where patches die, by language

**csharp** — 189 runs
- never applied: 22 (12%)
- applied but would not compile: 53 (32% of applied)
- compiled but failed the test: 42
- passed: 43 (23%)

## 4. Pass rate by size of the developer's real fix

A crude difficulty proxy, but it tests whether a cross-language gap is
just a difference in how hard the instances are.

| lang | fix size | runs | applied | passed |
|---|---|---|---|---|
| csharp | 1-5 lines | 90 | 89% | 33% |
| csharp | 6-15 lines | 63 | 87% | 11% |
| csharp | 16+ lines | 36 | 89% | 17% |

## 5. Size-matched comparison

Only csharp results in this file. Merge the other machine's
results_python.csv and rerun to get the cross-language cut.

## 6. Failure taxonomy

**csharp**

- `compile_failed` — 64
- `target_tests_fail` — 42
- `block1_no_match` — 20
- `block2_no_match` — 10
- `regression_in_suite` — 6
- `block1_ambiguous` — 3
- `block3_no_match` — 1

## Calibration

- **csharp** baseline pass rate 21% — well calibrated

