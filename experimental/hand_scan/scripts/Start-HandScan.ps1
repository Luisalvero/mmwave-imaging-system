param(
    [Parameter(Mandatory = $true)][string]$Name,   # e.g. foil_cal, knife_01, ruler_01 (must be new)
    [string]$Label = '',                           # ground truth for evaluation: metal / plastic
    [double]$Cover = 50,                           # half-size (mm) to sweep under the object: half-length + 10
    [int]$Camera = -1,                             # -1 = auto (the camera that sees the scan board)
    [switch]$Startup                               # reset radar, UART, firmware and SPI first
)
# EXPERIMENTAL tracked hand scan: configures the radar (3-TX, continuous) and the DCA, then opens
# the recorder. Validated only on simulated scans so far. See experimental\hand_scan\README.md.
$ErrorActionPreference = 'Stop'
$repoScripts = Join-Path (Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))) 'scripts'
. (Join-Path $repoScripts 'RadarCommon.ps1')
Assert-StudioReady
$py = Get-RadarPython
$viewer = Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like 'Live radar*' }
if ($viewer) { $null = $viewer.CloseMainWindow(); $viewer | Wait-Process -Timeout 40 -ErrorAction SilentlyContinue }
if ($Startup) { Start-RadarFirmware }
$lua = (Get-Content -LiteralPath (Join-Path $RadarLuaDir 'configure-live-template.lua') -Raw) -replace 'FRAMES_PLACEHOLDER', '0'
$luaPath = Join-Path $RadarLogDir 'configure-handscan-current.lua'
Set-Content -LiteralPath $luaPath -Value $lua -Encoding ASCII
Invoke-RadarLua -File $luaPath
Invoke-DcaConfig
$scanDir = Join-Path $RepoRoot 'experimental\hand_scan'
New-Item -ItemType Directory -Force (Join-Path $scanDir 'scans') | Out-Null
$log = Join-Path $scanDir "scans\$Name.recorder"
Start-Process -FilePath $py -WorkingDirectory $scanDir `
    -ArgumentList @('record_scan.py', '--name', $Name, '--label', "`"$Label`"", '--cover', "$Cover", '--camera', "$Camera") `
    -RedirectStandardOutput "$log.out.txt" -RedirectStandardError "$log.err.txt"
Write-Output "Recorder launched for scan '$Name' (cover +-$Cover mm). Logs: $log.*.txt"
