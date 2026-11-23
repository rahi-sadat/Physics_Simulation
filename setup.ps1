# Run from PowerShell: powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Setup failed: $Program $Arguments" }
}

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw 'Install Python 3.12 (including its Windows py launcher), then rerun setup.'
}
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js 22.12 or newer, then reopen PowerShell and rerun setup.'
}
Invoke-Checked 'py' @('-3.12', '--version')
Invoke-Checked 'node' @('-e', 'const [major, minor] = process.versions.node.split(''.'').map(Number); if (major < 22 || (major === 22 && minor < 12)) { console.error(''Node.js 22.12 or newer is required''); process.exit(1); }')

# PyTorch includes deeply nested license files. Report an unsuitable checkout
# location before installing anything; a short clone path needs no OS changes.
$physimuVenvPath = Join-Path $PSScriptRoot '.venv'
if ($physimuVenvPath.Length -gt 70) {
    $physimuLongPaths = Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -ErrorAction SilentlyContinue
    if ($physimuLongPaths.LongPathsEnabled -ne 1) {
        throw 'This checkout path is too long for PyTorch on this Windows configuration. Clone in a shorter location such as $env:USERPROFILE\physimu, then rerun run.ps1. No Windows settings change is needed.'
    }
}

# Git for Windows includes Git LFS. Hydrate pointers if cloning skipped the download.
if (Test-Path -LiteralPath '.git') {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw 'Install Git for Windows with Git LFS enabled, then rerun setup.'
    }
    Invoke-Checked 'git' @('lfs', 'install', '--local')
    Invoke-Checked 'git' @('lfs', 'pull')
}
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    Invoke-Checked 'py' @('-3.12', '-m', 'venv', '.venv')
}
$circuitPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
Invoke-Checked $circuitPython @('manage.py', 'doctor')
Invoke-Checked $circuitPython @('-m', 'pip', 'install', '-c', 'requirements-windows.lock', '-e', '.')
Invoke-Checked $circuitPython @('-m', 'pip', 'check')
Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
try {
    Invoke-Checked 'npm.cmd' @('ci')
    Invoke-Checked 'npm.cmd' @('run', 'build')
} finally {
    Pop-Location
}
$physimuInputs = @('setup.ps1', 'requirements.txt', 'requirements-windows.lock', 'pyproject.toml', 'frontend/package.json', 'frontend/package-lock.json')
$physimuFingerprint = ($physimuInputs | ForEach-Object { (Get-FileHash -Algorithm SHA256 -LiteralPath $_).Hash }) -join ':'
Set-Content -LiteralPath '.venv/physimu-setup.complete' -Value $physimuFingerprint -Encoding ASCII
Write-Host 'Setup complete. Bundled models verified, dependencies installed, frontend built.'
Write-Host 'Run: powershell -ExecutionPolicy Bypass -File .\run.ps1'
