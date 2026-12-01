# Experimental: tracked hand scan (2-D radar image + metal / non-metal)

**Status:** the full pipeline was validated on simulated scans in the recorder's own file format. It has **not** been run on a real scan yet.

## Idea

The radar stays fixed under a flat board. You slide the object flat across the board. The image is formed from hundreds of radar looks taken at known relative positions, which is a synthetic aperture. The picture comes only from radar echoes. A phone camera looking down reads one printed marker on the object, so it acts as a ruler that reports where the object is. It does the job the encoders will do on the XY scanner. No camera pixels go into the image.

Expected quality at 15 cm height: roughly 4 to 6 mm detail where the sweep covered the object. Flat metal should read |Γ| near 1, and plastic about 0.1 to 0.35.

## Files

| File | Purpose |
|---|---|
| `print_markers.py` | Generates the two printable sheets (already included as PNGs) |
| `scan_board_letter.png` | Board sheet: grid, crosshair, 100 mm scale bar, ArUco markers 10 to 13 at the corners |
| `object_markers_letter.png` | Object markers, IDs 0 to 5, 25 mm |
| `scripts\Start-HandScan.ps1` | Configures the radar and the DCA1000, then opens the recorder |
| `record_scan.py` | Records radar frames and the camera track (keys `b`, `s`, `q`) |
| `image_scan.py` | Back-projection image, camera-delay autofocus, height estimate, calibration, classification |
| `simulate_hand_scan.py` | Writes simulated scans (knife, foil, ruler) in the recorder format, for testing |
| `scan_common.py` | Shared constants and decoding |

## Materials

- A flat, stiff, non-metal board about 30 x 40 cm, such as foam board or a plastic cutting board.
- Two equal supports that hold the board level about 15 cm above the radar chip. Nothing may touch the radar.
- Both sheets printed at 100 % ("actual size"). Measure the 100 mm scale bar; it must read 100 mm, give or take 1.
- A 5 x 5 cm calibration square: kitchen foil smoothed onto thin card.
- A phone with a webcam app (Iriun or similar) on a stand, looking straight down from 40 to 50 cm. USB is better than Wi-Fi.

## Rig

1. Tape the board sheet with its crosshair directly over the radar chip, to within about 5 mm, and tape the board to its supports.
2. Mount the phone in landscape so all four corner markers are in view. Use even light without glare, and lock the focus and exposure if the app allows.
3. Tape marker ID 0 flat on top of each object, near its middle.

## Scanning

`Cover` is half of the object's longest side plus 10 mm. Use 40 for the foil square, 80 to 110 for a 20 cm knife, and 80 for the middle of a ruler.

```powershell
.\experimental\hand_scan\scripts\Start-HandScan.ps1 -Name foil_cal -Label metal -Cover 40 -Startup
```

1. With nothing on the board and hands away, press `b` (3 s background).
2. Place the object flat and press `s`.
3. Slide it slowly (5 to 12 mm/s) in straight passes 3 to 4 mm apart. Keep it flat and never lift it. Push it with a pencil so your hand stays off the top.
4. Fill the white box of the coverage map to at least 85 %. This takes about 2 to 4 minutes.
5. Press `s` to stop, then `q` to save. The radar stops automatically.

Scan order: `foil_cal` first (calibration), then `knife_01`, then `ruler_01`.

## Making the images

```powershell
.\.venv\Scripts\python.exe experimental\hand_scan\image_scan.py foil_cal --make-cal --half 50
.\.venv\Scripts\python.exe experimental\hand_scan\image_scan.py knife_01 --half 110
.\.venv\Scripts\python.exe experimental\hand_scan\image_scan.py ruler_01 --half 90
```

Outputs go to `experimental\hand_scan\scans\`:

- `<name>.image.png`, which holds the image, the aperture and the autofocus panels;
- `<name>.result.json`, which holds |Γ|, the label and the size.

## Simulation check

```powershell
.\.venv\Scripts\python.exe experimental\hand_scan\simulate_hand_scan.py --help
```

Results from the simulated runs:

| Simulated scan | Measured | True value | Result |
|---|---|---|---|
| Foil 5 x 5 cm | area 2,544 mm², height 149.98 mm, camera delay 0.110 s | 2,500 mm², 150.00 mm, 0.120 s | calibration saved |
| Plastic ruler | mean \|Γ\| 0.19 | 0.20 | NON-METAL |
| Metal knife | mean \|Γ\| 0.93 | 1.00 | METAL |

The simulation cannot show how much a real scan loses to an object that is not perfectly flat, slight board movement, camera timing jitter and clutter. The first real foil scan will.

## What decides accuracy, most important first

1. **Flat and level.** Lifting the object 1 mm is already a quarter wavelength of round-trip error.
2. **Coverage.** The radar only images the parts of a flat object it passed under.
3. **Slow, steady motion.** At 10 mm/s, 20 ms of camera jitter is 0.2 mm. At 40 mm/s it is 0.8 mm.
4. **Camera geometry.** All four corner markers visible, phone fixed, focus locked.
5. **Rigid setup.** The board and the radar must not move between the background and the scan.
