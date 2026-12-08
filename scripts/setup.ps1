<#
.SYNOPSIS
    Non-destructive setup helper for MemoryMesh (Windows PowerShell).
.DESCRIPTION
    Checks Python >= 3.12 and Node/npm prerequisites, creates backend\.venv if absent,
    installs CPU-only PyTorch and backend requirements, verifies local AI model cache,
    applies Alembic migrations (never deletes existing databases), and installs frontend
    dependencies via npm ci.
#>
[CmdletBinding()]
param(
    [string]$ModelCacheDir = "",
    [switch]$SeedDemo
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

Write-Host "[MemoryMesh Setup] Repository root: $RepoRoot" -ForegroundColor Cyan

# 1. Verify prerequisites
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pyCmd) {
    throw "Python 3.12+ is required on PATH. Install Python 3.12 and retry."
}
$pyVer = (& python --version 2>&1) -join ""
if ($pyVer -notmatch "Python 3\.(1[2-9]|[2-9]\d)") {
    throw "Unsupported Python version '$pyVer'. Python 3.12+ is required."
}

$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if (-not $npmCmd) {
    throw "Node.js and npm are required on PATH. Install Node 18+ and retry."
}
Write-Host "[Prerequisites OK] $pyVer | npm $(& npm --version)" -ForegroundColor Green

# 2. Create backend virtual environment if absent
if (-not (Test-Path $VenvPython)) {
    Write-Host "[Backend] Creating virtual environment in backend\.venv..."
    & python -m venv (Join-Path $BackendDir ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Failed to create Python virtual environment." }
}

# 3. Install CPU-only PyTorch first, then backend dependencies
$hasCpuTorch = $false
try {
    $torchCheck = (& $VenvPython -c "import torch; print(torch.__version__)" 2>$null)
    if ($LASTEXITCODE -eq 0 -and $torchCheck -match "\+cpu") {
        $hasCpuTorch = $true
        Write-Host "[Backend] CPU PyTorch already installed: $torchCheck"
    }
} catch {
    $hasCpuTorch = $false
}

if (-not $hasCpuTorch) {
    Write-Host "[Backend] Installing CPU-only PyTorch from PyTorch CPU wheel index..."
    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
    & $VenvPython -m pip install torch --index-url https://download.pytorch.org/whl/cpu
    if ($LASTEXITCODE -ne 0) { throw "CPU PyTorch installation failed." }
}

Write-Host "[Backend] Installing backend requirements..."
& $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Backend pip install failed." }

& $VenvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw "pip check reported dependency inconsistencies." }

# 4. Run Alembic migrations and prepare/verify local model cache
Push-Location $BackendDir
try {
    if ($ModelCacheDir) {
        $env:MODEL_CACHE_DIR = $ModelCacheDir
        Write-Host "[Models] Using configured MODEL_CACHE_DIR=$ModelCacheDir"
    }

    Write-Host "[Database] Running Alembic upgrade head (non-destructive)..."
    & $VenvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed." }

    Write-Host "[Models] Preparing and verifying local MiniLM + DeBERTa models..."
    & $VenvPython -m scripts.prepare_models
    if ($LASTEXITCODE -ne 0) {
        throw "Model preparation failed. Check network access on first run or pass -ModelCacheDir to an existing cache."
    }

    if ($SeedDemo) {
        Write-Host "[Seed] Initializing optional synthetic demo records..."
        & $VenvPython -m scripts.seed_demo
        if ($LASTEXITCODE -ne 0) { throw "seed_demo failed." }
        & $VenvPython -m scripts.backfill_embeddings
        if ($LASTEXITCODE -ne 0) { throw "backfill_embeddings failed." }
    }
}
finally {
    Pop-Location
}

# 5. Install frontend dependencies deterministically
Push-Location $FrontendDir
try {
    Write-Host "[Frontend] Running npm ci..."
    & npm ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed in frontend." }
}
finally {
    Pop-Location
}

Write-Host "[MemoryMesh Setup Complete] Start with .\scripts\start.ps1" -ForegroundColor Green
