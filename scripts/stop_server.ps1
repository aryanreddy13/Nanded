# Stop the API started by start_server.ps1 on a port: kills the recorded PID and its children (uvicorn).
# Usage: powershell -File scripts/stop_server.ps1 [-Port 8000]
param([int]$Port = 8000)
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".superpowers/server-$Port.pid"
if (-not (Test-Path $pidFile)) { "no PID file for port $Port"; exit 0 }
$serverPid = (Get-Content $pidFile -Raw).Trim()
taskkill /PID $serverPid /T /F 2>&1 | Out-String
Remove-Item $pidFile -Force
"stopped server on port $Port (PID $serverPid)"
