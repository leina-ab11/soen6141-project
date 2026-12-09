@echo off
REM ===================================================================
REM  REPLICATION on the expanded C# benchmark - 30 instances, 8 repos.
REM
REM  This does NOT touch data/screening/benchmark_frozen.csv or data/results/results_python.csv. The frozen
REM  9-instance results stay exactly as they are; this writes to
REM  data/results/results_csharp_replication.csv so the two sets can be reported side by side.
REM
REM  Run from the project folder:   scripts/run_csharp_expanded.bat
REM  Safe to re-run: finished (instance, model, technique) cells are
REM  skipped, so a crash or a Ctrl-C costs only the cell in flight.
REM
REM  Order matters. Stop after any stage and you still have a result:
REM    1 baseline            -> does the single-shot rate hold at n=30?
REM    2 feedback            -> does the technique gain hold?
REM    3 blind-retry ablation-> was it the explanation or just the retry?
REM  Stage 3 is the headline. Stages 1+2 are the minimum useful pair.
REM
REM  'context' is deliberately absent: this run is about whether attempts
REM  or explanation pay off at larger n, and re-running context as well
REM  would have tripled the cost of that question. The consequence is
REM  recorded in the report: the expansion compares baseline, blind
REM  retry and feedback only.
REM
REM  NOTE: an earlier version of this comment claimed context would be
REM  identical to baseline on the new instances because they lack a
REM  linked-issue title. That was wrong. 'context' adds the failing
REM  test's own source to the prompt (run_experiments.py, build_prompt),
REM  not the issue title, so it would have differed on every instance.
REM ===================================================================

cd /d "%~dp0"

echo ==================== PREFLIGHT ============================
python src/experiments/check_expansion_setup.py
if errorlevel 1 (
  echo.
  echo Preflight failed. Nothing was run. Fix the items above and try again.
  pause
  exit /b 1
)

set B=--benchmark data/screening/benchmark_expansion_draft.csv --results data/results/results_csharp_replication.csv --lang csharp

echo.
echo ============ 1/3  baseline  (30 x 3 = 90 runs) ============
python src/experiments/run_experiments.py --technique baseline %B%

echo.
echo ============ 2/3  feedback  (30 x 3 = 90 runs) ============
python src/experiments/run_experiments.py --technique feedback %B%

echo.
echo ====== 3/3  ablation: blind-retry  (90 runs) ==============
python src/experiments/run_experiments.py --technique feedback --ablate blind-retry %B%

echo.
echo ===================== ANALYSIS ============================
python src/analysis/analyze_results.py --results data/results/results_csharp_replication.csv --benchmark data/screening/benchmark_expansion_draft.csv --md

echo.
echo ===================== DONE ================================
echo Analysis written to docs/analysis_outcomes_csharp_replication.md.
echo.
pause
