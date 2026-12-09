@echo off
REM ===================================================================
REM  Final C# chain - screened benchmark, 9 instances, clean prompts.
REM  Run from the project folder:   scripts/run_csharp.bat
REM  Safe to re-run: finished instances are skipped.
REM ===================================================================

cd /d "%~dp0"

if not exist data/screening/benchmark_frozen.csv (
  echo ERROR: data/screening/benchmark_frozen.csv not found. Are you in the project folder?
  pause
  exit /b 1
)
if not exist src/experiments/run_experiments.py (
  echo ERROR: src/experiments/run_experiments.py not found.
  pause
  exit /b 1
)

REM --- preserve the old unscreened results, once -----------------------
if exist data/results/results_python.csv (
  if not exist data/results/results_prescreening_superseded.csv (
    ren data/results/results_python.csv data/results/results_prescreening_superseded.csv
    echo Preserved old results as data/results/results_prescreening_superseded.csv
  ) else (
    echo data/results/results_prescreening_superseded.csv already exists - leaving data/results/results_python.csv alone
  )
)

echo.
echo ================= 1/6  baseline =================
python src/experiments/run_experiments.py --technique baseline --lang csharp

echo.
echo ================= 2/6  context ==================
python src/experiments/run_experiments.py --technique context --lang csharp

echo.
echo ================= 3/6  feedback =================
python src/experiments/run_experiments.py --technique feedback --lang csharp

echo.
echo ================= 4/6  sample ===================
python src/experiments/run_experiments.py --technique sample --lang csharp

echo.
echo ========== 5/6  ablation: blind-retry ===========
python src/experiments/run_experiments.py --technique feedback --lang csharp --ablate blind-retry

echo.
echo ======== 6/6  ablation: no-test-output ==========
python src/experiments/run_experiments.py --technique baseline --lang csharp --ablate no-test-output

echo.
echo ================= ANALYSIS ======================
python src/analysis/analyze_results.py --md

echo.
echo ================= DONE ==========================
echo Analysis written to docs/analysis_outcomes_csharp.md.
echo.
pause
