# Opens here, on this Windows machine, the links and copied text that agents on the
# herdr machine send while you are working from here. Installed by wt-links.ps1, which
# starts it at sign-in. ASCII only: Windows PowerShell 5.1 misreads anything else.
#
# It connects out over SSH, and only while a herdr window to that machine is open;
# nothing listens for the network here. `desk links` over there prints one JSON line
# per item: {"profile": {...}, "urls": [...], "ports": [...]} or {"copy": "..."}.
param(
    [Parameter(Mandatory)][string]$Target,
    [string]$Ssh = 'ssh.exe',
    [string]$Chrome = '',
    [string]$LocalState = "$env:LOCALAPPDATA\Google\Chrome\User Data\Local State",
    [string]$LogDir = "$env:LOCALAPPDATA\agent-desk",
    [switch]$Once  # one connection, without waiting for a herdr window (tests)
)
$ErrorActionPreference = 'Stop'
$logPath = Join-Path $LogDir 'desk-links.log'
$options = '-o BatchMode=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=2'

function Write-Log([string]$text) {
    if ((Test-Path $logPath) -and (Get-Item $logPath).Length -gt 200KB) { Remove-Item $logPath }
    Add-Content -LiteralPath $logPath -Value "$(Get-Date -Format s) $text"
}

function Start-Ssh([string]$arguments, [switch]$Read) {
    $start = New-Object Diagnostics.ProcessStartInfo $Ssh, "$options $arguments"
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = [bool]$Read
    return [Diagnostics.Process]::Start($start)
}

function Test-Port([int]$port) {
    $client = New-Object Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1', $port); return $true } catch { return $false } finally { $client.Close() }
}

function Get-FreePort {
    $listener = New-Object Net.Sockets.TcpListener ([Net.IPAddress]::Loopback), 0
    $listener.Start()
    try { return $listener.LocalEndpoint.Port } finally { $listener.Stop() }
}

# The port here that reaches $port there: the same number unless a program here has it.
function Connect-Port([int]$port, [hashtable]$forwards) {
    if ($forwards[$port] -and -not $forwards[$port].Process.HasExited) { return $forwards[$port].Here }
    $here = if (Test-Port $port) { Get-FreePort } else { $port }
    $process = Start-Ssh "-N -o ExitOnForwardFailure=yes -L 127.0.0.1:${here}:localhost:$port $Target"
    $forwards[$port] = @{ Process = $process; Here = $here }
    foreach ($i in 1..50) {
        if (Test-Port $here) { return $here }
        if ($process.HasExited) { break }
        Start-Sleep -Milliseconds 200
    }
    throw "could not reach port $port of $Target"
}

# Only the profile list: the whole file has keys that differ in case alone, which
# Windows PowerShell's ConvertFrom-Json refuses.
function Get-ChromeProfiles {
    if (-not (Test-Path -LiteralPath $LocalState)) { return @() }
    $text = [IO.File]::ReadAllText($LocalState)
    $found = [regex]::Match($text, '"info_cache"\s*:\s*\{')
    if (-not $found.Success) { return @() }
    $from = $found.Index + $found.Length - 1
    $depth = 0; $quoted = $false; $to = $from
    for (; $to -lt $text.Length; $to++) {
        $char = $text[$to]
        if ($quoted) {
            if ($char -eq '\') { $to++ } elseif ($char -eq '"') { $quoted = $false }
        } elseif ($char -eq '"') { $quoted = $true
        } elseif ($char -eq '{') { $depth++
        } elseif ($char -eq '}') { $depth--; if ($depth -eq 0) { break } }
    }
    $cache = $text.Substring($from, $to - $from + 1) | ConvertFrom-Json
    return @($cache.PSObject.Properties | ForEach-Object {
        [pscustomobject]@{ Dir = $_.Name; Name = $_.Value.name; Email = $_.Value.user_name }
    })
}

# The same Google account, else the same profile name, else Default.
function Find-ProfileDir($wanted) {
    $profiles = @(Get-ChromeProfiles)
    $match = $profiles | Where-Object { $wanted.email -and $_.Email -eq $wanted.email } | Select-Object -First 1
    if (-not $match) {
        $match = $profiles | Where-Object { $wanted.name -and $_.Name -eq $wanted.name } | Select-Object -First 1
    }
    if ($match) { return $match.Dir }
    Write-Log "no Chrome profile here for '$($wanted.name)'; using Default"
    return 'Default'
}

function Find-Chrome {
    if ($Chrome) { return $Chrome }
    $found = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $found) { throw 'Google Chrome is not installed here' }
    return $found
}

function Receive-Item($item, [hashtable]$forwards) {
    if ($null -ne $item.copy) {
        Set-Clipboard -Value $item.copy
        Write-Log 'copied text'
        return
    }
    if (-not $item.urls) { return }
    $moved = @{}
    foreach ($port in @($item.ports)) {
        if (-not $port) { continue }
        try { $moved[[int]$port] = Connect-Port $port $forwards } catch { Write-Log "$_" }
    }
    $arguments = @("--profile-directory=`"$(Find-ProfileDir $item.profile)`"")
    foreach ($url in $item.urls) {
        if ($url -notmatch '^https?://[^\s"]+$') { Write-Log 'refused an address that is not a web one'; continue }
        $local = [regex]::Match($url, '^(https?://(?:localhost|127\.0\.0\.1|\[::1\]))(?::(\d+))?(?=[/?#]|$)')
        if ($local.Success) {
            $port = if ($local.Groups[2].Success) { [int]$local.Groups[2].Value } elseif ($url -like 'https*') { 443 } else { 80 }
            if (-not $moved[$port]) { continue }
            if ($moved[$port] -ne $port) {
                $url = "$($local.Groups[1].Value):$($moved[$port])$($url.Substring($local.Length))"
            }
        }
        $arguments += "`"$url`""
    }
    if ($arguments.Count -eq 1) { return }
    Start-Process -FilePath (Find-Chrome) -ArgumentList $arguments
    Write-Log "opened $($arguments.Count - 1) link(s)"
}

function Test-HerdrOpen {
    # wsl.exe: herdr over mosh, which Windows only has inside WSL.
    return [bool](Get-CimInstance Win32_Process -Filter "Name='ssh.exe' OR Name='wsl.exe'" |
        Where-Object { $_.CommandLine -like "*$Target*herdr*" })
}

function Invoke-Connection {
    $forwards = @{}
    $process = Start-Ssh "$Target ~/.local/bin/desk links" -Read
    Write-Log "connected to $Target"
    try {
        while ($null -ne ($line = $process.StandardOutput.ReadLine())) {
            try { Receive-Item ($line | ConvertFrom-Json) $forwards } catch { Write-Log "failed: $_" }
        }
    } finally {
        foreach ($process in @($process) + @($forwards.Values | ForEach-Object { $_.Process })) {
            if (-not $process.HasExited) { $process.Kill() }
        }
        Write-Log 'disconnected'
    }
}

if ($env:AGENT_DESK_TEST) { return }  # dot-sourced by the tests, for the functions
if ($Once) { Invoke-Connection; return }

$first = $false
$mutex = New-Object Threading.Mutex $true, 'agent-desk-links', ([ref]$first)
if (-not $first) { return }
while ($true) {
    try { if (Test-HerdrOpen) { Invoke-Connection } } catch { Write-Log "failed: $_" }
    Start-Sleep -Seconds 5
}
