# Start the API on a port with a given database; records the PID in .superpowers/server-<port>.pid.
# Usage: powershell -File scripts/start_server.ps1 [-Port 8000] [-Db data/demo_live.db]
# -Db may be relative (resolved against the repo root) or absolute; it is passed to the app as an absolute
# sqlite URL so every entry point uses the same file whatever the working directory.
param([int]$Port = 8000, [string]$Db = "data/demo_live.db")
$root = Split-Path -Parent $PSScriptRoot
if (-not [System.IO.Path]::IsPathRooted($Db)) { $Db = Join-Path $root $Db }
$Db = [System.IO.Path]::GetFullPath($Db) -replace '\\', '/'
New-Item -ItemType Directory -Force (Split-Path -Parent $Db) | Out-Null
$pidFile = Join-Path $root ".superpowers/server-$Port.pid"
if (Test-Path $pidFile) { & (Join-Path $PSScriptRoot "stop_server.ps1") -Port $Port }
New-Item -ItemType Directory -Force (Join-Path $root ".superpowers") | Out-Null
$env:DATABASE_URL = "sqlite:///$Db"
$log = Join-Path $root ".superpowers/server-$Port.log"
$uvicorn = Join-Path $root "backend/.venv/Scripts/uvicorn.exe"
if (-not (Test-Path $uvicorn)) { throw "missing $uvicorn; create the venv first (see CLAUDE.md Commands)" }
$p = Start-Process -FilePath $uvicorn `
    -ArgumentList "app.main:app", "--port", "$Port" -WorkingDirectory (Join-Path $root "backend") `
    -RedirectStandardOutput $log -RedirectStandardError "$log.err" -WindowStyle Hidden -PassThru
Set-Content -Path $pidFile -Value $p.Id -Encoding ascii
"started PID $($p.Id) on port $Port (db $Db); log $log"
