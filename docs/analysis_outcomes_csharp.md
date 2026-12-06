# Results — 162 runs, $0.14, languages: csharp

## 1. Three tiers, by technique and model

| lang | technique | model | n | applied | compiled | passed |
|---|---|---|---|---|---|---|
| csharp | baseline | llama-70b | 9 | 100% | 78% | 44% |
| csharp | baseline | phi-4 | 9 | 89% | 100% | 22% |
| csharp | baseline | qwen-coder-32b | 9 | 89% | 88% | 56% |
| csharp | context | llama-70b | 9 | 89% | 88% | 56% |
| csharp | context | phi-4 | 9 | 78% | 71% | 33% |
| csharp | context | qwen-coder-32b | 9 | 100% | 78% | 56% |
| csharp | feedback | llama-70b | 9 | 100% | 89% | 67% |
| csharp | feedback | phi-4 | 9 | 89% | 88% | 22% |
| csharp | feedback | qwen-coder-32b | 9 | 89% | 100% | 78% |
| csharp | sample | llama-70b | 9 | 100% | 100% | 67% |
| csharp | sample | phi-4 | 9 | 100% | 78% | 22% |
| csharp | sample | qwen-coder-32b | 9 | 100% | 89% | 67% |
| csharp | baseline+no-test-output | llama-70b | 9 | 100% | 67% | 22% |
| csharp | baseline+no-test-output | phi-4 | 9 | 89% | 100% | 33% |
| csharp | baseline+no-test-output | qwen-coder-32b | 9 | 100% | 78% | 56% |
| csharp | feedback+blind-retry | llama-70b | 9 | 100% | 89% | 78% |
| csharp | feedback+blind-retry | phi-4 | 9 | 89% | 100% | 22% |
| csharp | feedback+blind-retry | qwen-coder-32b | 9 | 89% | 88% | 67% |

`compiled` is blank for Python by design: the tier does not exist there.
That asymmetry is the project's subject, not a gap in the data.

## 2. Output format vs repair ability

`format_strict` = the response obeyed the exact edit-block format.
`applied` = the patch was usable after lenient parsing.

| model | n | strict format | applied |
|---|---|---|---|
| llama-70b | 54 | 50% | 98% |
| phi-4 | 54 | 100% | 89% |
| qwen-coder-32b | 54 | 100% | 94% |

A model low on the first column and high on the second was being
penalised for punctuation, not for being unable to repair code.

## 3. Where patches die, by language

**csharp** — 162 runs
- never applied: 10 (6%)
- applied but would not compile: 20 (13% of applied)
- compiled but failed the test: 49
- passed: 78 (48%)

## 4. Pass rate by size of the developer's real fix

A crude difficulty proxy, but it tests whether a cross-language gap is
just a difference in how hard the instances are.

| lang | fix size | runs | applied | passed |
|---|---|---|---|---|
| csharp | 1-5 lines | 126 | 94% | 42% |
| csharp | 6-15 lines | 18 | 100% | 72% |
| csharp | 16+ lines | 18 | 83% | 67% |

## 5. Size-matched comparison

Only csharp results in this file. Merge the other machine's
results_python.csv and rerun to get the cross-language cut.

## 6. Failure taxonomy

**csharp**

- `target_tests_fail` — 49
- `compile_failed` — 18
- `block1_no_match` — 8
- `block1_ambiguous` — 3
- `block2_no_match` — 3
- `no_edit_blocks` — 1
- `regression_in_suite` — 1
- `block3_no_match` — 1

## Calibration

- **csharp** baseline pass rate 41% — well calibrated

