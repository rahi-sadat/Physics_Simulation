# Download and unpack the datasets that are not in git (training and evaluation only;
# the app itself runs without them). Needs the GitHub CLI signed in: gh auth login
#   powershell -ExecutionPolicy Bypass -File .\tools\fetch_datasets.ps1
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw 'Install the GitHub CLI (winget install GitHub.cli), run "gh auth login", then rerun.'
}
$spec = Get-Content -Raw -LiteralPath 'tools\datasets.json' | ConvertFrom-Json
New-Item -ItemType Directory -Force -Path 'dist-data' | Out-Null
& gh release download $spec.release --dir 'dist-data' --skip-existing
if ($LASTEXITCODE -ne 0) { throw "Could not download release $($spec.release)." }
foreach ($item in $spec.archives) {
    $archive = Join-Path 'dist-data' $item.file
    if ($item.copy) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $item.copy) | Out-Null
        Copy-Item -LiteralPath $archive -Destination $item.copy -Force
    } else {
        New-Item -ItemType Directory -Force -Path $item.unpack_to | Out-Null
        Expand-Archive -LiteralPath $archive -DestinationPath $item.unpack_to -Force
    }
    Write-Host "ready: $($item.file)"
}
