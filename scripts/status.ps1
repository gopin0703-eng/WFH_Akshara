$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
docker compose ps
try { Invoke-RestMethod -Uri "http://localhost:8001/health" -TimeoutSec 3 | ConvertTo-Json } catch { Write-Warning "API unreachable" }
