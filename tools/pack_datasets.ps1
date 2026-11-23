# Owner only: pack the large datasets (kept out of git) into archives for a GitHub Release.
#   powershell -ExecutionPolicy Bypass -File .\tools\pack_datasets.ps1
# Then upload dist-data\*.zip to the release named in tools\datasets.json, e.g.
#   gh release create data-2026-11-23 dist-data\*.zip --title "Datasets 2026-11-23" --notes "Training and evaluation data"
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$spec = Get-Content -Raw -LiteralPath 'tools\datasets.json' | ConvertFrom-Json
New-Item -ItemType Directory -Force -Path 'dist-data' | Out-Null
foreach ($item in $spec.archives) {
    $out = Join-Path 'dist-data' $item.file
    if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force }
    if ($item.copy) {
        Copy-Item -LiteralPath $item.copy -Destination $out
    } else {
        Compress-Archive -Path $item.source -DestinationPath $out -CompressionLevel Optimal
    }
    $size = [math]::Round((Get-Item -LiteralPath $out).Length / 1MB, 1)
    Write-Host "$out  $size MB"
}
