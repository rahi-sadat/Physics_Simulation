# Wait for the mechanics training process to finish, then test best.pt on the 60 real CVAT images.
# Usage: powershell -ExecutionPolicy Bypass -File tools\eval_after_training.ps1
param(
    [string]$Run = ".cache\mech-train-v2",
    [string]$Real = "data\real_pool\mechanics_cvat60",
    [string]$Out = ".cache\mech-eval-real\v2-synthetic"
)
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
$root = (Get-Location).Path
$log = Join-Path $root "$Run\eval_real.log"
"[$(Get-Date -Format s)] waiting for training to finish" | Out-File -Encoding utf8 $log
while (Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
       Where-Object { $_.CommandLine -like '*mechanics.train*' }) {
    Start-Sleep -Seconds 60
}
$best = Join-Path $root "$Run\run\fine_tune\weights\best.pt"
if (-not (Test-Path $best)) {
    "[$(Get-Date -Format s)] no best.pt at $best - training failed? see train.log" | Out-File -Append -Encoding utf8 $log
    exit 1
}
$env:PYTHONUTF8 = '1'; $env:YOLO_OFFLINE = 'true'
$python = Join-Path $root '.venv\Scripts\python.exe'
"[$(Get-Date -Format s)] evaluating $best" | Out-File -Append -Encoding utf8 $log
cmd /c "`"$python`" -m backend.tools.mechanics.synth.eval_real --weights `"$best`" --data `"$root\$Real`" --out `"$root\$Out`" >> `"$log`" 2>&1"
"[$(Get-Date -Format s)] done (exit $LASTEXITCODE). Report: $Out\REPORT.md" | Out-File -Append -Encoding utf8 $log
