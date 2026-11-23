param([switch]$Lan)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$circuitPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$physimuInputs = @('setup.ps1', 'requirements.txt', 'requirements-windows.lock', 'pyproject.toml', 'frontend/package.json', 'frontend/package-lock.json')
$physimuFingerprint = ($physimuInputs | ForEach-Object { (Get-FileHash -Algorithm SHA256 -LiteralPath $_).Hash }) -join ':'
$physimuMarker = Join-Path $PSScriptRoot '.venv/physimu-setup.complete'
$physimuNeedsSetup = -not (Test-Path -LiteralPath $circuitPython) -or -not (Test-Path -LiteralPath $physimuMarker) -or -not (Test-Path -LiteralPath 'frontend/dist/index.html') -or -not (Test-Path -LiteralPath 'frontend/node_modules/.package-lock.json')
if (-not $physimuNeedsSetup) {
    $physimuNeedsSetup = (Get-Content -LiteralPath $physimuMarker -Raw).Trim() -ne $physimuFingerprint
}
if ($physimuNeedsSetup) {
    Write-Host 'Preparing this computer for the first run (internet required)...'
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'setup.ps1')
    if ($LASTEXITCODE -ne 0) { throw 'Setup failed. Fix the error above and rerun run.ps1.' }
}
Write-Host 'Open http://127.0.0.1:8000. Keep this terminal open while using Living Physics.'
if ($Lan) {
    Write-Host 'Phone camera enabled: phones on this Wi-Fi can reach only the photo upload page.'
    & $circuitPython manage.py serve --lan
} else {
    & $circuitPython manage.py serve
}
exit $LASTEXITCODE
