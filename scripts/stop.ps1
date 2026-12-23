$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
Write-Host "Stopping Akshara Work Intelligence Docker services (preserving volumes)..." -ForegroundColor Cyan
docker compose down
