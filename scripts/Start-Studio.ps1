param(
    [switch]$Restart,          # close a running Studio first (use when SPI or the GUI is stuck)
    [int]$TimeoutSeconds = 150
)
# Starts mmWave Studio 2.1.1 with the 32-bit MATLAB Runtime 8.5.1 placed first on the PATH of
# the Studio process only. The global PATH is not changed. Waits until the Lua scripting port
# (TCP 2777) is listening.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
$studioExe = Join-Path $RadarConfig.StudioRoot 'mmWaveStudio\RunTime\mmWaveStudio.exe'
$mcr = $RadarConfig.MatlabRuntimeRoot
if (-not (Test-Path -LiteralPath $studioExe)) { throw "mmWave Studio not found at $studioExe. Run Setup.cmd." }
if (-not (Test-Path -LiteralPath "$mcr\runtime\win32")) { throw "MATLAB Runtime 8.5.1 (32-bit) not found at $mcr. Run Setup.cmd." }

$running = @(Get-Process -Name mmWaveStudio -ErrorAction SilentlyContinue)
if ($running -and -not $Restart) {
    if (Get-NetTCPConnection -LocalPort 2777 -State Listen -ErrorAction SilentlyContinue) {
        Write-Output 'mmWave Studio is already running and listening on TCP 2777.'
        return
    }
    Write-Output 'mmWave Studio is running but not listening yet; waiting.'
} else {
    foreach ($p in $running) {
        Write-Output "Closing mmWave Studio (PID $($p.Id))"
        Stop-Process -Id $p.Id -Force
    }
    if ($running) { Start-Sleep -Seconds 3 }
    $env:PATH = "$mcr\runtime\win32;$mcr\bin\win32;$mcr\sys\os\win32;" + $env:PATH
    $env:MCR_CACHE_ROOT = Join-Path $RepoRoot '.mcr-cache'
    New-Item -ItemType Directory -Path $env:MCR_CACHE_ROOT -Force | Out-Null
    $proc = Start-Process -FilePath $studioExe -WorkingDirectory (Split-Path -Parent $studioExe) -PassThru
    Write-Output "Started mmWave Studio (PID $($proc.Id)). Waiting for the scripting port..."
}
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    if (Get-NetTCPConnection -LocalPort 2777 -State Listen -ErrorAction SilentlyContinue) {
        Write-Output 'mmWave Studio is ready (TCP 2777 listening).'
        return
    }
    Start-Sleep -Seconds 2
}
throw "mmWave Studio did not open TCP 2777 within $TimeoutSeconds s. Check the Studio window for an error."
