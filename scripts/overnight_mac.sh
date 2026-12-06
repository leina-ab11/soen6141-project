#!/bin/bash
# Overnight run - MacBook, Python context only.
#
#   chmod +x scripts/overnight_mac.sh
#   ./overnight_mac.sh
#
# caffeinate keeps the Mac awake for as long as this script runs.
# Closing the lid still sleeps it, so leave the lid OPEN.
# Safe to re-run: finished instances are skipped.

set -u
cd "$(dirname "$0")"

LOG="overnight_mac_$(date +%Y%m%d_%H%M).log"

if ! grep -q "OPENROUTER_API_KEY=." .env 2>/dev/null; then
  echo "ERROR: OPENROUTER_API_KEY missing or empty in .env (no spaces around =)"
  exit 1
fi

if [ ! -f data/screening/benchmark_frozen.csv ]; then
  echo "ERROR: data/screening/benchmark_frozen.csv not found. Run src/screening/apply_screening.py first."
  exit 1
fi

PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python

echo "started $(date)" | tee -a "$LOG"
echo "using $PY" | tee -a "$LOG"

caffeinate -i -s bash -c "
  echo '=== context / python ===' >> '$LOG'
  $PY src/experiments/run_experiments.py --technique context --lang python 2>&1 | tee -a '$LOG'
"

echo "finished $(date)" | tee -a "$LOG"
$PY src/experiments/run_experiments.py --summary 2>&1 | tee -a "$LOG"
