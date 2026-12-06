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
REM  'context' is deliberately absent: the 21 new instances have no
REM  linked-issue title, so context would be byte-identical to baseline
REM  for 70% of the arm and the comparison would be meaningless.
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
echo Paste the analysis output into the chat.
echo.
pause
