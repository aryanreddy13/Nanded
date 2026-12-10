# Stop running servers, reset data/video_demo.db for a specific clip, rebuild index, and start backend + frontend.
param(
  [int]$Clip = 1,
  [string]$Domain = "district",
  [int]$BackendPort = 8000,
  [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$DbRel = "data/video_demo.db"
$DbAbs = [System.IO.Path]::GetFullPath((Join-Path $Root $DbRel)) -replace '\\', '/'

# Stop any recorded PIDs or listeners on BackendPort / FrontendPort
$ErrorActionPreference = "Continue"
foreach ($port in @($BackendPort, $FrontendPort)) {
  $pidFile = Join-Path $Root ".superpowers/server-$port.pid"
  if (Test-Path $pidFile) {
    $p = (Get-Content $pidFile -Raw).Trim()
    if ($p) { cmd /c "taskkill /PID $p /T /F >nul 2>nul" }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
  }
  $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
  foreach ($c in $conns) {
    if ($c.OwningProcess -gt 0) { cmd /c "taskkill /PID $($c.OwningProcess) /T /F >nul 2>nul" }
  }
}
$ErrorActionPreference = "Stop"

Write-Host "==> Seeding video dataset ($DbRel) for Clip $Clip..."
$env:DATABASE_URL = "sqlite:///$DbAbs"
$env:DEMO_MODE = "true"
& "$Root\backend\.venv\Scripts\python.exe" "$Root\scripts\seed_video_demo.py" --db $DbAbs --domain $Domain --clip $Clip
& "$Root\backend\.venv\Scripts\python.exe" "$Root\scripts\build_index.py" --domain $Domain

New-Item -ItemType Directory -Force (Join-Path $Root ".superpowers") | Out-Null
$beLog = Join-Path $Root ".superpowers/server-$BackendPort.log"
$feLog = Join-Path $Root ".superpowers/frontend-$FrontendPort.log"

Write-Host "==> Starting backend (:$BackendPort) and frontend (:$FrontendPort)..."
$backendProc = Start-Process -FilePath "$Root\backend\.venv\Scripts\uvicorn.exe" `
  -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort" `
  -WorkingDirectory "$Root\backend" `
  -RedirectStandardOutput $beLog -RedirectStandardError "$beLog.err" `
  -WindowStyle Hidden -PassThru
Set-Content -Path (Join-Path $Root ".superpowers/server-$BackendPort.pid") -Value $backendProc.Id -Encoding ascii

$env:VITE_API_BASE = "http://127.0.0.1:$BackendPort"
$frontendProc = Start-Process -FilePath "npm.cmd" `
  -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "$FrontendPort" `
  -WorkingDirectory "$Root\frontend" `
  -RedirectStandardOutput $feLog -RedirectStandardError "$feLog.err" `
  -WindowStyle Hidden -PassThru
Set-Content -Path (Join-Path $Root ".superpowers/server-$FrontendPort.pid") -Value $frontendProc.Id -Encoding ascii

# Wait up to 30s for /health
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 1
  try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/health" -TimeoutSec 2
    if ($h.status -eq "ok") { $ok = $true; break }
  } catch {}
}
if (-not $ok) { throw "Backend failed to pass /health; check $beLog.err" }
Write-Host "Ready: backend PID $($backendProc.Id) (http://127.0.0.1:$BackendPort), frontend PID $($frontendProc.Id) (http://127.0.0.1:$FrontendPort)"
