$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location $PSScriptRoot

Write-Host "===================================="
Write-Host "Start SuperBizAgent Services (PowerShell)"
Write-Host "===================================="
Write-Host ""

# 1) Check uv
Write-Host "[1/7] Checking package manager..."
$hasUv = $null -ne (Get-Command uv -ErrorAction SilentlyContinue)
if ($hasUv) {
    Write-Host "[OK] uv detected"
} else {
    Write-Host "[INFO] uv not found, fallback to pip"
}
Write-Host ""

# 2) Python version file
Write-Host "[2/7] Checking Python version config..."
if (-not (Test-Path ".python-version")) {
    "3.13" | Out-File -FilePath ".python-version" -Encoding ascii
    Write-Host "[INFO] created .python-version = 3.13"
}
Write-Host "[OK] Python version config ready"
Write-Host ""

# 3) Create/sync venv
Write-Host "[3/7] Preparing virtual environment..."
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (Test-Path $venvPython) {
    Write-Host "[INFO] existing venv detected"
    if ($hasUv) {
        try {
            uv sync
            Write-Host "[OK] uv sync finished"
        } catch {
            Write-Host "[WARN] uv sync failed, fallback to pip install -e ."
            & $venvPython -m pip install -e . | Out-Host
        }
    } else {
        & $venvPython -m pip install -e . | Out-Host
    }
} else {
    Write-Host "[INFO] no venv found, creating..."
    if ($hasUv) {
        try {
            uv sync
            Write-Host "[OK] uv created environment and installed deps"
        } catch {
            Write-Host "[WARN] uv sync failed, fallback to python -m venv"
            python -m venv .venv
            & $venvPython -m pip install --upgrade pip | Out-Host
            & $venvPython -m pip install -e . | Out-Host
        }
    } else {
        python -m venv .venv
        & $venvPython -m pip install --upgrade pip | Out-Host
        & $venvPython -m pip install -e . | Out-Host
    }
}

if (-not (Test-Path $venvPython)) {
    throw "venv creation failed: $venvPython not found"
}
Write-Host "[OK] virtual environment ready"
Write-Host ""

# 4) Start Milvus
Write-Host "[4/7] Starting Milvus..."
$milvusRunning = (docker ps --format "{{.Names}}") -match "milvus-standalone"
if (-not $milvusRunning) {
    docker compose -f vector-database.yml up -d | Out-Host
    Start-Sleep -Seconds 10
}
Write-Host "[OK] Milvus ready"
Write-Host ""

# 5) Start MCP servers
Write-Host "[5/7] Starting MCP servers..."
Start-Process -FilePath $venvPython -ArgumentList "mcp_servers/cls_server.py" -WorkingDirectory $PSScriptRoot -WindowStyle Minimized
Start-Sleep -Seconds 1
Start-Process -FilePath $venvPython -ArgumentList "mcp_servers/monitor_server.py" -WorkingDirectory $PSScriptRoot -WindowStyle Minimized
Start-Sleep -Seconds 1
Write-Host "[OK] MCP servers started (CLS/Monitor)"
Write-Host ""

# 6) Start FastAPI
Write-Host "[6/7] Starting FastAPI..."
Start-Process -FilePath $venvPython -ArgumentList "-m uvicorn app.main:app --host 0.0.0.0 --port 9900" -WorkingDirectory $PSScriptRoot
Start-Sleep -Seconds 12

# 7) Health check
Write-Host "[7/7] Health check..."
try {
    $resp = Invoke-WebRequest -Uri "http://localhost:9900/health" -UseBasicParsing -TimeoutSec 5
    if ($resp.StatusCode -eq 200) {
        Write-Host "[OK] FastAPI is healthy"
    } else {
        Write-Host "[WARN] health check status code: $($resp.StatusCode)"
    }
} catch {
    Write-Host "[WARN] service may still be starting: http://localhost:9900/health"
}

Write-Host ""
Write-Host "===================================="
Write-Host "Startup finished"
Write-Host "===================================="
Write-Host "Web UI: http://localhost:9900"
Write-Host "API Docs: http://localhost:9900/docs"
Write-Host "Stop: .\stop-windows.ps1"
Write-Host "===================================="
