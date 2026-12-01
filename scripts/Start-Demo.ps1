param(
    [double]$Zone = 0.30,
    [switch]$NoStartup        # skip the radar firmware load (only if it is already loaded this session)
)
# One command for the demo: start mmWave Studio if needed, load the radar firmware,
# then open the live viewer with the three taught objects (knife, ruler, hand).
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'Start-Studio.ps1')
$liveArgs = @{ Seconds = 0; Zone = $Zone }
if (-not $NoStartup) { $liveArgs.Startup = $true }
& (Join-Path $PSScriptRoot 'Start-LiveView.ps1') @liveArgs
