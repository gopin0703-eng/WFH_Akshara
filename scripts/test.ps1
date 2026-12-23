$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "=== Running Backend Pytest ===" -ForegroundColor Cyan
Set-Location "$Root\backend"
Remove-Item -Force test.db,sandbox.db -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m pytest -v
if ($LASTEXITCODE -ne 0) { throw "Backend pytest failed" }
Remove-Item -Force test.db,sandbox.db -ErrorAction SilentlyContinue

Write-Host "=== Running Frontend Build & Vitest ===" -ForegroundColor Cyan
Set-Location "$Root\frontend"
npm.cmd run build
if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
npm.cmd test
if ($LASTEXITCODE -ne 0) { throw "Frontend Vitest failed" }

Write-Host "=== Running Electron Smoke Tests ===" -ForegroundColor Cyan
Set-Location "$Root\desktop-agent"
$env:ELECTRON_RUN_AS_NODE = ""
npm.cmd test
if ($LASTEXITCODE -ne 0) { throw "Electron smoke tests failed" }

Set-Location $Root
Write-Host "ALL TEST SUITES PASSED" -ForegroundColor Green
