# Shared helpers. Dot-source this file from the other scripts in this folder:
#   . (Join-Path $PSScriptRoot 'RadarCommon.ps1')
# Settings come from config\radar.defaults.json, overridden by config\radar.json
# (written by setup\Setup-RadarPC.ps1).

$RepoRoot = Split-Path -Parent $PSScriptRoot

function Get-RadarConfig {
    $cfg = [ordered]@{}
    foreach ($name in 'radar.defaults.json', 'radar.json') {
        $path = Join-Path $RepoRoot "config\$name"
        if (Test-Path -LiteralPath $path) {
            $obj = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
            foreach ($prop in $obj.PSObject.Properties) { $cfg[$prop.Name] = $prop.Value }
        }
    }
    [pscustomobject]$cfg
}

$RadarConfig = Get-RadarConfig
$RadarLogDir = Join-Path $RepoRoot 'logs'
$RadarCaptureDir = Join-Path $RepoRoot 'captures'
$RadarLuaDir = Join-Path $RepoRoot 'lua'
foreach ($dir in $RadarLogDir, $RadarCaptureDir) {
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
}
# Studio's scripting client DLLs are 32-bit, so Lua is always sent from 32-bit PowerShell.
$Ps32 = Join-Path $env:WINDIR 'SysWOW64\WindowsPowerShell\v1.0\powershell.exe'

function Get-RadarPython {
    if ($RadarConfig.PythonExe -and (Test-Path -LiteralPath $RadarConfig.PythonExe)) { return $RadarConfig.PythonExe }
    $venv = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venv) { return $venv }
    throw 'Python environment not found. Run Setup.cmd in the repository root first.'
}

function Get-RadarComPort {
    # The AOP board's CP2105 exposes two ports. Studio talks to the "Enhanced" one.
    if ([int]$RadarConfig.RadarComPort -gt 0) { return [int]$RadarConfig.RadarComPort }
    $ports = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match 'CP210\d.*Enhanced.*\(COM\d+\)' })
    if ($ports.Count -eq 1) {
        $null = $ports[0].Name -match '\(COM(\d+)\)'
        return [int]$Matches[1]
    }
    if ($ports.Count -gt 1) { throw 'More than one CP210x Enhanced COM port is present. Set RadarComPort in config\radar.json.' }
    throw 'Radar UART not found. Connect the micro-USB next to the antenna on the IWR6843AOP board, or set RadarComPort in config\radar.json.'
}

function Assert-StudioReady {
    $listen = Get-NetTCPConnection -LocalPort 2777 -State Listen -ErrorAction SilentlyContinue
    if (-not $listen) { throw 'mmWave Studio is not listening on TCP 2777. Run scripts\Start-Studio.ps1 and wait for it to finish loading.' }
}

function Invoke-RadarLua {
    param([Parameter(Mandatory = $true)][string]$File, [int]$ComPort = 0)
    $argList = @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', (Join-Path $RepoRoot 'scripts\Invoke-Studio.ps1'), '-LuaFile', $File)
    if ($ComPort -gt 0) { $argList += @('-ComPort', "$ComPort") }
    $output = & $Ps32 @argList 2>&1
    if ($LASTEXITCODE -ne 0) {
        $output | ForEach-Object { Write-Host $_ }
        throw "Studio Lua failed: $File (exit $LASTEXITCODE)"
    }
}

function Get-DcaJson {
    # Copy of dca\dca-direct.json with the IP addresses from the config.
    $template = Get-Content -LiteralPath (Join-Path $RepoRoot 'dca\dca-direct.json') -Raw | ConvertFrom-Json
    $c = $template.DCA1000Config
    $c.ethernetConfig.DCA1000IPAddress = $RadarConfig.DcaIp
    $c.ethernetConfigUpdate.DCA1000IPAddress = $RadarConfig.DcaIp
    $c.ethernetConfigUpdate.systemIPAddress = $RadarConfig.PcIp
    $out = Join-Path $RadarLogDir 'dca-current.json'
    $template | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $out -Encoding ASCII
    return $out
}

function Invoke-DcaConfig {
    # reset_fpga clears any held-back partial packet, then fpga mode and packet settings.
    # Studio 2.1.1's own CaptureCardConfig_EthInit throws a .NET exception, so TI's CLI is used.
    $json = Get-DcaJson
    $cliDir = Join-Path $RadarConfig.StudioRoot 'mmWaveStudio\PostProc'
    Push-Location $cliDir
    try {
        foreach ($c in 'reset_fpga', 'fpga', 'record') {
            & .\DCA1000EVM_CLI_Control.exe $c $json | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "DCA1000 CLI '$c' failed (exit $LASTEXITCODE). Check the Ethernet cable and DCA power." }
            if ($c -eq 'reset_fpga') { Start-Sleep -Seconds 2 }
        }
    } finally { Pop-Location }
}

function Start-RadarFirmware {
    # Reset the radar through the DCA, connect the UART, load BSS/MSS firmware into RAM, open SPI.
    # Needed after power-up, a DCA power cycle, an FPGA reload or a Studio restart.
    & (Join-Path $RepoRoot 'scripts\Reset-Radar.ps1') | Out-Null
    Start-Sleep -Seconds 2
    Invoke-RadarLua -File (Join-Path $RadarLuaDir 'connect-direct.lua') -ComPort (Get-RadarComPort)
    Invoke-RadarLua -File (Join-Path $RadarLuaDir 'retry-startup.lua')
}
