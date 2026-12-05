# Optional: SAM 2 segmentation for the optics view (cleaner "the print itself moves").
# Without it everything still works; optics falls back to classical segmentation.
#
#   powershell -ExecutionPolicy Bypass -File .\tools\setup_sam.ps1          # NVIDIA GPU (CUDA)
#   powershell -ExecutionPolicy Bypass -File .\tools\setup_sam.ps1 -Cpu     # no GPU (slower)
#
# Creates .venv-sam beside the project. The server finds it on its own; the
# checkpoint is already in models/sam2/ (Git LFS).
param([switch]$Cpu)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "SAM setup failed: $Program $Arguments" }
}

if (-not (Test-Path -LiteralPath '.venv-sam\Scripts\python.exe')) {
    Invoke-Checked 'py' @('-3.12', '-m', 'venv', '.venv-sam')
}
$python = Join-Path (Get-Location) '.venv-sam\Scripts\python.exe'
Invoke-Checked $python @('-m', 'pip', 'install', '--upgrade', 'pip')
$index = if ($Cpu) { 'https://download.pytorch.org/whl/cpu' } else { 'https://download.pytorch.org/whl/cu128' }
Invoke-Checked $python @('-m', 'pip', 'install', 'torch', 'torchvision', '--index-url', $index)
Invoke-Checked $python @('-m', 'pip', 'install', 'opencv-python-headless', 'numpy')
# The optional CUDA extension is skipped; SAM 2 runs without it.
$env:SAM2_BUILD_CUDA = '0'
Invoke-Checked $python @('-m', 'pip', 'install', 'git+https://github.com/facebookresearch/sam2.git')
# Single quotes inside: Windows PowerShell 5.1 strips double quotes from native arguments.
Invoke-Checked $python @('-c', 'import torch, sam2; print(''SAM 2 ready on'', ''cuda'' if torch.cuda.is_available() else ''cpu'')')
Write-Host 'Done. Restart run.ps1; /api/optics/health should report "SAM 2.1 on cuda" (or cpu).'
