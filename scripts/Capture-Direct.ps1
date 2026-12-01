param(
    [string]$Name = ('capture_' + (Get-Date -Format 'yyyyMMdd_HHmmss')),
    [int]$Frames = 91,          # keep a multiple of 91: 91 x 131072 B = 8192 full 1456-B DCA packets
    [switch]$Startup,           # reset radar, connect UART, load firmware, open SPI first
    [switch]$Mimo               # 3-TX TDM-MIMO (12 virtual antennas), always 91 frames
)
# One-command raw ADC capture with an integrity check.
# Needs: mmWave Studio running (scripts\Start-Studio.ps1), hardware as in docs\01-hardware-setup.md.
# Output: captures\<Name>.bin, .capture.json and (1-TX only) .analysis.png
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'RadarCommon.ps1')
Assert-StudioReady
$py = Get-RadarPython
if ($Startup) { Start-RadarFirmware }

if ($Mimo) {
    $Frames = 91
    Invoke-RadarLua -File (Join-Path $RadarLuaDir 'configure-mimo.lua')
} else {
    if ($Frames % 91 -ne 0) { Write-Warning 'Frame count is not a multiple of 91; the DCA1000 will hold back the last partial packet.' }
    $tmpl = Get-Content -LiteralPath (Join-Path $RadarLuaDir 'configure-radar-only.lua') -Raw
    $lua = $tmpl -replace 'ar1\.FrameConfig\(0,0,8,32,50,0,0,1\)', "ar1.FrameConfig(0,0,$Frames,32,50,0,0,1)"
    $luaPath = Join-Path $RadarLogDir 'configure-radar-current.lua'
    Set-Content -LiteralPath $luaPath -Value $lua -Encoding ASCII
    Invoke-RadarLua -File $luaPath
}
Invoke-DcaConfig

$txCount = if ($Mimo) { 3 } else { 1 }
$expected = [int64]$Frames * 32 * $txCount * 4 * 256 * 4
$bin = Join-Path $RadarCaptureDir "$Name.bin"
$out = Join-Path $RadarLogDir "$Name.receiver.out.txt"
$err = Join-Path $RadarLogDir "$Name.receiver.err.txt"
$txText = if ($Mimo) { '3-TX TDM-MIMO (TX0,TX1,TX2 per loop)' } else { 'TX0' }
$src = "`"real IWR6843AOP ADC via DCA1000 direct J11; test source disabled; $Frames frames x 32 loops @50ms, $txText, 4 RX, 256 cplx @10 Msps, 120 MHz/us`""
$timeout = [Math]::Max(30, [int]($Frames * 0.05) + 20)
$receiver = Join-Path $RepoRoot 'python\receive-dca.py'
$p = Start-Process -FilePath $py -ArgumentList @("`"$receiver`"", "`"$bin`"", '--expected-bytes', "$expected", '--timeout', "$timeout", '--source', $src) `
    -RedirectStandardOutput $out -RedirectStandardError $err -NoNewWindow -PassThru
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    if ((Test-Path -LiteralPath $out) -and (Select-String -LiteralPath $out -Pattern 'RECORDER_READY' -Quiet)) { $ready = $true; break }
    if ($p.HasExited) { break }
    Start-Sleep -Milliseconds 250
}
if (-not $ready) { $null = $p.WaitForExit(10000); throw "Receiver did not arm; see $err" }
Invoke-RadarLua -File (Join-Path $RadarLuaDir 'start-frames.lua')   # finite frames; TX stops on its own
$null = $p.WaitForExit(($timeout + 15) * 1000)
Get-Content -LiteralPath $out | Select-String -Pattern 'payload_bytes|"packets"|"complete"|missing_sequences|byte_offset_gaps'
if ((Test-Path -LiteralPath $bin) -and -not $Mimo) {
    & $py (Join-Path $RepoRoot 'python\analyze-capture.py') $bin | Select-String -Pattern 'chosen_layout|pos_over_neg|range_m|Figure'
}
