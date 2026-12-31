# Updates this copy of Dhwani. The Update button in Dhwani opens it, through a dhwani-update: link that the setup adds to Windows.
#   update.ps1                                 updates Dhwani in this folder
#   update.ps1 -Register                       adds the link, or points it to this folder after a move
#   update.ps1 -Register -Distro X -Script Y   the same for a copy that WSL updates with update.sh
param([switch]$Register, [string]$Distro, [string]$Script, [string]$Key = "HKCU:\Software\Classes\dhwani-update")
$ErrorActionPreference = "Stop"

if ($Register) {
    $quote = { param($text) "'" + $text.Replace("'", "''") + "'" }
    if ($Script) {
        $folder = $Script -replace "/[^/]+$"
        $file = & $quote $Script
        $run = "wsl.exe -d $Distro -e test -f $file; if (`$LASTEXITCODE -eq 0) { wsl.exe -d $Distro -e bash $file }"
    } else {
        $folder = $PSScriptRoot
        $file = & $quote (Join-Path $folder "update.ps1")
        $run = "if (Test-Path -LiteralPath $file) { & $file }"
    }
    $gone = & $quote "Dhwani is no longer in $folder. Run its setup again in its new folder. Press Enter to close"
    # The address of the link is left out on purpose: a website that opens it can't pass anything on
    $command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -Command `"$run else { `$null = Read-Host $gone }`""
    # Already there for this folder: nothing to write, so nothing can go wrong
    $now = Get-ItemProperty -LiteralPath $Key -ErrorAction SilentlyContinue
    $opens = (Get-ItemProperty -LiteralPath "$Key\shell\open\command" -ErrorAction SilentlyContinue)."(default)"
    if ($opens -ceq $command -and $now.Folder -ceq $folder -and $null -ne $now."URL Protocol") { exit 0 }
    $null = New-Item -Path "$Key\shell\open\command" -Force
    Set-ItemProperty -Path $Key -Name "(default)" -Value "URL:Dhwani update"
    Set-ItemProperty -Path $Key -Name "URL Protocol" -Value ""
    Set-ItemProperty -Path $Key -Name "Folder" -Value $folder
    Set-ItemProperty -Path "$Key\shell\open\command" -Name "(default)" -Value $command
    exit 0
}

Set-Location -LiteralPath $PSScriptRoot
$Host.UI.RawUI.WindowTitle = "Dhwani update"
Write-Host "Updating Dhwani in $PSScriptRoot"
# The page that asked for the update reloads by itself, so the setup needn't open another one. WSLENV passes this on to WSL
$env:DHWANI_FROM_APP = "1"
$env:WSLENV = "$env:WSLENV`:DHWANI_FROM_APP".TrimStart(":")
try {
    if (Test-Path -LiteralPath ".git") {
        cmd /c "git pull --ff-only"
        if ($LASTEXITCODE -ne 0) { throw "Git could not get the new version. The reason is above." }
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File setup.ps1
    } else {
        Invoke-RestMethod "https://koti-swamy.github.io/dhwani/install.ps1" | Invoke-Expression
    }
} catch {
    Write-Host "Stopped: $($_.Exception.Message)" -ForegroundColor Yellow
}
$null = Read-Host "`nPress Enter to close this window"
