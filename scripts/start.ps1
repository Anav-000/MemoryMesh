<#
.SYNOPSIS
    Safe local startup script for MemoryMesh (127.0.0.1 only, single backend worker).
#>
[CmdletBinding()]
param(
    [string]$ModelCacheDir = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$ViteBin = Join-Path $FrontendDir "node_modules\.bin\vite.cmd"

if (-not (Test-Path $VenvPython)) {
    throw "Missing backend\.venv. Run .\scripts\setup.ps1 first."
}
if (-not (Test-Path $ViteBin)) {
    throw "Missing frontend\node_modules. Run .\scripts\setup.ps1 first."
}

$backendPortInUse = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($backendPortInUse) {
    throw "Port 127.0.0.1:8000 is already in use. Stop existing backend process before starting to avoid duplicate workers."
}
$frontendPortInUse = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
if ($frontendPortInUse) {
    throw "Port 127.0.0.1:5173 is already in use. Stop existing frontend process before starting."
}

$cacheSetup = if ($ModelCacheDir) { "`$env:MODEL_CACHE_DIR='$ModelCacheDir'; " } else { "" }

Write-Host "[MemoryMesh] Launching single-worker backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$backendProc = Start-Process -FilePath "powershell.exe" -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$BackendDir'; ${cacheSetup}& '$VenvPython' -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
) -PassThru

Write-Host "[MemoryMesh] Launching Vite console on http://127.0.0.1:5173 ..." -ForegroundColor Cyan
$frontendProc = Start-Process -FilePath "powershell.exe" -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$FrontendDir'; & '$ViteBin' --host 127.0.0.1 --port 5173"
) -PassThru

Write-Host ""
Write-Host "MemoryMesh started (PIDs: backend=$($backendProc.Id), frontend=$($frontendProc.Id))." -ForegroundColor Green
Write-Host "Open browser: http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "Note: First AI inference warms MiniLM + DeBERTa (~25s on CPU)." -ForegroundColor Yellow
