# 5. Troubleshooting and project history

## Quick fixes

| Symptom | Fix |
|---|---|
| Setup readiness shows `radar_link_up` FAIL | DCA1000 not powered, or the Ethernet cable is in a different port than the one the setup configured. Re-run `Setup.cmd -AdapterName "<name>"`. |
| `dca_usb_4_ftdi_ports` FAIL | Plug in DCA1000 J1. If the ports show with a warning, re-run `Setup.cmd` after mmWave Studio is installed (the FTDI driver comes with Studio). |
| `radar_uart_cp2105` FAIL | Plug in the micro-USB next to the antenna on the AOP board. If Device Manager shows a warning on the CP2105, install the Silicon Labs CP210x driver. |
| `mmWave Studio is not listening on TCP 2777` | Run `scripts\Start-Studio.ps1` and wait. The first start after boot can take over a minute. |
| Studio pops up "ReadRegister failed with error -2", or the configuration hangs at `RfEnable` | SPI did not really open. Click OK, then run `scripts\Invoke-Studio.ps1` (in 32-bit PowerShell) with `lua\diagnostics\spi-check.lua`, or simply restart with `-Startup`. |
| Studio log says "Got 6 devices", "could not open device", or devices have blank names | Unplug DCA1000 J4 and close Lattice Diamond Programmer. If it persists, unplug and replug DCA1000 J1, then `scripts\Start-Studio.ps1 -Restart`, then start with `-Startup`. |
| Studio frozen | `scripts\Start-Studio.ps1 -Restart`, replug DCA1000 J1 if SPI is stuck, then `-Startup`. |
| After a DCA1000 power cycle or FPGA reload nothing works | The radar lost its RAM firmware. Start with `-Startup`. |
| Zero data packets | Check DCA1000 **SW2.5 = `SW_CONFIG`** and **SW2.3 = `AR1642_MODE`** against the printed labels. Check that the DONE LED is on and that `scripts\Check-DCA1000.ps1` reports version 2.8. |
| Capture is short by 256 bytes | Frame count is not a multiple of 91 (see [packet alignment](04-how-it-works.md#packet-alignment)). |
| Viewer says UNKNOWN for a taught object | The empty scene changed, or the object is at a different height or angle than when taught. Press `b`, then teach it a few more times. |
| Knife reads as glass or wood on the meter | Expected for small objects: a 2 cm blade fills only part of the beam. Tilt it slowly so a flat part faces the chip (the viewer uses the peak), or use the taught-object recognition. |
| `Address already in use` when starting the viewer | Another viewer or capture is still running and holding UDP 4096/4098. Close it. |

## Checking the network by hand

```powershell
.\scripts\Check-DCA1000.ps1                 # asks the DCA1000 for its FPGA version
.\scripts\Snapshot-Nic.ps1 -Label before    # adapter counters, run before and after a capture
```

If the counters do not increase during a capture, no data reached the PC, and the problem is on the radar or DCA side. If they increase but the receiver gets nothing, look at the firewall rule.

## History: from zero packets to complete captures

For a long time every capture received **zero ADC packets**, even though all control commands were acknowledged. The table lists what was tested, in order, before the cause was found.

| Hypothesis | Test | Result |
|---|---|---|
| Radar not chirping | Studio trace: frame start (0x100B) and frame end (0x100F) events at the expected spacing | The radar ran every frame |
| Wrong radar ADC or profile settings | Internal test source (a known pattern on the same LVDS path) | Still zero, so not the RF settings |
| UDP packet delay too short | 25 µs raised to 100 µs | Still zero |
| BOOST board, ribbon, BOOST switches | Rewired to AOP J11 directly on DCA1000 J3 | Still zero |
| Radar on the wrong connector | Checked J2 on the BOOST (correct for that mode) | Not the cause |
| DCA1000 power | 0.6 A adapter replaced by 2.5 A; SW3 confirmed | Still zero |
| PC network or firewall | Full read-only audit; the adapter counters showed no data frames arriving at all | Not the PC |
| Corrupted DCA1000 FPGA image | Lattice Programmer: SRAM erase, then flash verify against TI's V2.8 image | Byte-identical (checksum 0xF65D) |
| **DCA1000 SW2 switches** | Photo of the board compared against the silkscreen | **Root cause: SW2.5 was on `HW_CONFIG` and SW2.3 on `1243_MODE`.** After the fix: 720 of 720, then 8,192 of 8,192 packets. |

Lessons:

- Read DIP switch functions from the labels printed on the board, not from ON/OFF assumptions.
- In hardware-config mode the DCA1000 still acknowledges software configuration commands, which made a switch problem look like a data-path fault.

Other findings that are still useful:

- The board's factory flash holds a people-tracking demo that has no `lvdsStreamCfg`, so it can never stream raw ADC. Development mode (S1.4 ON) with Studio loading the firmware is required.
- Studio's own DCA1000 Ethernet init is broken in fresh sessions. The scripts use TI's CLI instead.
- Studio can be left with a stale SPI/FTDI session after DCA1000 power cycles, FPGA reloads or force-closing Studio. Use the recipes above.
- The DCA1000 never sends a final partial packet. This explained the last 256 missing bytes of the first good captures.
- When reprogramming or verifying the FPGA with Diamond Programmer, the port defaults to the radar's FTDI channel (FTUSB-0). The FPGA was on FTUSB-3, and the SPI flash verify only passed after erasing the SRAM first (TI's documented step 4).

## First verified results

| Capture | Result |
|---|---|
| `samples\direct_real_91f_1623.bin` | 11,927,552 bytes, 8,192 of 8,192 packets. ADC values -2000 to +1499, standard deviation 366, no clipping, all 4 RX consistent. Reflectors at about 0.15 to 0.3 m, 0.7 m, 2.1 to 2.3 m and 4.2 m (antenna facing up). Plot: `docs\images\direct_real_91f_1623.analysis.png`. |
| empty scene + object scene (3 TX) | Object detected at about 34 cm (held about 30 cm above the chip), about 35 dB above the empty scene, nearly straight overhead. Plot: `docs\images\object_scene.png`. |
| 3-TX pipeline check | 35,782,656 bytes, 24,576 of 24,576 packets, all three TX at similar power |
| Live viewer, 60 s | 1,200 frames, zero lost packets |

## References

- TI SWRU546E, *60GHz mmWave Sensor EVMs*. BOOST Table 2-1; AOP Rev G sections 4.6 to 4.8, Figs. 4-8, 4-14, 4-15 and 4-17.
- TI SPRUIJ4A, *DCA1000EVM Data Capture Card User's Guide*. Tables 1 and 6 to 10; section 9 covers FPGA programming.
- TI *DCA1000EVM CLI Software User Guide* (in the mmWave Studio install, `ReferenceCode\DCA1000\Docs`).
- TI *DCA1000 Debugging Handbook*.
- mmWave Studio 2.1.1 User Guide and `Scripts\DataCaptureDemo_xWR.lua`.
- Wu et al., mSense, IMWUT 2020 (material sensing with mmWave reflectivity).
- Yeo et al., RadarCat, UIST 2016 (object recognition from radar signatures).
- Sheen, McMakin and Hall, *Three-dimensional millimeter-wave imaging for concealed weapon detection*, IEEE T-MTT 2001 (range migration).
