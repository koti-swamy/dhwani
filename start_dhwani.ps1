# Dhwani — One-Click Local Server Launcher (keeps WSL Ollama alive)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "backend")

# Only if Ollama is installed in WSL's Ubuntu: keep it reachable without idle disconnects
$wslKeepAlive = if (Get-Command wsl.exe -ErrorAction SilentlyContinue) { Start-Process -FilePath "wsl.exe" -ArgumentList '-d Ubuntu -- bash -lc "command -v ollama >/dev/null && exec sleep infinity"' -WindowStyle Hidden -PassThru }

$lanIp = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias "Wi-Fi*","Ethernet*" -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1 -ExpandProperty IPAddress)
if (-not $lanIp) { $lanIp = "localhost" }

Write-Host ""
Write-Host "  =============================================" -ForegroundColor DarkYellow
Write-Host "    Dhwani — Local Music Realm" -ForegroundColor Yellow
Write-Host "    Laptop:       http://localhost:8000" -ForegroundColor Cyan
Write-Host "    Phone/Tablet: http://${lanIp}:8000" -ForegroundColor Green
Write-Host "  =============================================" -ForegroundColor DarkYellow
Write-Host ""

try {
    python serve.py main:app --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 3
} finally {
    if ($wslKeepAlive -and -not $wslKeepAlive.HasExited) {
        Stop-Process -Id $wslKeepAlive.Id -Force -ErrorAction SilentlyContinue
    }
}
