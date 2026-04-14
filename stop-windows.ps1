$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location $PSScriptRoot

Write-Host "===================================="
Write-Host "Stop SuperBizAgent Services (PowerShell)"
Write-Host "===================================="
Write-Host ""

# Stop Python related processes by command-line matching
$targets = @(
    "app.main:app",
    "mcp_servers/cls_server.py",
    "mcp_servers/monitor_server.py"
)

Write-Host "[1/2] Stopping application processes..."
$procs = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match "python|python.exe" -and $null -ne $_.CommandLine
}

$killed = 0
foreach ($p in $procs) {
    foreach ($t in $targets) {
        if ($p.CommandLine -like "*$t*") {
            try {
                Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop
                Write-Host "[OK] Stopped PID=$($p.ProcessId) ($t)"
                $killed++
            } catch {
                Write-Host "[WARN] Failed to stop PID=$($p.ProcessId): $($_.Exception.Message)"
            }
            break
        }
    }
}

if ($killed -eq 0) {
    Write-Host "[INFO] No matching application process found"
}
Write-Host ""

# Stop Milvus containers
Write-Host "[2/2] Stopping Milvus containers..."
try {
    $milvusRunning = (docker ps --format "{{.Names}}") -match "milvus"
    if ($milvusRunning) {
        docker compose -f vector-database.yml down | Out-Host
        Write-Host "[OK] Milvus containers stopped"
    } else {
        Write-Host "[INFO] Milvus container is not running"
    }
} catch {
    Write-Host "[WARN] Docker command failed: $($_.Exception.Message)"
}

Write-Host ""
Write-Host "===================================="
Write-Host "Done"
Write-Host "===================================="
