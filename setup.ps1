# Sets up and starts Dhwani with Docker Desktop on Windows. Run it again at any time.
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1            asks before it uses the graphics card
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Gpu       uses the NVIDIA graphics card
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -NoGpu     doesn't
#   ... -File .\setup.ps1 -Answers "gpu=no phone=yes" -Music D:\Music   asks nothing, for coding agents: see docs/agent-setup.md
param([switch]$Gpu, [switch]$NoGpu, [string]$Answers = $env:DHWANI_ANSWERS, [string]$Music = $env:DHWANI_MUSIC)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$gpuFiles = "docker-compose.yml,docker-compose.gpu.yml"
$envFile = Join-Path $PSScriptRoot ".env"
$again = "powershell -ExecutionPolicy Bypass -File .\setup.ps1"
$given = [bool]("$Answers$Music".Trim())  # the answers were given, so nothing is asked
$canAsk = -not $given -and -not [Console]::IsInputRedirected
$answerOf = @{}
foreach ($pair in ($Answers -split "\s+" | Where-Object { $_ })) {
    if ($pair -notmatch "^(docker|gpu|nvidia-toolkit|better-lyrics|phone|firewall|keep-running|start-menu|desktop)=(yes|no)$") {
        Write-Host "This is not an answer that the setup knows: $pair" -ForegroundColor Yellow
        exit 2
    }
    $answerOf[$Matches[1]] = $Matches[2]
}

function Stop-Setup([string]$Text, [string[]]$More = @()) {
    Write-Host "`nStopped: $Text" -ForegroundColor Yellow
    $More | ForEach-Object { Write-Host "  $_" }
    exit 1
}
function Test-Quiet([string]$Command) { cmd /c "$Command >nul 2>&1"; return $LASTEXITCODE -eq 0 }
function Stop-Missing([string]$Add, [string]$Question) {
    Write-Host "`nAn answer is missing. Ask the user, then run this again with $Add`n  $($Question.Trim())" -ForegroundColor Yellow
    exit 3
}
function Read-Answer([string]$Name, [string]$Question) {
    if ($given) {
        if (-not $answerOf[$Name]) { Stop-Missing "$Name=yes or $Name=no in -Answers:" $Question }
        Write-Host "$Question $($answerOf[$Name])"
        return $answerOf[$Name] -eq "yes"
    }
    if (-not $canAsk) { return $false }  # nobody to answer means no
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
function Install-Docker {
    $byHand = @("winget install -e --id Docker.DockerDesktop", "or download it from https://docs.docker.com/desktop/setup/install/windows-install/")
    # When Windows already runs on a hypervisor, the processor reports nothing useful, but virtualization is on
    if (-not (Get-CimInstance Win32_ComputerSystem).HypervisorPresent -and
        (Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled -eq $false) {
        Stop-Setup "Docker needs virtualization, which is turned off on this PC." @(
            "Turn it on in the PC's BIOS or UEFI settings, where it is often called Intel VT-x, AMD-V or SVM.",
            "The PC maker's website shows how. Then run this script again.")
    }
    Write-Host "`nDhwani runs in Docker Desktop, which is not installed. It is free for personal use."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Stop-Setup "Install Docker Desktop, then run this script again in a new window:" @($byHand[1]) }
    if (-not (Read-Answer "docker" "Install it now? Windows asks for permission, and may need a restart.")) {
        Stop-Setup "Docker is needed. Install it, then run this script again in a new window:" $byHand
    }
    cmd /c "winget install -e --id Docker.DockerDesktop"
    # This window still has the PATH from before the installation
    $env:Path = @($env:Path, [Environment]::GetEnvironmentVariable("Path", "Machine"), [Environment]::GetEnvironmentVariable("Path", "User")) -join ";"
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Stop-Setup "Docker was not installed, or Windows must restart first. Restart the PC and run this script again. If that doesn't help, install it yourself:" $byHand
    }
    if (-not (Test-Quiet "wsl.exe --status")) {
        Write-Host "`nDocker also needs the Windows Subsystem for Linux (WSL). Installing it."
        cmd /c "wsl.exe --install --no-distribution"
        Stop-Setup "Restart the PC to finish. Then open PowerShell in this folder and run:" @("cd '$PSScriptRoot'", $again)
    }
}
function Start-Docker {
    $app = @("$env:ProgramFiles\Docker\Docker\Docker Desktop.exe", "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe") |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $app) { Stop-Setup "Docker is not running. Start it, then run this script again." }
    Write-Host "`nOpening Docker Desktop. If it shows its terms, they are yours to read and accept. This can take a few minutes."
    Start-Process -FilePath $app
    $until = (Get-Date).AddMinutes(10)
    while ((Get-Date) -lt $until) {
        if (Test-Quiet "docker info") { Write-Host "Docker is running."; return }
        Start-Sleep 3
    }
    Stop-Setup "Docker Desktop is not ready yet. See what its window says, and restart the PC if it asks. Then run:" @($again)
}

if (-not $Gpu -and -not $NoGpu) { $Gpu = $answerOf["gpu"] -eq "yes"; $NoGpu = $answerOf["gpu"] -eq "no" }
if ($Gpu -and $NoGpu) { Stop-Setup "Choose -Gpu or -NoGpu, not both." }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    if ((Get-Command wsl.exe -ErrorAction SilentlyContinue) -and (Test-Quiet 'wsl.exe -e sh -c "command -v docker"')) {
        # WSL starts in this folder, unless it can't see this drive
        if (Test-Quiet "wsl.exe -e test -f setup.sh") {
            Write-Host "`nDocker is inside WSL, so the setup continues there."
            $flags = @(if ($Gpu) { "--gpu" }; if ($NoGpu) { "--no-gpu" }
                if ("$Answers".Trim()) { "--answers"; $Answers }; if ("$Music".Trim()) { "--music"; $Music.Replace("\", "/") })
            wsl.exe -e bash setup.sh @flags
            exit $LASTEXITCODE
        }
        $drive = $PSScriptRoot.Substring(0, 1).ToLower()
        $folder = "/mnt/$drive" + $PSScriptRoot.Substring(2).Replace("\", "/")
        Stop-Setup "Docker is not in Windows, but it is inside WSL. Use it there:" @("wsl", "cd '$folder'", "bash setup.sh")
    }
    Install-Docker
}
if (-not (Test-Quiet "docker info")) { Start-Docker }
if (-not (Test-Quiet "docker compose version")) { Stop-Setup "Docker Compose is missing. Update Docker Desktop, then run this script again." }

if (-not (Test-Path $envFile)) { Copy-Item .env.example .env; Write-Host "Made .env for your settings" }

# --- Graphics card: Docker Desktop can use it without more software ---
$card = ""
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $card = [string]@(cmd /c "nvidia-smi --query-gpu=name --format=csv,noheader 2>nul")[0]  # all of it: stopping early spoils the exit code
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
        $useGpu = Read-Answer "gpu" "Use the graphics card?"
    }
}
if ($useGpu) {
    Set-Setting "COMPOSE_PATH_SEPARATOR" ","
    Set-Setting "COMPOSE_FILE" $gpuFiles
} elseif ($before) {
    Remove-Setting "COMPOSE_PATH_SEPARATOR"
    Remove-Setting "COMPOSE_FILE"
}
$modelPage = "https://huggingface.co/bodhan-ai/indic-transcribe-core"
$tokenPage = "https://huggingface.co/settings/tokens/new?tokenType=read&displayName=Dhwani"
function Get-HttpCode([string]$Url) {
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $request = [Net.WebRequest]::Create($Url)
        $request.Method = "HEAD"; $request.AllowAutoRedirect = $false; $request.Timeout = 20000
        $request.Headers["Authorization"] = "Bearer $(Get-Setting "HF_TOKEN")"
        $response = $request.GetResponse()
    } catch { $response = $_.Exception.GetBaseException().Response }
    if (-not $response) { return 0 }
    try { return [int]$response.StatusCode } finally { $response.Close() }
}
function Get-TokenProblem {  # what is wrong with the token in .env, if anything. Only Hugging Face gets to see it
    if ((Get-HttpCode "$modelPage/resolve/main/config.json") -notin 401, 403) { return "" }
    if ((Get-HttpCode "https://huggingface.co/api/whoami-v2") -eq 401) {
        return "Hugging Face doesn't know this token. Copy it again, or make a new one: $tokenPage"
    }
    return "The token can't open the model yet. Log in with the account that made the token and accept the terms: $modelPage"
}
if ($useGpu -and $given) {
    if (-not (Get-Setting "HF_TOKEN")) {
        if (Read-Answer "better-lyrics" "Set up better lyrics for songs in Indian languages? They need a free Hugging Face token and about 15 GB more disk space.") {
            Stop-Setup "The Hugging Face token is not in .env yet. The user does these steps, then run this again:" @(
                "1. Log in or sign up, fill in the form and accept the terms: $modelPage",
                "2. Make a token of the type Read and copy it: $tokenPage",
                "3. Paste it after HF_TOKEN= in $envFile and save. Never put it in the chat. Wait until the user says that it is added")
        }
    } elseif ($answerOf["better-lyrics"] -ne "no") {
        $problem = Get-TokenProblem
        if ($problem) { Stop-Setup $problem @("The token is after HF_TOKEN= in $envFile. To go on without fixing it, answer better-lyrics=no") }
    }
} elseif ($useGpu -and $canAsk -and -not (Get-Setting "HF_TOKEN")) {
    Write-Host "`nOptional: better lyrics for songs in Indian languages. They need a free Hugging Face token, a graphics card with"
    Write-Host "4 GB of memory and about 15 GB more disk space. Without them, Whisper writes the lyrics, with more mistakes."
    if (Read-Answer "better-lyrics" "Set up the better lyrics?") {
        Write-Host "1. Log in and accept the terms: https://huggingface.co/bodhan-ai/indic-transcribe-core"
        Write-Host "2. Make a token of the type Read: https://huggingface.co/settings/tokens"
        while ($true) {
            $hidden = Read-Host "3. Paste it here (it stays hidden), or press Enter to skip" -AsSecureString
            $token = (New-Object Net.NetworkCredential("", $hidden)).Password.Trim()
            if (-not $token) { break }
            if ($token -match "^hf_[A-Za-z0-9]+$") { Set-Setting "HF_TOKEN" $token; Write-Host "Saved in .env on this computer"; Write-Host (Get-TokenProblem); break }
            Write-Host "That is not a token. It starts with hf_"
        }
        $token = $null
    }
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

# --- Phone: it needs this computer's address on the Wi-Fi ---
$homeNet = "^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)"
$local = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty IPAddress)
$route = Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
    Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
$wifi = if ($route) {
    Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty IPAddress | Where-Object { $_ -match $homeNet } | Select-Object -First 1
}
$phone = Get-Setting "DHWANI_HOST"
if ($wifi -and -not $phone) {
    if (Read-Answer "phone" "`nUse Dhwani on your phone or tablet too? It must be on the same Wi-Fi as this computer.") { $phone = $wifi }
} elseif ($wifi -and $phone -match "^[\d.]+$" -and $local -notcontains $phone) {
    Write-Host "This computer's address changed from $phone to $wifi. Phones need the new one, so set them up again."
    $phone = $wifi
}
if ($phone -and $phone -ne (Get-Setting "DHWANI_HOST")) { Set-Setting "DHWANI_HOST" $phone }

# --- App: Start menu and desktop entries that open Dhwani in a window of its own. Windows lets only people pin to the taskbar ---
function Test-App([switch]$Add, [switch]$Desktop) {
    try { & "$PSScriptRoot\start-menu.ps1" -Port $http -Add:$Add -Desktop:$Desktop; return $LASTEXITCODE -eq 0 } catch { return $false }
}
if (($canAsk -or $given) -and -not (Test-App) -and (Read-Answer "start-menu" "`nAdd Dhwani to the Start menu? It then opens in its own window, like an app.")) {
    if (Test-App -Add) {
        Write-Host "Added. Press the Windows key and type Dhwani. To pin it to the taskbar, right-click it there."
    } else { Write-Host "It could not be added. Your browser can also install Dhwani as an app." }
}
if (($canAsk -or $given) -and -not (Test-App -Desktop) -and (Read-Answer "desktop" "`nPut Dhwani on the desktop too?")) {
    if (Test-App -Add -Desktop) { Write-Host "Added to the desktop." } else { Write-Host "It could not be added to the desktop." }
}

# --- Update button in Dhwani: Windows learns to open update.ps1 of this folder ---
if ($canAsk -or $given) {
    try { & "$PSScriptRoot\update.ps1" -Register; Set-Setting "DHWANI_UPDATE_LINK" "1" } catch {
        # A button that is there already stays: one failed try doesn't mean that it stopped working
        if ((Get-Setting "DHWANI_UPDATE_LINK") -eq "1") {
            Write-Host "`nThe Update button in Dhwani could not be checked, so it stays as it was. $($_.Exception.Message)" -ForegroundColor Yellow
        } else {
            Write-Host "`nThe Update button in Dhwani could not be set up. It shows a command to copy instead. $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
}

# --- Songs ---
function Test-Music([string]$Folder) {
    $found = Get-ChildItem -LiteralPath $Folder -Recurse -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -in ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav" } | Select-Object -First 1
    return $null -ne $found
}
function Select-Folder {
    Add-Type -AssemblyName System.Windows.Forms
    $front = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }  # or the window opens behind this one
    $window = New-Object System.Windows.Forms.FolderBrowserDialog -Property @{ Description = "Choose the folder with your music" }
    try {
        if ($window.ShowDialog($front) -eq "OK") { return $window.SelectedPath }
        return ""
    } finally { $window.Dispose(); $front.Dispose() }
}
function Get-FolderProblem([string]$Folder) {
    if ($Folder.StartsWith("\\") -or ([IO.DriveInfo]$Folder.Substring(0, 1)).DriveType -eq "Network") { return "Docker can't use a network folder." }
    if ($Folder.Contains("'") -and $Folder.Contains('$')) { return "Docker can't use a folder with both ' and `$ in its name." }
    return ""
}
function Save-Songs([string]$Folder) {
    $path = $Folder.Replace("\", "/")
    $quote = if ($path.Contains("'")) { '"' } else { "'" }
    Set-Setting "DHWANI_SONGS" "$quote$path$quote"
    Write-Host "Using $Folder"
}
if ("$Music".Trim() -eq "songs") {
    Set-Setting "DHWANI_SONGS" "./songs"
} elseif ("$Music".Trim()) {
    if (-not (Test-Path -LiteralPath $Music -PathType Container)) { Stop-Setup "There is no such music folder: $Music" }
    $folder = (Resolve-Path -LiteralPath $Music).ProviderPath
    $problem = Get-FolderProblem $folder
    if ($problem) { Stop-Setup "$problem Choose another one than $folder" }
    Save-Songs $folder
}
$songs = Get-Setting "DHWANI_SONGS"
if (-not $songs) { $songs = "./songs" }
if ($songs -eq "./songs") { $null = New-Item -ItemType Directory -Force songs }
if (-not (Test-Path -LiteralPath $songs -PathType Container)) { Stop-Setup "The music folder in .env doesn't exist: DHWANI_SONGS=$songs" }
if ($given -and -not "$Music".Trim() -and $songs -eq "./songs" -and -not (Test-Music $songs)) {
    Stop-Missing "-Music and the folder, or -Music songs to use $PSScriptRoot\songs:" ("Where is your music? Dhwani also saves covers and new songs there, " +
        "and moves songs that you delete in Dhwani to .deleted inside it.")
}
if ($songs -eq "./songs" -and $canAsk -and -not (Test-Music $songs)) {
    Write-Host "`
Where is your music? Dhwani can use the folder you already have. It then also saves covers and new"
    Write-Host "songs there, and moves songs that you delete in Dhwani to a folder named .deleted inside it."
    while (Read-Answer "music" "Choose your music folder?") {
        $folder = Select-Folder
        if (-not $folder) { continue }
        $problem = Get-FolderProblem $folder
        if ($problem) { Write-Host "$problem Choose another one."; continue }
        Save-Songs $folder
        $songs = $folder
        break
    }
}
if (-not (Test-Music $songs)) {
    Write-Host "`nThere is no music yet in $((Resolve-Path -LiteralPath $songs).Path)"
    if ($canAsk) { $null = Read-Host "Copy some there now if you like, then press Enter" }
}

# --- Start ---
Write-Host "`nStarting Dhwani. The first time takes a few minutes."
if ($useGpu) {
    cmd /c "docker compose up -d --build"
} else {
    cmd /c "docker compose pull"  # the newest version. Without internet, the one that is already here starts
    cmd /c "docker compose up -d"
}
if ($LASTEXITCODE -ne 0) { Stop-Setup "Docker could not start Dhwani. The reason is above." }
$started = Get-Date
$told = $false
while (((Get-Date) - $started).TotalMinutes -lt 15) {
    try {
        $null = Invoke-WebRequest "http://localhost:$http/api/health" -UseBasicParsing -TimeoutSec 5
        $ready = $true
    } catch {
        $ready = $null -ne $_.Exception.Response  # asking for the password is an answer too
    }
    if ($ready) {
        Write-Host "`nDhwani is ready: http://localhost:$http" -ForegroundColor Green
        Write-Host "For lyrics, choose Add > Fetch details and lyrics."
        if ($phone) { Write-Host "For your phone, open Offline in Dhwani and scan the code, or go there to http://$(($phone -split '[,\s]+')[0]):$http/phone" }
        if ($canAsk -and -not $env:DHWANI_FROM_APP) { Start-Process "http://localhost:$http" }
        exit 0
    }
    if (cmd /c "docker compose ps -q --status restarting 2>nul") { break }  # it can't start
    if (-not $told -and ((Get-Date) - $started).TotalSeconds -gt 30) {
        $told = $true
        Write-Host "Still starting. The first time, Dhwani reads all your songs, which takes longer for a large collection."
    }
    Start-Sleep 1
}
Stop-Setup "Dhwani has not answered yet. See what it is doing:" @("docker compose logs --tail 50")
