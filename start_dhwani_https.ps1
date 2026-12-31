# Dhwani — HTTPS Launcher for Laptop, Phone & Tablet (enables Mic + PWA Offline Install)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "backend")

# Only if Ollama is installed in WSL's Ubuntu: keep it reachable without idle disconnects
$wslKeepAlive = if (Get-Command wsl.exe -ErrorAction SilentlyContinue) { Start-Process -FilePath "wsl.exe" -ArgumentList '-d Ubuntu -- bash -lc "command -v ollama >/dev/null && exec sleep infinity"' -WindowStyle Hidden -PassThru }
$lanIp = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias "Wi-Fi*","Ethernet*" -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1 -ExpandProperty IPAddress)
if (-not $lanIp) { $lanIp = "localhost" }

$certFile = Join-Path $PSScriptRoot "certs\dhwani.pem"
$keyFile = Join-Path $PSScriptRoot "certs\dhwani-key.pem"
if (-not ((Test-Path $certFile) -and (Test-Path $keyFile))) {
    Write-Host "  There is no HTTPS certificate yet. See 'Certificate for phones' in docs/without-docker.md." -ForegroundColor Yellow
    exit 1
}
$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 $certFile
$certNames = ($cert.Extensions | Where-Object { $_.Oid.Value -eq "2.5.29.17" } | ForEach-Object { $_.Format($false) }) -join ","
$certCoversIp = $certNames -match ("(^|[=\s])" + [regex]::Escape($lanIp) + "(,|\s|$)")

Write-Host ""
Write-Host "  ============================================================" -ForegroundColor DarkCyan
Write-Host "    Dhwani HTTPS — Local Music Realm" -ForegroundColor Cyan
Write-Host "    Laptop:       https://localhost:8443" -ForegroundColor White
Write-Host "    Phone/Tablet: https://${lanIp}:8443" -ForegroundColor Green
Write-Host "    Trust CA URL: https://${lanIp}:8443/dhwani-ca.crt" -ForegroundColor Yellow
Write-Host "  ============================================================" -ForegroundColor DarkCyan
Write-Host ""

if (-not $certCoversIp) {
    Write-Host "  The certificate does not cover ${lanIp}, so phones will show a warning. To renew it, run:" -ForegroundColor Yellow
    Write-Host "  mkcert -cert-file '$certFile' -key-file '$keyFile' localhost 127.0.0.1 $lanIp" -ForegroundColor Yellow
    Write-Host ""
}

try {
    python serve.py main:app --host 0.0.0.0 --port 8443 --timeout-graceful-shutdown 3 --ssl-certfile $certFile --ssl-keyfile $keyFile
} finally {
    if ($wslKeepAlive -and -not $wslKeepAlive.HasExited) {
        Stop-Process -Id $wslKeepAlive.Id -Force -ErrorAction SilentlyContinue
    }
}
