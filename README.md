# Millimeter-Wave Imaging System (Team 26)

Raw-data radar pipeline for a TI IWR6843AOP (60 GHz) radar and a DCA1000EVM capture card. The project streams raw ADC samples over Ethernet, checks every packet, and runs a live viewer. The viewer detects objects in a 30 cm contact zone, measures how strongly they reflect, and recognizes three taught objects (a metal knife, a plastic ruler and a hand). The repository also contains the simulated imaging and classification model used in the demo video, and an experimental hand-scan imager.

This is the version used for the three-object demo video.

## What works today

| Part | Status |
|---|---|
| Raw ADC capture over the DCA1000 | Working. 91-frame captures arrive complete (8,192 of 8,192 packets, no gaps). 3-TX MIMO also works (24,576 of 24,576). |
| Live viewer (contact zone, direction, lidar-style points) | Working. 60 s / 1,200 frames streamed with zero packet loss. |
| Reflectivity meter (calibrated against a foil plate) | Working. Self-check on the plate reads 1.00. |
| Three-object recognition (knife, ruler, hand) | Working on the objects it was taught. Not a general metal detector. |
| Image reconstruction and metal/non-metal model | Simulation only, using this radar's real parameters. |
| Tracked hand scan (2-D image from real data) | Experimental. Validated on simulated scans only. |
| XY scanner from the proposal | Not built yet. |

## Hardware

- TI IWR6843AOPEVM (Rev G), plugged directly onto a TI DCA1000EVM (no MMWAVEICBOOST)
- 5 V / 2.5 A power supply for the DCA1000
- Two USB cables (DCA1000 J1 and the AOP micro-USB) and one Ethernet cable to the PC
- A Windows 11 PC with a free wired Ethernet port (a USB Ethernet adapter works)

The exact connections and switch positions are in [docs/01-hardware-setup.md](docs/01-hardware-setup.md). Two DIP switches on the DCA1000 were the reason the project received zero data for weeks, so read that page before powering anything.

## Quick start

### Option A: setup program (easiest)

1. Download `MmwaveRadarSetup.exe` from the [latest release](../../releases/latest).
2. Optional: put the mmWave Studio 02.01.01.00 installer from TI in the same folder as the exe. It needs a free TI account, so the setup cannot download it for you.
3. Plug in the hardware and run `MmwaveRadarSetup.exe`. Windows SmartScreen will warn that the program is unsigned; click "More info", then "Run anyway". Accept the administrator prompt.
4. Pick the install folder (default `C:\mmwave-imaging-system`). The program extracts the project, offers to download the MATLAB Runtime, runs the vendor installers, and then does everything described in option B.
5. Double-click **Radar Demo** on the desktop.

Running the exe again updates the project files and repeats any unfinished steps. Your taught objects, calibration, logs and captures are kept.

### Option B: from the repository

1. Clone the repository (or download the ZIP and extract it).
2. Put the two vendor installers in the `installers` folder if this PC does not have them yet:
   - `MCR_R2015aSP1_win32_installer.exe` (MATLAB Runtime 8.5.1, 32-bit). The setup can download this one for you with `-DownloadMatlabRuntime`.
   - The mmWave Studio 02.01.01.00 installer from TI (needs a free TI account).
3. Plug in the hardware, then double-click `Setup.cmd`. Accept the administrator prompt. The setup:
   - installs Python if needed and builds a `.venv`;
   - runs the two installers;
   - installs the FTDI driver;
   - sets the radar Ethernet port to 192.168.33.30;
   - adds one firewall rule;
   - ends with a readiness report.
4. Start the demo:

```powershell
.\scripts\Start-Demo.ps1
```

This opens mmWave Studio, loads the radar firmware, and starts the live viewer. The full walkthrough, including calibration and teaching the three objects, is in [docs/03-running-the-demo.md](docs/03-running-the-demo.md).

To check a PC without changing anything:

```powershell
.\Setup.cmd -CheckOnly
```

## Repository layout

| Path | Contents |
|---|---|
| `Setup.cmd`, `setup/` | One-step Windows 11 setup and readiness check |
| `scripts/` | PowerShell entry points: `Start-Demo`, `Start-Studio`, `Start-LiveView`, `Capture-Direct`, DCA checks |
| `lua/` | mmWave Studio Lua scripts (radar connect, firmware, chirp configuration) |
| `python/` | Live viewer, UDP receiver, capture analysis, object location picture |
| `dca/` | DCA1000 CLI configuration |
| `data/demo/` | Plate calibration and the three taught objects from the demo session |
| `model/` | Simulated scan, range-migration reconstruction and the metal/non-metal classifier, with result images |
| `samples/` | One verified real capture (91 frames) for offline testing |
| `experimental/hand_scan/` | Tracked hand-scan imager (simulation-validated) |
| `ansible/` | Playbook that runs the same setup on a remote Windows PC |
| `docs/` | Full documentation |

## Documentation

1. [Hardware setup](docs/01-hardware-setup.md)
2. [Software setup](docs/02-software-setup.md)
3. [Running the demo](docs/03-running-the-demo.md)
4. [How it works](docs/04-how-it-works.md)
5. [Troubleshooting and project history](docs/05-troubleshooting.md)
6. [Demo video plan](docs/06-demo-video.md)
7. [Experimental hand scan](experimental/hand_scan/README.md)
8. [Ansible playbook](ansible/README.md)

## Try it without hardware

```powershell
.\.venv\Scripts\python.exe python\analyze-capture.py samples\direct_real_91f_1623.bin
.\.venv\Scripts\python.exe model\model_reconstruction.py
```

The first plots the range profile, range-Doppler map and phase of a real capture. The second regenerates the simulated reconstruction, the classifier and the video frames in `model/` (about a minute).
