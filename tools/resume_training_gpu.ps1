# Resume mechanics training on the GPU, then test best.pt on the 60 real CVAT images.
# Uses a Python that has CUDA PyTorch + Ultralytics (default: $env:TRAIN_PYTHON, else .venv).
# Watch in VS Code:  Get-Content .cache\mech-train-v2\train_gpu.log -Wait -Tail 5
param(
    [string]$Python = $(if ($env:TRAIN_PYTHON) { $env:TRAIN_PYTHON } else { ".venv\Scripts\python.exe" }),
    [string]$Run = ".cache\mech-train-v2",
    [int]$Batch = 16
)
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
$root = (Get-Location).Path
$log = Join-Path $root "$Run\train_gpu.log"
$env:PYTHONUTF8 = '1'; $env:PYTHONUNBUFFERED = '1'; $env:YOLO_OFFLINE = 'true'
"[$(Get-Date -Format s)] resume on GPU with $Python" | Out-File -Encoding utf8 $log
cmd /c "`"$Python`" -u tools\resume_mechanics_training.py --run `"$Run`" --device 0 --batch $Batch >> `"$log`" 2>&1"
"[$(Get-Date -Format s)] training exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
$best = Join-Path $root "$Run\run\fine_tune\weights\best.pt"
if (Test-Path $best) {
    $env:PYTHONPATH = $root
    cmd /c "`"$Python`" -m backend.tools.mechanics.synth.eval_real --weights `"$best`" --data `"$root\data\real_pool\mechanics_cvat60`" --out `"$root\.cache\mech-eval-real\v2-synthetic`" >> `"$log`" 2>&1"
    "[$(Get-Date -Format s)] 60-image test done: .cache\mech-eval-real\v2-synthetic\REPORT.md" | Out-File -Append -Encoding utf8 $log
}
