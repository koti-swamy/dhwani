# Installs Dhwani on Windows, or updates it. In PowerShell:
#   irm https://koti-swamy.github.io/dhwani/install.ps1 | iex
# It makes a dhwani folder in the folder you run it from, downloads Dhwani into it and starts setup.ps1 there, which asks
# before it installs Docker. If Docker is only inside WSL, the setup continues there. Your songs, settings and library are
# kept when you run it again.
& {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"  # the progress bar makes downloads much slower
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $here = (Get-Location -PSProvider FileSystem).ProviderPath
    if ("$here\" -like "$env:SystemRoot\*") { $here = $HOME }  # where PowerShell opens as administrator
    $isDhwani = { param($path) (Test-Path -LiteralPath "$path\setup.ps1") -and (Test-Path -LiteralPath "$path\docker-compose.yml") }
    $folder = if (& $isDhwani $here) { $here } else { Join-Path $here "dhwani" }
    # Dhwani may be set up in another folder already. A second copy would replace it, without its settings and music folder
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        $projects = try { cmd /c "docker compose ls -a --format json 2>nul" | Out-String | ConvertFrom-Json } catch { }
        $file = $projects | Where-Object { $_.Name -eq "dhwani" } | ForEach-Object { ($_.ConfigFiles -split ",")[0] } | Select-Object -First 1
        if ($file -and (& $isDhwani (Split-Path $file))) { $folder = Split-Path $file }
    } elseif (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
        # The same for Docker inside WSL, which needs a moment when WSL has only just started. Some versions there have no "docker compose"
        $look = 'command -v docker > /dev/null || exit; for i in 1 2 3 4 5 6 7 8 9 10; do docker info > /dev/null && break; sleep 1; done; ' +
            'docker ps -a --filter label=com.docker.compose.project=dhwani --format {{.Labels}}'
        $labels = try { cmd /c "wsl.exe -e sh -c `"$look`" 2>nul" | Out-String } catch { "" }
        $there = if ($labels -match "com\.docker\.compose\.project\.working_dir=([^,\r\n]+)") { $Matches[1] } else { "" }
        $inUbuntu = { param($path) cmd /c "wsl.exe -e test -f `"$path`" >nul 2>&1"; $LASTEXITCODE -eq 0 }
        $inWindows = if ($there -match "^/mnt/([a-z])/(.+)$") { "$($Matches[1].ToUpper()):\$($Matches[2].Replace('/', '\'))" } else { "" }
        if ($inWindows -and (& $isDhwani $inWindows)) {
            $folder = $inWindows
        } elseif ($there -and -not $inWindows -and (& $inUbuntu "$there/setup.sh")) {
            Write-Host "Stopped: Dhwani is already set up inside WSL, in $there. Update it there: git pull, then bash setup.sh" -ForegroundColor Yellow
            return
        }
    }
    # Docker may not be running and can't tell then, but the setup also notes the folder in Windows
    $noted = (Get-ItemProperty "HKCU:\Software\Classes\dhwani-update" -ErrorAction SilentlyContinue).Folder
    if (-not (& $isDhwani $folder) -and $noted -match "^[A-Za-z]:" -and (& $isDhwani $noted)) { $folder = $noted }
    $setup = Join-Path $folder "setup.ps1"
    if ((Test-Path -LiteralPath $folder) -and -not (Test-Path -LiteralPath $setup) -and (Get-ChildItem -LiteralPath $folder -Force | Select-Object -First 1)) {
        Write-Host "Stopped: $folder already has other files in it. Rename that folder, then try again." -ForegroundColor Yellow
        return
    }
    if (Test-Path -LiteralPath (Join-Path $folder ".git")) {
        Write-Host "Dhwani is already in $folder, from Git. Update it there with: git pull"
    } else {
        Write-Host "Downloading Dhwani to $folder"
        $work = Join-Path ([IO.Path]::GetTempPath()) "dhwani-$([Guid]::NewGuid().ToString('N'))"
        try {
            $null = New-Item -ItemType Directory -Path $work
            Invoke-WebRequest "https://github.com/koti-swamy/dhwani/archive/refs/heads/main.zip" -OutFile "$work\dhwani.zip" -UseBasicParsing
            Expand-Archive "$work\dhwani.zip" "$work\new"
            $null = New-Item -ItemType Directory -Force -Path $folder
            Copy-Item -Path "$work\new\dhwani-main\*" -Destination $folder -Recurse -Force
        } catch {
            Write-Host "Stopped: Dhwani could not be downloaded. $($_.Exception.Message)" -ForegroundColor Yellow
            return
        } finally {
            Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    # In a process of its own: setup.ps1 ends with exit, which would close this window
    Push-Location -LiteralPath $folder
    try { powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup } finally { Pop-Location }
}
