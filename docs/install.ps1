# Installs Dhwani on Windows, or updates it. In PowerShell:
#   irm https://koti-swamy.github.io/dhwani/install.ps1 | iex
# It downloads Dhwani into the dhwani folder of your user folder and starts setup.ps1 there, which asks
# before it installs Docker. Your songs, settings and library are kept when you run it again.
& {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"  # the progress bar makes downloads much slower
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $folder = Join-Path $HOME "dhwani"
    $setup = Join-Path $folder "setup.ps1"
    if ((Test-Path $folder) -and -not (Test-Path $setup) -and (Get-ChildItem -LiteralPath $folder -Force | Select-Object -First 1)) {
        Write-Host "Stopped: $folder already has other files in it. Rename that folder, then try again." -ForegroundColor Yellow
        return
    }
    if (Test-Path (Join-Path $folder ".git")) {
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
    Push-Location $folder
    try { powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setup } finally { Pop-Location }
}
