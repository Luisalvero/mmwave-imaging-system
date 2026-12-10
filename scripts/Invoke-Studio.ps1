param(
    [Parameter(Mandatory = $true)][string]$LuaFile,
    [int]$ComPort = 0
)
# Runs one Lua file inside mmWave Studio through its scripting port (TCP 2777).
# Must run in 32-bit Windows PowerShell because Studio's client DLLs are 32-bit.
# Before the file runs, a few globals are set in Studio's Lua state so the Lua files
# do not need hardcoded paths: RADAR_LOG_DIR, RADAR_STUDIO_ROOT and (optional) RADAR_COM_PORT.
$ErrorActionPreference = 'Stop'
if ([Environment]::Is64BitProcess) {
    throw 'Run this helper with C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe (32-bit).'
}
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
$scriptFile = (Resolve-Path -LiteralPath $LuaFile).Path.Replace('\', '/')
$logDir = $RadarLogDir.Replace('\', '/')
$studioRoot = ([string]$RadarConfig.StudioRoot).Replace('\', '/')
foreach ($p in $scriptFile, $logDir, $studioRoot) { if ($p.Contains(']]')) { throw "Unsupported path: $p" } }

$apiDir = Join-Path $RadarConfig.StudioRoot 'mmWaveStudio\Clients\RtttNetClientController'
$env:PATH = "$apiDir;" + $env:PATH
[Reflection.Assembly]::LoadFrom((Join-Path $apiDir 'RstdNet.dll')) | Out-Null
[Reflection.Assembly]::LoadFrom((Join-Path $apiDir 'RtttNetClientAPI.dll')) | Out-Null
$init = [RtttNetClientAPI.RtttNetClient]::Init()
if ($init -ne 0) { throw "Studio API initialization failed: $init" }

function Send-StudioCommand([string]$command) {
    [object[]]$results = @()
    $status = [RtttNetClientAPI.RtttNetClient]::SendCommand($command, [ref]$results)
    Write-Output "Studio command status: $status"
    if ($results) { $results | ForEach-Object { Write-Output $_ } }
    if ($status -notin @(0, 30000)) { throw ([RtttNetClientAPI.RtttNetClient]::GetErrMsg($status)) }
}

try {
    $connection = [RtttNetClientAPI.RtttNetClient]::Connect('127.0.0.1', 2777)
    if ($connection -ne 0) { throw "Studio API connection failed: $connection" }
    # One command per connection. Studio sometimes never runs a second command sent on
    # the same connection, which leaves this client waiting forever.
    $globals = "RADAR_LOG_DIR = [[$logDir]]; RADAR_STUDIO_ROOT = [[$studioRoot]]"
    if ($ComPort -gt 0) { $globals += "; RADAR_COM_PORT = $ComPort" }
    Send-StudioCommand "$globals; dofile([[$scriptFile]])"
} finally {
    [RtttNetClientAPI.RtttNetClient]::Disconnect() | Out-Null
    [RtttNetClientAPI.RtttNetClient]::Close() | Out-Null
}
