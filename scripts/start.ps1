$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Starting Akshara Work Intelligence Docker stack..." -ForegroundColor Cyan
docker compose up --build -d

Write-Host "Waiting for API readiness at http://localhost:8001/ready ..." -ForegroundColor Yellow
for ($i = 0; $i -lt 30; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri "http://localhost:8001/ready" -TimeoutSec 3
        if ($resp.status -eq "ready") {
            Write-Host "Backend ready! Swagger: http://localhost:8001/docs | Frontend: http://127.0.0.1:5174" -ForegroundColor Green
            Write-Host "To launch Electron desktop agent: cd desktop-agent; `$env:ELECTRON_RUN_AS_NODE=''; npm.cmd start" -ForegroundColor Cyan
            exit 0
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}
Write-Error "Backend did not become ready in time. Check 'docker compose logs api'."
