# Stop the Sarvam voice integration API started by start_voice.ps1.
param([int]$Port = 8001)
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".superpowers/voice-$Port.pid"
if (Test-Path $pidFile) {
    $id = Get-Content $pidFile
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    "stopped voice integration PID $id on port $Port"
} else {
    "no PID file for voice integration on port $Port"
}
