# Launch GPU training (mixed synthetic + real) in the background with a log.
# Watch in VS Code:  Get-Content .cache\mech-train-v3\train.log -Wait -Tail 5
# -Retries N: if the run crashes (e.g. out of RAM), resume from last.pt up to N times.
param([string]$Python = $(if ($env:TRAIN_PYTHON) { $env:TRAIN_PYTHON } else { ".venv\Scripts\python.exe" }), [string]$Extra = "", [int]$Retries = 0)
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
New-Item -ItemType Directory -Force .cache\mech-train-v3 | Out-Null
$log = ".cache\mech-train-v3\train.log"
$env:PYTHONUTF8 = '1'; $env:PYTHONUNBUFFERED = '1'; $env:YOLO_OFFLINE = 'true'
"[$(Get-Date -Format s)] start" | Out-File -Encoding utf8 $log
for ($try = 0; $try -le $Retries; $try++) {
    cmd /c "`"$Python`" -u tools\train_mechanics_gpu.py $Extra >> `"$log`" 2>&1"
    $code = $LASTEXITCODE
    if ($code -eq 0) { break }
    "[$(Get-Date -Format s)] crashed (code $code), resume $($try + 1) of $Retries" | Out-File -Append -Encoding utf8 $log
    if ($Extra -notmatch '--resume') { $Extra = "$Extra --resume" }
}
"[$(Get-Date -Format s)] exit $code" | Out-File -Append -Encoding utf8 $log
