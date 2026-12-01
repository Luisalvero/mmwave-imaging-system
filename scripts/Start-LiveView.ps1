param(
    [int]$Seconds = 0,        # 0 = run until the window is closed; otherwise the radar stops by itself
    [double]$Zone = 0.30,     # contact-zone limit in metres
    [string]$Objects = 'knife:metal,ruler:plastic,hand:skin (water)',   # names for teach keys 1,2,3
    [switch]$Startup          # reset radar, UART, firmware and SPI first (after power-up or restarts)
)
# Live viewer: contact zone, lidar-style points, reflectivity meter and the 3-object recognizer.
# Needs mmWave Studio running (scripts\Start-Studio.ps1).
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
Assert-StudioReady
$py = Get-RadarPython
if ($Startup) { Start-RadarFirmware }

# Studio FrameConfig with 0 frames means "until StopFrame"; the viewer sends StopFrame and the
# DCA stop command when its window closes.
$frames = if ($Seconds -le 0) { 0 } else { [int][Math]::Ceiling($Seconds / 0.05) }
if ($frames -gt 65535) { throw 'Use -Seconds 0 for sessions longer than about 54 minutes (frame count is 16-bit).' }
$lua = (Get-Content -LiteralPath (Join-Path $RadarLuaDir 'configure-live-template.lua') -Raw) -replace 'FRAMES_PLACEHOLDER', "$frames"
$luaPath = Join-Path $RadarLogDir 'configure-live-current.lua'
Set-Content -LiteralPath $luaPath -Value $lua -Encoding ASCII
Invoke-RadarLua -File $luaPath
Invoke-DcaConfig

$log = Join-Path $RadarLogDir ('live_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
$viewer = Join-Path $RepoRoot 'python\live-radar.py'
Start-Process -FilePath $py -ArgumentList @("`"$viewer`"", '--seconds', "$Seconds", '--zone', "$Zone", '--objects', "`"$Objects`"") `
    -WorkingDirectory $RepoRoot -RedirectStandardOutput "$log.out.txt" -RedirectStandardError "$log.err.txt"
$what = if ($Seconds -le 0) { 'until the window is closed' } else { "for $Seconds s" }
Write-Output "Live viewer launched $what. Logs: $log.*.txt"
