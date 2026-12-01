<#
.SYNOPSIS
  Sets up a Windows 11 PC for the IWR6843AOP + DCA1000 millimeter-wave imaging project.

.DESCRIPTION
  Run it from Setup.cmd in the repository root (it asks for administrator rights).
  Every step can be re-run safely; finished steps are detected and skipped.

    1. Folders, and unblocks the repository's script files (needed after a ZIP download)
    2. Python 3.10-3.12 (installs 3.11 with winget if none is found) and a .venv with requirements.txt
    3. MATLAB Runtime R2015aSP1 (8.5.1, 32-bit) and TI mmWave Studio 02.01.01.00
       (runs installers placed in .\installers; the license screens are left to you)
    4. FTDI drivers for the DCA1000 (shipped inside mmWave Studio)
    5. Dedicated radar Ethernet: 192.168.33.30/24, no gateway, plus one inbound firewall rule
       for UDP 4096/4098 from the DCA1000 only
    6. config\radar.json and working copies of the taught-object data
    7. A readiness check of software, USB devices, network and the DCA1000

  -CheckOnly runs step 7 only and changes nothing.

.EXAMPLE
  .\Setup.cmd
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File setup\Setup-RadarPC.ps1 -AdapterName "Ethernet 2"
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File setup\Setup-RadarPC.ps1 -CheckOnly
#>
[CmdletBinding()]
param(
    [string]$AdapterName = '',          # network adapter wired to the DCA1000 (auto-detected if empty)
    [string]$PythonExe = '',            # use this python.exe instead of searching
    [string]$InstallerDir = '',         # where TI / MATLAB installers are looked for (default .\installers)
    [switch]$DownloadMatlabRuntime,     # download the MATLAB Runtime installer from MathWorks (about 690 MB)
    [switch]$SkipPython,
    [switch]$SkipTiSoftware,
    [switch]$SkipDrivers,
    [switch]$SkipNetwork,
    [switch]$NoShortcuts,               # do not create the desktop shortcuts
    [switch]$Unattended,                # no prompts or interactive installers (used by Ansible)
    [switch]$CheckOnly,                 # report only, change nothing
    [switch]$Json,                      # with -CheckOnly: print the report as JSON only
    [switch]$PauseAtEnd
)
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $InstallerDir) { $InstallerDir = Join-Path $RepoRoot 'installers' }
$MatlabUrl = 'https://ssd.mathworks.com/supportfiles/downloads/R2015a/deployment_files/R2015aSP1/installers/win32/MCR_R2015aSP1_win32_installer.exe'
$MatlabSha256 = 'BB3E37DCC635C8AA3484D47DAE764C544BEED1B030649E5CB1E0F0120AD51ED0'
$StudioPage = 'https://www.ti.com/tool/MMWAVE-STUDIO'

function Write-Step([string]$text) { if (-not $Json) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan } }
function Write-Info([string]$text) { if (-not $Json) { Write-Host "   $text" } }
function Write-Warn([string]$text) { if (-not $Json) { Write-Host "   $text" -ForegroundColor Yellow } }

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# ---------------------------------------------------------------- elevation
if (-not $CheckOnly -and -not (Test-Admin)) {
    if ($Unattended) { throw 'Run this script from an elevated (administrator) session.' }
    Write-Host 'Administrator rights are needed for drivers, network and firewall. Asking Windows...'
    $argText = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -PauseAtEnd"
    foreach ($kv in $PSBoundParameters.GetEnumerator()) {
        if ($kv.Value -is [System.Management.Automation.SwitchParameter]) { if ($kv.Value) { $argText += " -$($kv.Key)" } }
        else { $argText += " -$($kv.Key) `"$($kv.Value)`"" }
    }
    Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -Verb RunAs -ArgumentList $argText
    return
}

$RadarConfig = [ordered]@{}
foreach ($name in 'radar.defaults.json', 'radar.json') {
    $path = Join-Path $RepoRoot "config\$name"
    if (Test-Path -LiteralPath $path) {
        $obj = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
        foreach ($prop in $obj.PSObject.Properties) { $RadarConfig[$prop.Name] = $prop.Value }
    }
}
if ($AdapterName) { $RadarConfig.AdapterName = $AdapterName }
$StudioExe = Join-Path $RadarConfig.StudioRoot 'mmWaveStudio\RunTime\mmWaveStudio.exe'
$McrDir = Join-Path $RadarConfig.MatlabRuntimeRoot 'runtime\win32'

# ---------------------------------------------------------------- helpers
function Invoke-Quiet([scriptblock]$Block) {
    # Runs a native program with its stderr discarded. Windows PowerShell 5.1 turns redirected
    # stderr lines into errors, which would stop this script under ErrorActionPreference = Stop.
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $Block 2>$null } finally { $ErrorActionPreference = $old }
}

function Get-PythonVersion([string]$exe) {
    try {
        $v = Invoke-Quiet { & $exe -c "import sys; print('%d.%d' % sys.version_info[:2])" }
        if ($LASTEXITCODE -eq 0 -and $v -match '^3\.(\d+)$') { return [version]"$v" }
    } catch { }
    return $null
}

function Find-Python {
    $candidates = New-Object System.Collections.Generic.List[string]
    if ($PythonExe) { $candidates.Add($PythonExe) }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($line in (Invoke-Quiet { & $py.Source -0p 2>&1 | ForEach-Object { "$_" } })) {
            if ($line -match '(?<path>[A-Za-z]:\\.+python\.exe)\s*$') { $candidates.Add($Matches.path.Trim()) }
        }
    }
    foreach ($ver in '311', '310', '312') {
        $candidates.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python$ver\python.exe"))
        $candidates.Add((Join-Path $env:ProgramFiles "Python$ver\python.exe"))
    }
    $onPath = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($onPath) { $candidates.Add($onPath.Source) }
    foreach ($c in $candidates) {
        if (-not $c -or $c -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $c)) { continue }
        $v = Get-PythonVersion $c
        if ($v -and $v -ge [version]'3.10' -and $v -le [version]'3.12') { return $c }
    }
    return $null
}

function Find-RadarAdapter {
    if ($RadarConfig.AdapterName) {
        $a = Get-NetAdapter -Name $RadarConfig.AdapterName -ErrorAction SilentlyContinue
        if (-not $a) { throw "Network adapter '$($RadarConfig.AdapterName)' was not found." }
        return $a
    }
    $has = Get-NetIPAddress -IPAddress $RadarConfig.PcIp -ErrorAction SilentlyContinue
    if ($has) { return Get-NetAdapter -InterfaceIndex $has.InterfaceIndex }
    $wired = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object {
        $_.PhysicalMediaType -notmatch '802\.11|Wireless|BlueTooth' -and
        $_.InterfaceDescription -notmatch 'Virtual|VPN|Bluetooth|Hyper-V|VirtualBox|VMware|TAP|AnyConnect|Wi-?Fi|Wireless'
    })
    $free = @($wired | Where-Object { -not (Get-NetRoute -InterfaceIndex $_.ifIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue) })
    $up = @($free | Where-Object { $_.Status -eq 'Up' })
    if ($up.Count -eq 1) { return $up[0] }
    if ($free.Count -eq 1) { return $free[0] }
    if ($free.Count -eq 0) { throw 'No wired Ethernet adapter without an Internet gateway was found. Plug in the DCA1000 cable (or a USB Ethernet adapter) and re-run, or pass -AdapterName.' }
    if ($Unattended) { throw "Several wired adapters found ($($free.Name -join ', ')). Pass -AdapterName." }
    Write-Info 'Several wired adapters were found. Power the DCA1000 so its link comes up, or pick one:'
    for ($i = 0; $i -lt $free.Count; $i++) { Write-Info ("  [{0}] {1}  ({2}, {3})" -f $i, $free[$i].Name, $free[$i].InterfaceDescription, $free[$i].Status) }
    $pick = Read-Host '   Number of the adapter cabled to the DCA1000'
    return $free[[int]$pick]
}

function Invoke-Installer([string]$label, [string]$pattern) {
    $file = Get-ChildItem -LiteralPath $InstallerDir -Filter $pattern -File -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $file) { return $false }
    if ($Unattended) { Write-Warn "$label installer found but -Unattended is set; run $($file.FullName) by hand."; return $false }
    Write-Info "Running $($file.Name). Accept the license and keep the default install folder."
    $p = Start-Process -FilePath $file.FullName -PassThru -Wait
    Write-Info "$label installer exited with code $($p.ExitCode)."
    return $true
}

# ---------------------------------------------------------------- readiness check
function Get-Readiness {
    $ports = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match '\(COM\d+\)' })
    $ftdi = @($ports | Where-Object { $_.Name -match 'AR-DevPack' -and $_.Status -eq 'OK' })
    $cp = @($ports | Where-Object { $_.Name -match 'CP210\d.*Enhanced' -and $_.Status -eq 'OK' })
    $ipRow = Get-NetIPAddress -IPAddress $RadarConfig.PcIp -ErrorAction SilentlyContinue
    $adapter = if ($ipRow) { Get-NetAdapter -InterfaceIndex $ipRow.InterfaceIndex } else { $null }
    $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    $pkgOk = $false
    if (Test-Path -LiteralPath $venvPy) {
        Invoke-Quiet { & $venvPy -c "import numpy, scipy, matplotlib, tkinter" 2>$null }
        $pkgOk = ($LASTEXITCODE -eq 0)
    }
    $fw = Get-NetFirewallRule -Name 'TI-DCA1000-Dedicated-Ethernet-UDP' -ErrorAction SilentlyContinue
    $dca = [ordered]@{ attempted = $false; passed = $false; detail = '' }
    $busy = @(Get-NetUDPEndpoint -LocalPort 4096 -ErrorAction SilentlyContinue).Count -gt 0
    if ($adapter -and $adapter.Status -eq 'Up' -and -not $busy) {
        $dca.attempted = $true
        $udp = $null
        try {
            $udp = [Net.Sockets.UdpClient]::new([Net.IPEndPoint]::new([Net.IPAddress]::Parse($RadarConfig.PcIp), 4096))
            $udp.Client.ReceiveTimeout = 2500
            [byte[]]$req = 0x5A, 0xA5, 0x0E, 0, 0, 0, 0xAA, 0xEE
            $null = $udp.Send($req, $req.Length, $RadarConfig.DcaIp, 4096)
            $remote = [Net.IPEndPoint]::new([Net.IPAddress]::Any, 0)
            $r = $udp.Receive([ref]$remote)
            $dca.passed = ($r.Length -eq 8 -and $r[0] -eq 0x5A -and $r[1] -eq 0xA5 -and $r[2] -eq 0x0E -and $r[6] -eq 0xAA -and $r[7] -eq 0xEE)
            $word = [int]$r[4] -bor ([int]$r[5] -shl 8)
            $dca.detail = 'FPGA version {0}.{1}' -f ($word -band 0x7F), (($word -shr 7) -band 0x7F)
        } catch { $dca.detail = $_.Exception.Message } finally { if ($udp) { $udp.Dispose() } }
    } elseif ($busy) { $dca.detail = 'skipped: UDP 4096 is in use (a viewer or capture is running)' }
    else { $dca.detail = 'skipped: radar adapter is not up' }

    $checks = [ordered]@{
        windows_11              = [Environment]::OSVersion.Version.Build -ge 22000
        python_environment      = $pkgOk
        matlab_runtime_851_x86  = Test-Path -LiteralPath $McrDir
        mmwave_studio_0201      = Test-Path -LiteralPath $StudioExe
        dca_cli_present         = Test-Path -LiteralPath (Join-Path $RadarConfig.StudioRoot 'mmWaveStudio\PostProc\DCA1000EVM_CLI_Control.exe')
        radar_ip_configured     = [bool]$ipRow
        radar_link_up           = [bool]($adapter -and $adapter.Status -eq 'Up')
        firewall_rule           = [bool]$fw
        dca_usb_4_ftdi_ports    = $ftdi.Count -eq 4
        radar_uart_cp2105       = $cp.Count -eq 1
        dca_ethernet_reply      = $dca.passed
    }
    [ordered]@{
        observed_at   = (Get-Date).ToString('o')
        repo_root     = $RepoRoot
        checks        = $checks
        all_passed    = @($checks.Values | Where-Object { -not $_ }).Count -eq 0
        adapter       = $(if ($adapter) { "$($adapter.Name) ($($adapter.InterfaceDescription), $($adapter.Status))" } else { $null })
        radar_uart    = $(if ($cp) { $cp[0].Name } else { $null })
        dca_query     = $dca
        note          = 'This checks prerequisites only. It does not start the radar or capture ADC data.'
    }
}

function Show-Readiness($report) {
    $hints = @{
        windows_11             = 'Tested on Windows 11 only.'
        python_environment     = 'Re-run the setup (Setup.cmd or MmwaveRadarSetup.exe) without -SkipPython.'
        matlab_runtime_851_x86 = 'Put MCR_R2015aSP1_win32_installer.exe in .\installers (or use -DownloadMatlabRuntime) and re-run the setup.'
        mmwave_studio_0201     = "Download mmWave Studio 02.01.01.00 from $StudioPage, put the installer in .\installers and re-run."
        dca_cli_present        = 'Comes with mmWave Studio; reinstall Studio if missing.'
        radar_ip_configured    = 'Re-run the setup (Setup.cmd or MmwaveRadarSetup.exe) without -SkipNetwork (pass -AdapterName if several adapters exist).'
        radar_link_up          = 'Connect the DCA1000 Ethernet cable and power the DCA1000 (5 V jack, SW3 on the DC-jack side).'
        firewall_rule          = 'Re-run the setup (Setup.cmd or MmwaveRadarSetup.exe) without -SkipNetwork.'
        dca_usb_4_ftdi_ports   = 'Connect DCA1000 J1 (RADAR_FTDI) by USB; leave J4 unplugged. Re-run the setup (Setup.cmd or MmwaveRadarSetup.exe) for the FTDI driver.'
        radar_uart_cp2105      = 'Connect the micro-USB next to the antenna on the IWR6843AOP board. If it shows with a warning, install the Silicon Labs CP210x VCP driver.'
        dca_ethernet_reply     = 'Check DCA power, cable and the SW2 switch settings in docs\01-hardware-setup.md.'
    }
    Write-Step 'Readiness'
    foreach ($kv in $report.checks.GetEnumerator()) {
        if ($kv.Value) { Write-Host ('   [ OK ] {0}' -f $kv.Key) -ForegroundColor Green }
        else { Write-Host ('   [FAIL] {0}  ->  {1}' -f $kv.Key, $hints[$kv.Key]) -ForegroundColor Red }
    }
    if ($report.adapter) { Write-Info "Radar adapter: $($report.adapter)" }
    if ($report.radar_uart) { Write-Info "Radar UART:    $($report.radar_uart)" }
    Write-Info "DCA1000 query: $($report.dca_query.detail)"
    if ($report.all_passed) { Write-Host '   Ready. Next: the "Radar Demo" desktop shortcut, or scripts\Start-Demo.ps1' -ForegroundColor Green }
}

if ($CheckOnly) {
    $report = Get-Readiness
    if ($Json) { $report | ConvertTo-Json -Depth 6 } else { Show-Readiness $report }
    return
}

New-Item -ItemType Directory -Force (Join-Path $RepoRoot 'logs') | Out-Null
Start-Transcript -Path (Join-Path $RepoRoot ('logs\setup-'+ (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')) -Force | Out-Null
try {
    # ------------------------------------------------------------ 1. folders
    Write-Step '1. Folders'
    foreach ($d in 'logs', 'captures', 'data', 'installers') { New-Item -ItemType Directory -Force (Join-Path $RepoRoot $d) | Out-Null }
    New-Item -ItemType Directory -Force 'C:\ti\radar_demo_captures' | Out-Null   # fileBasePath used by the DCA CLI config
    Get-ChildItem -LiteralPath $RepoRoot -Recurse -File -Include *.ps1, *.psm1, *.cmd, *.py, *.lua | Unblock-File
    if ([Environment]::OSVersion.Version.Build -lt 22000) { Write-Warn 'This is not Windows 11. The project was only tested on Windows 11.' }
    Write-Info "Repository: $RepoRoot"

    # ------------------------------------------------------------ 2. python
    if (-not $SkipPython) {
        Write-Step '2. Python environment'
        $base = Find-Python
        if (-not $base) {
            $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
            if (-not $winget) { throw 'Python 3.10-3.12 not found and winget is unavailable. Install Python 3.11 (64-bit) from python.org and re-run the setup.' }
            Write-Info 'Installing Python 3.11 with winget...'
            $wargs = @('install', '--id', 'Python.Python.3.11', '-e', '--source', 'winget')
            if ($Unattended) { $wargs += @('--silent', '--accept-package-agreements', '--accept-source-agreements') }
            & $winget.Source @wargs
            $base = Find-Python
            if (-not $base) { throw 'Python install did not produce a usable python.exe. Install Python 3.11 from python.org and re-run the setup.' }
        }
        Write-Info "Base Python: $base ($(Get-PythonVersion $base))"
        $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $venvPy)) {
            & $base -m venv (Join-Path $RepoRoot '.venv')
            if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv' }
        }
        Write-Info 'Installing Python packages (about 100 MB on the first run; this can take several minutes).'
        Write-Info 'Keep this window open until the readiness report appears.'
        & $venvPy -m pip install --disable-pip-version-check -q --upgrade pip
        & $venvPy -m pip install --disable-pip-version-check --progress-bar on -r (Join-Path $RepoRoot 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw 'pip install -r requirements.txt failed' }
        Invoke-Quiet { & $venvPy -c "import tkinter" 2>$null }
        if ($LASTEXITCODE -ne 0) { Write-Warn 'tkinter is missing; the live viewer needs it. Reinstall Python with the Tcl/Tk option.' }
        Write-Info 'Python packages installed in .venv'
    }

    # ------------------------------------------------------------ 3. TI software
    if (-not $SkipTiSoftware) {
        Write-Step '3. MATLAB Runtime 8.5.1 (32-bit) and mmWave Studio 02.01.01.00'
        if (Test-Path -LiteralPath $McrDir) { Write-Info 'MATLAB Runtime 8.5.1 x86: installed' }
        else {
            $mcrFile = Join-Path $InstallerDir 'MCR_R2015aSP1_win32_installer.exe'
            if (-not (Test-Path -LiteralPath $mcrFile) -and $DownloadMatlabRuntime) {
                Write-Info "Downloading the MATLAB Runtime installer from MathWorks (about 690 MB)..."
                Start-BitsTransfer -Source $MatlabUrl -Destination $mcrFile
            }
            if (Test-Path -LiteralPath $mcrFile) {
                $hash = (Get-FileHash -LiteralPath $mcrFile -Algorithm SHA256).Hash
                if ($hash -ne $MatlabSha256) { throw "MATLAB Runtime installer hash mismatch ($hash). Delete it and download again." }
                [void](Invoke-Installer 'MATLAB Runtime' 'MCR_R2015aSP1_win32_installer.exe')
            } else {
                Write-Warn 'MATLAB Runtime 8.5.1 (32-bit) is missing. Re-run with -DownloadMatlabRuntime, or place'
                Write-Warn "MCR_R2015aSP1_win32_installer.exe in $InstallerDir (source: $MatlabUrl)."
            }
        }
        if (Test-Path -LiteralPath $StudioExe) { Write-Info 'mmWave Studio 02.01.01.00: installed' }
        elseif (-not (Invoke-Installer 'mmWave Studio' 'mmwave_studio_02_01_01_00*.exe')) {
            Write-Warn "mmWave Studio 02.01.01.00 is missing. Download it from $StudioPage (TI account needed),"
            Write-Warn "put the installer in $InstallerDir and re-run Setup.cmd."
        }
    }

    # ------------------------------------------------------------ 4. drivers
    if (-not $SkipDrivers) {
        Write-Step '4. FTDI driver for the DCA1000'
        $ftdiDir = Join-Path $RadarConfig.StudioRoot 'ftdi'
        if (Test-Path -LiteralPath (Join-Path $ftdiDir 'ftdibus.inf')) {
            foreach ($inf in 'ftdibus.inf', 'ftdiport.inf') {
                & pnputil.exe /add-driver (Join-Path $ftdiDir $inf) /install | Out-Null
                if ($LASTEXITCODE -notin @(0, 259, 3010)) { Write-Warn "pnputil returned $LASTEXITCODE for $inf" }
            }
            & pnputil.exe /scan-devices | Out-Null
            Write-Info 'FTDI driver package added (DCA1000 J1 shows as 4 "AR-DevPack-EVM-012" COM ports).'
        } else { Write-Warn 'mmWave Studio is not installed yet, so its FTDI driver is not available. Re-run after installing Studio.' }
        $bad = @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match 'CP210|CP2105' -and $_.Status -ne 'OK' })
        if ($bad) { Write-Warn 'A CP210x device has a driver problem. Install the Silicon Labs CP210x Universal Windows Driver.' }
    }

    # ------------------------------------------------------------ 5. network
    if (-not $SkipNetwork) {
        Write-Step '5. Dedicated radar Ethernet'
        $adapter = Find-RadarAdapter
        $RadarConfig.AdapterName = $adapter.Name
        Write-Info "Adapter: $($adapter.Name) ($($adapter.InterfaceDescription), $($adapter.Status))"
        if (Get-NetRoute -InterfaceIndex $adapter.ifIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue) {
            throw "Adapter '$($adapter.Name)' has a default gateway, so it looks like an Internet connection. Use a different port or pass -AdapterName."
        }
        $current = @(Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue)
        if ($current.IPAddress -contains $RadarConfig.PcIp) { Write-Info "$($RadarConfig.PcIp) already set." }
        else {
            $others = @($current | Where-Object { $_.IPAddress -notlike '169.254.*' })
            if ($others -and -not $PSBoundParameters.ContainsKey('AdapterName')) {
                throw "Adapter '$($adapter.Name)' already has $($others.IPAddress -join ', '). If this really is the radar port, re-run with -AdapterName `"$($adapter.Name)`" to replace it."
            }
            $backup = Join-Path $RepoRoot "logs\network-before-$($adapter.ifIndex).json"
            [pscustomobject]@{
                Adapter   = $adapter | Select-Object Name, InterfaceDescription, MacAddress, ifIndex
                Interface = Get-NetIPInterface -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 | Select-Object Dhcp, InterfaceMetric
                Addresses = $current | Select-Object IPAddress, PrefixLength, PrefixOrigin
            } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $backup
            Write-Info "Previous settings saved to $backup"
            Set-NetIPInterface -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -Dhcp Disabled
            $current | Where-Object { $_.IPAddress -ne $RadarConfig.PcIp } |
                Remove-NetIPAddress -Confirm:$false -ErrorAction SilentlyContinue
            try {
                New-NetIPAddress -InterfaceIndex $adapter.ifIndex -IPAddress $RadarConfig.PcIp -PrefixLength 24 -AddressFamily IPv4 | Out-Null
            } catch {
                # Fallback that also works while the cable is unplugged.
                & netsh.exe interface ipv4 set address name="$($adapter.Name)" static $RadarConfig.PcIp 255.255.255.0 | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "Could not set $($RadarConfig.PcIp) on $($adapter.Name): $($_.Exception.Message)" }
            }
            Write-Info "Set $($RadarConfig.PcIp)/24 on $($adapter.Name). No gateway or DNS added."
        }
        $ruleName = 'TI-DCA1000-Dedicated-Ethernet-UDP'
        Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
        New-NetFirewallRule -Name $ruleName -DisplayName 'TI DCA1000 capture on dedicated Ethernet' `
            -Direction Inbound -Action Allow -Protocol UDP -LocalPort 4096, 4098 `
            -LocalAddress $RadarConfig.PcIp -RemoteAddress $RadarConfig.DcaIp `
            -InterfaceAlias $adapter.Name -Profile Any | Out-Null
        Write-Info "Firewall: inbound UDP 4096/4098 allowed from $($RadarConfig.DcaIp) on $($adapter.Name) only."
    }

    # ------------------------------------------------------------ 6. config and data
    Write-Step '6. Config and data'
    $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    $out = [ordered]@{
        StudioRoot        = $RadarConfig.StudioRoot
        MatlabRuntimeRoot = $RadarConfig.MatlabRuntimeRoot
        PcIp              = $RadarConfig.PcIp
        DcaIp             = $RadarConfig.DcaIp
        AdapterName       = $RadarConfig.AdapterName
        RadarComPort      = [int]$RadarConfig.RadarComPort
        PythonExe         = $(if (Test-Path -LiteralPath $venvPy) { $venvPy } else { [string]$RadarConfig.PythonExe })
    }
    $out | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $RepoRoot 'config\radar.json') -Encoding UTF8
    Write-Info 'Wrote config\radar.json'
    foreach ($f in 'material-calibration.json', 'object-models.json') {
        $dst = Join-Path $RepoRoot "data\$f"
        if (-not (Test-Path -LiteralPath $dst)) {
            Copy-Item -LiteralPath (Join-Path $RepoRoot "data\demo\$f") -Destination $dst
            Write-Info "data\$f created from the demo copy (re-teach on new hardware for best results)"
        }
    }

    # ------------------------------------------------------------ desktop shortcuts
    if (-not $NoShortcuts -and -not $Unattended) {
        $desktop = [Environment]::GetFolderPath('Desktop')
        $psExe = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $shell = New-Object -ComObject WScript.Shell
        $links = @(
            @{ Name = 'Radar Demo'; Args = "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$RepoRoot\scripts\Start-Demo.ps1`""
               Desc = 'Start mmWave Studio, load the radar firmware and open the live viewer' },
            @{ Name = 'Radar Setup Check'; Args = "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$RepoRoot\setup\Setup-RadarPC.ps1`" -CheckOnly"
               Desc = 'Check software, USB devices, network and the DCA1000' }
        )
        foreach ($l in $links) {
            $lnk = $shell.CreateShortcut((Join-Path $desktop "$($l.Name).lnk"))
            $lnk.TargetPath = $psExe
            $lnk.Arguments = $l.Args
            $lnk.WorkingDirectory = $RepoRoot
            $lnk.Description = $l.Desc
            $lnk.Save()
        }
        Write-Info 'Desktop shortcuts: "Radar Demo" and "Radar Setup Check"'
    }
} finally {
    Stop-Transcript | Out-Null
}

# ---------------------------------------------------------------- 7. readiness
$report = Get-Readiness
$report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $RepoRoot 'logs\setup-report.json') -Encoding UTF8
Show-Readiness $report
Write-Host ''
Write-Host 'Hardware reminders (see docs\01-hardware-setup.md):' -ForegroundColor Cyan
Write-Host '   DCA1000 SW2.5 on SW_CONFIG and SW2.3 on AR1642_MODE (read the silkscreen labels).'
Write-Host '   AOP J11 (DCA_CONN) plugged onto DCA1000 J3. AOP S1.4 ON, S1.1/S1.3/S3 OFF.'
Write-Host '   DCA1000 J4 (FPGA_JTAG) unplugged. SW3 on the DC-jack side.'
if ($PauseAtEnd) { Read-Host 'Press Enter to close' | Out-Null }
