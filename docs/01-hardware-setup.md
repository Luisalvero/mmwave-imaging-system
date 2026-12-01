# 1. Hardware setup

## Parts

| Part | Notes |
|---|---|
| TI IWR6843AOPEVM, Rev G (PROC091) | Radar with antennas on the package: 3 TX, 4 RX, 60 to 64 GHz |
| TI DCA1000EVM, Rev A | LVDS to Ethernet raw-data capture card, FPGA image 2.8 (record) |
| 5 V / 2.5 A DC adapter | Powers the DCA1000. A 0.6 A adapter was tried early on and is not recommended. |
| 2 micro-USB cables | DCA1000 J1, and the AOP board's own micro-USB |
| 1 Ethernet cable | DCA1000 RJ45 to a wired port on the PC |
| MMWAVEICBOOST | Not used. The AOP board plugs straight onto the DCA1000. |

## Mounting ("direct mode", TI SWRU546E section 4.8.2)

- The AOP board's **J11** (silkscreen `DCA_CONN`, the 60-pin connector closer to the S1/S2 switches) plugs **directly onto DCA1000 J3**. No ribbon, no BOOST board.
- **J2**, the connector next to the antenna module, is for the BOOST board and stays empty.
- Orientation: the antenna end hangs off the edge of the DCA1000 and the switch end sits over the DCA board. The other way round, a metal standoff on the AOP board hits the DCA1000.
- The antennas face up. Objects are held above the chip.

## Cables

| Cable | From / to | What it is for |
|---|---|---|
| USB | DCA1000 **J1 (RADAR_FTDI)** to PC | SPI, reset and control lines for the radar. Shows up as four COM ports named `AR-DevPack-EVM-012`. |
| USB | AOP **micro-USB next to the antenna module** (the one on its own, not the one beside S1/S2) to PC | Radar UART through a CP2105 chip. Two COM ports appear; mmWave Studio uses the **Enhanced** one. The scripts find it automatically. |
| USB | DCA1000 **J4 (FPGA_JTAG)** | **Leave unplugged.** Only for reprogramming the FPGA. When plugged in, Studio sees six FTDI devices and cannot open SPI. |
| Ethernet | DCA1000 RJ45 to PC | Data (UDP 4098) and control (UDP 4096) |
| Power | 5 V into the DCA1000 DC jack | **SW3 on the DC-jack side** |

## Switch settings

### DCA1000 SW2 (8-position DIP)

Read the labels printed on the board next to the switch, not "ON/OFF". Two of these were wrong for weeks and caused zero data (see [troubleshooting](05-troubleshooting.md)).

| SW2 | Set to the side labeled | Meaning |
|---|---|---|
| 1 | `LVDS_CAPT` | Capture LVDS data |
| 2 | `ETH_STREAM` | Stream over Ethernet |
| 3 | **`AR1642_MODE`** | **2-lane LVDS.** The IWR6843 uses 2 lanes. The `1243_MODE` side is 4-lane and gives no data. |
| 4 | `RAW_MODE` | Raw data |
| 5 | **`SW_CONFIG`** | **Use the software configuration.** On `HW_CONFIG` the card still acknowledges every software command but ignores it, so it looks like a data-path fault. |
| 6 | either | EEPROM or FPGA Ethernet settings. Both work with the default IP addresses. |
| 7, 8 | label side | Unused |

### DCA1000 SW3 (power select)

DC-jack side.

### IWR6843AOPEVM Rev G switches (direct mode)

| Switch | Setting | Effect |
|---|---|---|
| S1.1 | OFF | UART goes to the CP2105 USB chip |
| S1.3 | OFF | SOP0 = 1 |
| S1.4 | **ON** | SOP1 = 1, giving SOP 011, development mode. Studio loads the firmware into RAM at every start. |
| S2.1 | OFF | SPI goes to the 60-pin connector |
| S3 (underside) | OFF | SOP2 = 0 |

To return the board to its factory demo (a people-tracking app in flash), set S1.4 OFF and press reset. The flash was never changed by this project.

## Network

The setup script configures this. The values are listed here for reference.

| Setting | Value |
|---|---|
| PC address on the radar port | 192.168.33.30 / 24, no gateway, no DNS, DHCP off |
| DCA1000 address | 192.168.33.180 (factory default) |
| Ports | UDP 4096 control, UDP 4098 data |
| Firewall | One inbound rule: UDP 4096 and 4098, only from 192.168.33.180, only on the radar adapter |

Use a port that is not your Internet connection. Wi-Fi can stay on for Internet; it is on a different subnet.

## Power-up order

1. Mount the AOP board on the DCA1000 and set all switches as above.
2. Connect Ethernet and both USB cables. Leave J4 empty.
3. Plug in the 5 V supply. The DCA1000 DONE LED should light within a few seconds.
4. Start the software (see [running the demo](03-running-the-demo.md)). The radar firmware is loaded by the scripts, so the radar board does nothing useful until then.

After any DCA1000 power cycle the radar loses its RAM firmware. Start the viewer or capture again with `-Startup` (`Start-Demo.ps1` does this by default).
