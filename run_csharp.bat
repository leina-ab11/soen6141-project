@echo off
REM ===================================================================
REM  Final C# chain - screened benchmark, 9 instances, clean prompts.
REM  Run from the project folder:   run_csharp.bat
REM  Safe to re-run: finished instances are skipped.
REM ===================================================================

cd /d "%~dp0"

if not exist benchmark_frozen.csv (
  echo ERROR: benchmark_frozen.csv not found. Are you in the project folder?
  pause
  exit /b 1
)
if not exist run_experiments.py (
  echo ERROR: run_experiments.py not found.
  pause
  exit /b 1
)

REM --- preserve the old unscreened results, once -----------------------
if exist results_python.csv (
  if not exist results_prescreening_superseded.csv (
    ren results_python.csv results_prescreening_superseded.csv
    echo Preserved old results as results_prescreening_superseded.csv
  ) else (
    echo results_prescreening_superseded.csv already exists - leaving results_python.csv alone
  )
)

echo.
echo ================= 1/6  baseline =================
python run_experiments.py --technique baseline --lang csharp

echo.
echo ================= 2/6  context ==================
python run_experiments.py --technique context --lang csharp

echo.
echo ================= 3/6  feedback =================
python run_experiments.py --technique feedback --lang csharp

echo.
echo ================= 4/6  sample ===================
python run_experiments.py --technique sample --lang csharp

echo.
echo ========== 5/6  ablation: blind-retry ===========
python run_experiments.py --technique feedback --lang csharp --ablate blind-retry

echo.
echo ======== 6/6  ablation: no-test-output ==========
python run_experiments.py --technique baseline --lang csharp --ablate no-test-output

echo.
echo ================= ANALYSIS ======================
python analyze_results.py --md

echo.
echo ================= DONE ==========================
echo Paste analysis_outcomes.md into the chat.
echo.
pause
