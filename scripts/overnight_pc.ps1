# Tonight's run - Windows PC.
#
#   powershell -ExecutionPolicy Bypass -File .\scripts/overnight_pc.ps1
#
# The C# chain runs in THIS window, in the foreground, because C# is where
# things break and you are awake to see it. All three models, both
# configurations, roughly four hours.
#
# The Python baseline starts at the same time in its own minimized window and
# keeps going long after you have gone to bed. Separate process, separate
# clones, so the two never collide.
#
# Safe to re-run: finished instances are skipped.

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

$stamp = Get-Date -Format "yyyyMMdd_HHmm"
$log   = "pc_csharp_$stamp.log"

function Say($msg) {
    $line = "$(Get-Date -Format 'HH:mm:ss')  $msg"
    Write-Host $line
    Add-Content -Path $log -Value $line
}

# --- preflight -------------------------------------------------------------

if (-not (Test-Path ".env")) { Say "ERROR: .env not found"; exit 1 }
if (-not (Select-String -Path ".env" -Pattern "OPENROUTER_API_KEY=." -Quiet)) {
    Say "ERROR: OPENROUTER_API_KEY missing or empty in .env (no spaces around =)"
    exit 1
}
if (-not (Test-Path "data/screening/benchmark_frozen.csv")) {
    Say "ERROR: data/screening/benchmark_frozen.csv not found. Run src/screening/apply_screening.py first."
    exit 1
}
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Say "ERROR: dotnet not on PATH"; exit 1
}

try {
    powercfg /change standby-timeout-ac 0   | Out-Null
    powercfg /change hibernate-timeout-ac 0 | Out-Null
    Say "sleep and hibernate disabled while plugged in"
} catch {
    Say "WARNING: could not change power settings - set sleep to Never in Settings > Power"
}

# --- the Python grind, in the background, for overnight --------------------

$pyFile = Join-Path $PSScriptRoot "_track_python_$stamp.ps1"
Set-Content -Path $pyFile -Encoding UTF8 -Value @"
Set-Location '$PSScriptRoot'
python src/experiments/run_experiments.py --technique baseline --lang python
Write-Host 'Python baseline done.'
"@

Say "starting Python baseline in its own window - this is the overnight job"
$py = Start-Process powershell `
        -ArgumentList "-ExecutionPolicy","Bypass","-File",$pyFile `
        -RedirectStandardOutput "pc_python_$stamp.log" `
        -RedirectStandardError  "pc_python_$stamp.err" `
        -PassThru -WindowStyle Minimized

# --- the C# chain, here, where you can see it ------------------------------

Say "=== baseline / csharp / all models ==="
python src/experiments/run_experiments.py --technique baseline --lang csharp 2>&1 |
    Tee-Object -FilePath $log -Append

Say "=== context / csharp / all models ==="
python src/experiments/run_experiments.py --technique context --lang csharp 2>&1 |
    Tee-Object -FilePath $log -Append

Say "C# COMPLETE - all models, both configurations."
Say "Python baseline is still running in the minimized window."
Say "Check progress.json any time. Leave the machine on and go to bed."

python src/experiments/run_experiments.py --summary 2>&1 | Tee-Object -FilePath $log -Append
