# 2. Software setup

## Setup program

`MmwaveRadarSetup.exe` is attached to each GitHub release. It contains the whole repository. It asks for an install folder (default `C:\mmwave-imaging-system`), extracts the files there, and runs the same `Setup-RadarPC.ps1` described below.

On top of that, it:

- uses vendor installers found in the same folder as the exe;
- offers to download the MATLAB Runtime if it is missing;
- creates the **Radar Demo** and **Radar Setup Check** shortcuts on the desktop.

| Command line | Use |
|---|---|
| `MmwaveRadarSetup.exe --dir D:\radar` | Install somewhere else |
| `MmwaveRadarSetup.exe --yes` | Use the defaults; no questions, no pause at the end |
| `MmwaveRadarSetup.exe -AdapterName "Ethernet 2"` | Any other option is passed on to `Setup-RadarPC.ps1` |

The exe is not code-signed, so SmartScreen warns about it ("More info", then "Run anyway"). Each release lists the file's SHA-256 so you can check the download. To build it yourself from the repository:

```powershell
.\installer\Build-Installer.ps1        # writes dist\MmwaveRadarSetup.exe
```

The build uses the C# compiler that comes with Windows, so nothing has to be installed.

## Automatic setup from the repository

Double-click `Setup.cmd` in the repository root, or run it from a terminal:

```powershell
.\Setup.cmd
```

It asks for administrator rights once. You can run it again at any time; steps that are already done are skipped. A log is written to `logs\setup-<date>.log` and the final report to `logs\setup-report.json`.

| Step | What it does |
|---|---|
| 1. Folders | Creates `logs`, `captures`, `data`, `installers` and `C:\ti\radar_demo_captures`. Unblocks the script files, which Windows blocks when they come from a downloaded ZIP. |
| 2. Python | Looks for Python 3.10, 3.11 or 3.12. If none is found, installs 3.11 with `winget`. Creates `.venv` and installs `requirements.txt`. |
| 3. Vendor software | Checks for the MATLAB Runtime 8.5.1 (32-bit) and mmWave Studio 02.01.01.00. If one is missing and its installer is in `installers\`, it starts that installer for you to click through. |
| 4. Drivers | Adds the FTDI driver that ships with mmWave Studio. This is what makes DCA1000 J1 show up as four `AR-DevPack-EVM-012` ports. |
| 5. Network | Finds the wired adapter without an Internet gateway (preferring the one whose link is up), saves its old settings, and sets 192.168.33.30/24 with no gateway. It then adds the single firewall rule. It refuses to touch an adapter that has a default gateway, and it refuses to replace an existing address unless you name the adapter yourself. |
| 6. Config | Writes `config\radar.json` and copies the demo calibration and taught objects into `data\`. |
| 7. Readiness | Checks software, Python packages, IP address, link, firewall rule, both USB devices, and asks the DCA1000 for its FPGA version. |

### Options

| Option | Use |
|---|---|
| `-AdapterName "Ethernet 2"` | Pick the radar adapter yourself (needed when several wired ports exist) |
| `-DownloadMatlabRuntime` | Download the MATLAB Runtime installer from MathWorks (about 690 MB). Its SHA-256 is checked. |
| `-CheckOnly` | Only print the readiness report. Changes nothing and needs no admin rights. |
| `-SkipPython`, `-SkipTiSoftware`, `-SkipDrivers`, `-SkipNetwork` | Skip a step |
| `-PythonExe <path>` | Use a specific Python instead of searching |
| `-Unattended` | No prompts and no interactive installers. Used by the Ansible playbook. |
| `-NoShortcuts` | Do not create the desktop shortcuts |

## Vendor software

These two cannot be redistributed in this repository.

| Software | Where to get it | Installs to |
|---|---|---|
| MATLAB Runtime R2015aSP1 (8.5.1), **32-bit** | MathWorks, or `Setup.cmd -DownloadMatlabRuntime` | `C:\Program Files (x86)\MATLAB\MATLAB Runtime\v851` |
| mmWave Studio 02.01.01.00 | ti.com/tool/MMWAVE-STUDIO (TI account) | `C:\ti\mmwave_studio_02_01_01_00` |

mmWave Studio needs this exact 32-bit runtime. A newer or 64-bit runtime will not work. The scripts put the runtime on the PATH of the Studio process only; the system PATH is never changed.

If Studio is installed somewhere else, edit `StudioRoot` in `config\radar.json`.

## Python packages

`requirements.txt` pins the versions that were tested: NumPy 1.26.4, SciPy 1.15.3, Matplotlib 3.10.3. It also pins OpenCV-contrib 4.11, which only the experimental hand scan uses. The live viewer also needs Tkinter, which comes with the normal python.org installer.

## Configuration file

`config\radar.defaults.json` holds the defaults and is tracked in Git. `config\radar.json` is written by the setup, is not tracked, and overrides the defaults.

| Key | Default | Meaning |
|---|---|---|
| `StudioRoot` | `C:\ti\mmwave_studio_02_01_01_00` | mmWave Studio install folder |
| `MatlabRuntimeRoot` | `C:\Program Files (x86)\MATLAB\MATLAB Runtime\v851` | MATLAB Runtime folder |
| `PcIp` / `DcaIp` | 192.168.33.30 / 192.168.33.180 | Radar network |
| `AdapterName` | filled by setup | Radar Ethernet adapter |
| `RadarComPort` | 0 | 0 = find the CP2105 Enhanced port automatically each time; set a number to force one |
| `PythonExe` | `.venv\Scripts\python.exe` | Python used by the scripts |

## Manual setup (if you cannot run the script)

1. Install the MATLAB Runtime 8.5.1 (32-bit), then mmWave Studio 02.01.01.00.
2. Install the FTDI driver: in an admin PowerShell, run `pnputil /add-driver C:\ti\mmwave_studio_02_01_01_00\ftdi\ftdibus.inf /install`, then the same for `ftdiport.inf`.
3. Install Python 3.11 (64-bit, with Tcl/Tk). Then, in the repository folder:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. Give the radar Ethernet port the static address 192.168.33.30, mask 255.255.255.0, with no gateway.
5. Add an inbound firewall rule for UDP 4096 and 4098 from 192.168.33.180.
6. Copy `data\demo\*.json` to `data\`.

## Scripts and execution policy

The scripts run with `-ExecutionPolicy RemoteSigned` for their own process only. If Windows refuses to run a `.ps1` after a ZIP download, re-run `Setup.cmd`; it unblocks the files. You can also run `Get-ChildItem -Recurse | Unblock-File` in the repository folder.
