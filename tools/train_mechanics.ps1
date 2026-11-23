# Train the mechanics detector on a synthetic dataset, logging to <run>\train.log.
# Usage (repo root):  powershell -ExecutionPolicy Bypass -File tools\train_mechanics.ps1
# Watch progress in a VS Code terminal:  Get-Content .cache\mech-train-v2\train.log -Wait -Tail 30
param(
    [string]$Data = "data\generated_mechanics\mech-synth-v2-20261120",
    [string]$Run = ".cache\mech-train-v2",
    [int]$Epochs = 60,
    [int]$Batch = 4,
    [int]$Threads = 6,
    [int]$Patience = 15
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
$root = (Get-Location).Path
$python = Join-Path $root '.venv\Scripts\python.exe'
$runDir = Join-Path $root $Run
New-Item -ItemType Directory -Force $runDir | Out-Null
$env:PYTHONUTF8 = '1'
$env:PYTHONUNBUFFERED = '1'
$env:AUGPHYS_OFFLINE = '1'
$env:YOLO_OFFLINE = 'true'
$env:PYTHONPATH = "$root\tools\offline;$root"
$env:AUGPHYS_OFFLINE_LOG = "$runDir\network.jsonl"
$log = Join-Path $runDir 'train.log'
$args = "-u -m backend.tools.mechanics.train --data `"$root\$Data`" --pretrained `"$root\models\yolo26n.pt`" " +
        "--out `"$runDir\run`" --synthetic-bootstrap --epochs $Epochs --imgsz 640 --batch $Batch " +
        "--threads $Threads --patience $Patience --device cpu --execute"
"[$(Get-Date -Format s)] start: $args" | Out-File -Encoding utf8 $log
cmd /c "`"$python`" $args >> `"$log`" 2>&1"
"[$(Get-Date -Format s)] exit code $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
exit $LASTEXITCODE
