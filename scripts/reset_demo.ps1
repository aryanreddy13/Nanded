# Reset demo database, re-seed, rebuild index, and start backend (:8000) + frontend (:5173).
param(
  [ValidateSet("district", "college")]
  [string]$Domain = "district",
  [int]$BackendPort = 8000
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "==> Resetting DB & seeding domain '$Domain'..."
if (Test-Path "$Root\nyaya.db") { Remove-Item -Force "$Root\nyaya.db" }
& "$Root\backend\.venv\Scripts\python.exe" "$Root\scripts\seed.py" --domain $Domain --reset
& "$Root\backend\.venv\Scripts\python.exe" "$Root\scripts\build_index.py" --domain $Domain

if (-not $env:OFFICER_PASSWORD) { $env:OFFICER_PASSWORD = [guid]::NewGuid().ToString("N").Substring(0, 12) }
Push-Location "$Root\backend"
& "$Root\backend\.venv\Scripts\python.exe" -m app.set_password --all
Pop-Location
Write-Host "Officer login: D001-O1 (district) or D101-O1 (college), password: $env:OFFICER_PASSWORD"

Write-Host "==> Starting backend on :$BackendPort and frontend on :5173..."
$backendProc = Start-Process -FilePath "$Root\backend\.venv\Scripts\uvicorn.exe" `
  -ArgumentList "app.main:app", "--app-dir", "$Root\backend", "--host", "127.0.0.1", "--port", "$BackendPort" `
  -PassThru
$frontendProc = Start-Process -FilePath "npm.cmd" `
  -ArgumentList "run", "dev" `
  -WorkingDirectory "$Root\frontend" `
  -PassThru

Write-Host "Backend PID: $($backendProc.Id) (http://localhost:$BackendPort)"
Write-Host "Frontend PID: $($frontendProc.Id) (http://localhost:5173)"
Write-Host "Stop with: taskkill /PID $($backendProc.Id) /T /F; taskkill /PID $($frontendProc.Id) /T /F"
