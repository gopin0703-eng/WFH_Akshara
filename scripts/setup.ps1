$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Write-Host "=== Akshara Work Intelligence Setup ===" -ForegroundColor Cyan

# Check prerequisites
python --version
node --version
npm.cmd --version
docker --version

# Backend venv
Set-Location "$Root\backend"
if (!(Test-Path ".venv")) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Frontend deps
Set-Location "$Root\frontend"
npm.cmd install

# Desktop agent deps & Electron binary verification
Set-Location "$Root\desktop-agent"
npm.cmd install --foreground-scripts
if (!(Test-Path "node_modules\electron\dist\electron.exe")) {
    Write-Host "Electron binary missing; checking official Electron cache..." -ForegroundColor Yellow
    $cacheDir = "$env:LOCALAPPDATA\electron\Cache"
    $zip = Get-ChildItem -Path $cacheDir -Filter "electron-v*-win32-x64.zip" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($zip) {
        & "$Root\backend\.venv\Scripts\python.exe" -c "import zipfile; z=zipfile.ZipFile(r'$($zip.FullName)'); z.extractall(r'node_modules\electron\dist')"
        Set-Content -NoNewline -Path "node_modules\electron\path.txt" -Value "electron.exe"
    }
}
if (Test-Path "node_modules\electron\dist\electron.exe") {
    Write-Host "Electron binary verified." -ForegroundColor Green
} else {
    Write-Warning "Electron binary still missing; check network or npm install scripts."
}
Set-Location $Root
