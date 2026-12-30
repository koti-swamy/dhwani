# Adds Dhwani to the Windows Start menu or desktop, where it opens in a window of its own like an app. setup.ps1 and setup.sh use this.
#   start-menu.ps1 -Port 8000         succeeds if Dhwani is there already
#   start-menu.ps1 -Port 8000 -Add    adds it
#   -Desktop                          the same for the desktop
param([Parameter(Mandatory)][int]$Port, [switch]$Add, [switch]$Desktop,
    [string]$Menu = [Environment]::GetFolderPath($(if ($Desktop) { "DesktopDirectory" } else { "Programs" })))
$ErrorActionPreference = "Stop"
$shell = New-Object -ComObject WScript.Shell
$path = Join-Path $Menu "Dhwani.lnk"
$window = "--app=http://localhost:"

$ours = (Test-Path -LiteralPath $path) -and $shell.CreateShortcut($path).Arguments.StartsWith($window)
if (-not $ours) {
    # Installed from the browser: leave that alone. The Startup folder is in here too, but only holds what keeps Dhwani running
    $others = Get-ChildItem -LiteralPath $Menu -Recurse:(-not $Desktop) -Filter "Dhwani*.lnk" -ErrorAction SilentlyContinue
    if ($others | Where-Object { $_.Directory.Name -ne "Startup" }) { exit 0 }
    if (-not $Add) { exit 1 }
}

# The microphone and settings are kept per browser, so use the usual one if it can open such a window
$usual = (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice" -ErrorAction SilentlyContinue).ProgId
$names = if ($usual -like "Chrome*") { "chrome", "msedge" } else { "msedge", "chrome" }
$browser = foreach ($name in $names) {
    foreach ($root in "HKCU:", "HKLM:") {
        $file = (Get-ItemProperty "$root\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\$name.exe" -ErrorAction SilentlyContinue)."(default)"
        if ($file -and (Test-Path -LiteralPath $file.Trim('"'))) { $file.Trim('"') }
    }
}
if (-not $browser) { exit 1 }

# An .ico file is a short header in front of the picture. It is kept in Windows, as WSL may not be running
$folder = Join-Path $env:LOCALAPPDATA "Dhwani"
$icon = Join-Path $folder "dhwani.ico"
$null = New-Item -ItemType Directory -Force -Path $folder
$png = [IO.File]::ReadAllBytes((Join-Path $PSScriptRoot "frontend\public\icons\icon-192.png"))
$header = [byte[]](0, 0, 1, 0, 1, 0, 192, 192, 0, 0, 1, 0, 32, 0) + [BitConverter]::GetBytes([int]$png.Length) + [BitConverter]::GetBytes(22)
[IO.File]::WriteAllBytes($icon, [byte[]]($header + $png))

$link = $shell.CreateShortcut($path)
$link.TargetPath = @($browser)[0]
$link.Arguments = "$window$Port"
$link.IconLocation = "$icon,0"
$link.Description = "Dhwani music player"
$link.Save()
exit 0
