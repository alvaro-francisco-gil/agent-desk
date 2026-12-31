# Links that agents open on your herdr machine open in this Windows machine's Chrome
# while you work from here, and text they copy lands on this clipboard. Installs a small
# helper that starts at sign-in and connects out over SSH while a herdr window is open.
# Run wt-ssh.ps1 first; safe to run again (it updates the helper).
#
# Run in PowerShell on the Windows machine:
#   irm https://raw.githubusercontent.com/alvaro-francisco-gil/agent-desk/main/wt-links.ps1 | iex

$ErrorActionPreference = 'Stop'

# The machine is the one wt-ssh.ps1's Windows Terminal profile connects to, or a profile that
# runs herdr over mosh in WSL.
$targets = @(
    'Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState',
    'Packages/Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe/LocalState',
    'Microsoft/Windows Terminal'
) | ForEach-Object { Join-Path (Join-Path $env:LOCALAPPDATA $_) 'settings.json' } | Where-Object { Test-Path $_ } |
    ForEach-Object { [regex]::Matches((Get-Content -Raw -LiteralPath $_), '(?:ssh\.exe -t|\bmosh) ([^\s@"]+@[^\s@"]+) (?:-- )?bash -lc herdr') } |
    ForEach-Object { $_.Groups[1].Value } | Select-Object -Unique
$target = if (@($targets).Count -eq 1) { @($targets)[0] } else { (Read-Host 'SSH target, as user@host').Trim() }
if ($target -notmatch '^[\w.-]+@[\w.-]+$') { throw "'$target' is not user@host; nothing was changed." }

$deskDir = Join-Path $env:LOCALAPPDATA 'agent-desk'
$helper = Join-Path $deskDir 'desk-links.ps1'
New-Item -ItemType Directory -Force -Path $deskDir | Out-Null
$source = if ($env:AGENT_DESK_SOURCE) { $env:AGENT_DESK_SOURCE } else { 'https://raw.githubusercontent.com/alvaro-francisco-gil/agent-desk/main' }
Invoke-WebRequest -UseBasicParsing -OutFile $helper "$source/files/windows/desk-links.ps1"

if ($env:OS -eq 'Windows_NT') {
    # The one from an earlier install, with the ssh processes it started.
    Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
        Where-Object { $_.CommandLine -like '*desk-links.ps1*' -and $_.ProcessId -ne $PID } |
        ForEach-Object { taskkill.exe /PID $_.ProcessId /T /F | Out-Null }

    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$helper`" -Target $target"
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) 'agent-desk links.lnk'))
    $shortcut.TargetPath = $powershell
    $shortcut.Arguments = $arguments
    $shortcut.WindowStyle = 7
    $shortcut.Save()
    Start-Process -FilePath $powershell -ArgumentList $arguments -WindowStyle Hidden
}
Write-Host "Done. While a herdr window to $target is open, its links open in this machine's Chrome."
Write-Host "What it does is logged in $(Join-Path $deskDir 'desk-links.log')"
