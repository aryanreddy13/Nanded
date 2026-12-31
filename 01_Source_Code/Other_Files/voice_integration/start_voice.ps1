# Start the Sarvam voice integration API on 127.0.0.1:8001.
# Usage: powershell -File voice_integration/start_voice.ps1 [-Port 8001]
param([int]$Port = 8001)
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".superpowers/voice-$Port.pid"
if (Test-Path $pidFile) { & (Join-Path $PSScriptRoot "stop_voice.ps1") -Port $Port }
New-Item -ItemType Directory -Force (Join-Path $root ".superpowers") | Out-Null
$log = Join-Path $root ".superpowers/voice-$Port.log"
$uvicorn = Join-Path $root "backend/.venv/Scripts/uvicorn.exe"
if (-not (Test-Path $uvicorn)) { throw "missing $uvicorn" }
$p = Start-Process -FilePath $uvicorn `
    -ArgumentList "voice_integration.main:app", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $root `
    -RedirectStandardOutput $log -RedirectStandardError "$log.err" -WindowStyle Hidden -PassThru
Set-Content -Path $pidFile -Value $p.Id -Encoding ascii
"started voice integration PID $($p.Id) on http://127.0.0.1:$Port; log $log"
