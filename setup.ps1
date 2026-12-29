# Sets up and starts Dhwani with Docker Desktop on Windows. Run it again at any time.
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1            asks before it uses the graphics card
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Gpu       uses the NVIDIA graphics card
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -NoGpu     doesn't
param([switch]$Gpu, [switch]$NoGpu)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$gpuFiles = "docker-compose.yml,docker-compose.gpu.yml"
$envFile = Join-Path $PSScriptRoot ".env"

function Stop-Setup([string]$Text, [string[]]$More = @()) {
    Write-Host "`nStopped: $Text" -ForegroundColor Yellow
    $More | ForEach-Object { Write-Host "  $_" }
    exit 1
}
function Test-Quiet([string]$Command) { cmd /c "$Command >nul 2>&1"; return $LASTEXITCODE -eq 0 }
function Read-Answer([string]$Question) {
    if ([Console]::IsInputRedirected) { return $false }  # nobody to answer means no
    return (Read-Host "$Question [y/N]") -match "^[Yy]"
}

# --- .env, without the mark that Windows PowerShell puts at the start of a file ---
function Read-Lines { if (Test-Path $envFile) { return @([IO.File]::ReadAllLines($envFile)) }; return @() }
function Get-Setting([string]$Name) {
    $line = Read-Lines | Where-Object { $_ -like "$Name=*" } | Select-Object -Last 1
    if ($line) { return $line.Substring($Name.Length + 1).Trim().Trim('"', "'") }
    return ""
}
function Remove-Setting([string]$Name) { [IO.File]::WriteAllLines($envFile, [string[]]@(Read-Lines | Where-Object { $_ -notlike "$Name=*" })) }
function Set-Setting([string]$Name, [string]$Value) { Remove-Setting $Name; [IO.File]::AppendAllText($envFile, "$Name=$Value`r`n") }

# --- Docker ---
if ($Gpu -and $NoGpu) { Stop-Setup "Choose -Gpu or -NoGpu, not both." }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    if ((Get-Command wsl.exe -ErrorAction SilentlyContinue) -and (Test-Quiet 'wsl.exe -e sh -c "command -v docker"')) {
        $drive = $PSScriptRoot.Substring(0, 1).ToLower()
        $folder = "/mnt/$drive" + $PSScriptRoot.Substring(2).Replace("\", "/")
        Stop-Setup "Docker is not in Windows, but it is inside WSL. Use it there:" @("wsl", "cd '$folder'", "bash setup.sh")
    }
    Stop-Setup "Docker is not installed. Install it, open Docker Desktop, then run this script in a new window:" @("winget install -e --id Docker.DockerDesktop")
}
if (-not (Test-Quiet "docker info")) { Stop-Setup "Docker is not running. Open Docker Desktop, wait until it is running, then run this script again." }
if (-not (Test-Quiet "docker compose version")) { Stop-Setup "Docker Compose is missing. Update Docker Desktop, then run this script again." }

if (-not (Test-Path $envFile)) { Copy-Item .env.example .env; Write-Host "Made .env for your settings" }

# --- Graphics card: Docker Desktop can use it without more software ---
$card = ""
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $card = [string](cmd /c "nvidia-smi --query-gpu=name --format=csv,noheader 2>nul" | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0) { $card = "" }
}
$before = (Get-Setting "COMPOSE_FILE") -like "*docker-compose.gpu.yml*"
$useGpu = $false
if ($Gpu) {
    if (-not $card) { Stop-Setup "No NVIDIA graphics card was found. Update its driver, or use -NoGpu." }
    $useGpu = $true
} elseif ($card -and -not $NoGpu) {
    if ($before) {
        $useGpu = $true
        Write-Host "Using your $card, as before (-NoGpu turns it off)"
    } else {
        Write-Host "`nFound: $card. With it, voice commands are faster and lyrics better,"
        Write-Host "but Dhwani is then built on this computer, which takes several GB and a while."
        $useGpu = Read-Answer "Use the graphics card?"
    }
}
if ($useGpu) {
    Set-Setting "COMPOSE_PATH_SEPARATOR" ","
    Set-Setting "COMPOSE_FILE" $gpuFiles
} elseif ($before) {
    Remove-Setting "COMPOSE_PATH_SEPARATOR"
    Remove-Setting "COMPOSE_FILE"
}

# --- Ports: another program may have them ---
$busy = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty LocalPort -Unique)
function Select-Port([string]$Name, [int]$Usual, [int]$Taken) {
    $first = Get-Setting $Name
    $first = if ($first) { [int]$first } else { $Usual }
    $port = $first
    while ($busy -contains $port -or $port -eq $Taken) { $port++ }
    if ($port -ne $first) {
        Write-Host "Port $first is in use, so Dhwani takes $port"
        Set-Setting $Name $port
    }
    return $port
}
if (cmd /c "docker compose ps -q 2>nul") {  # Dhwani runs already: the ports are its own
    $http = Get-Setting "DHWANI_HTTP_PORT"
    if (-not $http) { $http = 8000 }
} else {
    $http = Select-Port "DHWANI_HTTP_PORT" 8000 0
    $null = Select-Port "DHWANI_HTTPS_PORT" 8443 $http
}

# --- Songs ---
$songs = Get-Setting "DHWANI_SONGS"
if (-not $songs) { $songs = "./songs" }
if ($songs -eq "./songs") { $null = New-Item -ItemType Directory -Force songs }
if (-not (Test-Path -LiteralPath $songs -PathType Container)) { Stop-Setup "The music folder in .env doesn't exist: DHWANI_SONGS=$songs" }
$music = Get-ChildItem -LiteralPath $songs -Recurse -File | Where-Object { $_.Extension -in ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav" } | Select-Object -First 1
if (-not $music) {
    Write-Host "`nThere is no music yet in $((Resolve-Path -LiteralPath $songs).Path)"
    if (-not [Console]::IsInputRedirected) { $null = Read-Host "Copy some there now if you like, then press Enter" }
}

# --- Start ---
Write-Host "`nStarting Dhwani. The first time takes a few minutes."
if ($useGpu) { cmd /c "docker compose up -d --build" } else { cmd /c "docker compose up -d" }
if ($LASTEXITCODE -ne 0) { Stop-Setup "Docker could not start Dhwani. The reason is above." }
foreach ($try in 1..90) {
    try {
        $null = Invoke-WebRequest "http://localhost:$http/api/health" -UseBasicParsing -TimeoutSec 5
        $ready = $true
    } catch {
        $ready = $null -ne $_.Exception.Response  # asking for the password is an answer too
    }
    if ($ready) {
        Write-Host "`nDhwani is ready: http://localhost:$http" -ForegroundColor Green
        Write-Host "For lyrics, choose Add > Fetch details and lyrics."
        exit 0
    }
    Start-Sleep 1
}
Stop-Setup "Dhwani has not answered yet. See what it is doing:" @("docker compose logs --tail 50")
