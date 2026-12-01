# 3. Running the demo

All commands are run in PowerShell from the repository folder.

## Every session

1. Power and cables as in [hardware setup](01-hardware-setup.md). Leave DCA1000 J4 unplugged. Keep Lattice Diamond Programmer closed if it is installed.
2. Start everything in one go:

   ```powershell
   .\scripts\Start-Demo.ps1
   ```

   This runs three steps, which you can also run on their own:

   ```powershell
   .\scripts\Start-Studio.ps1              # opens mmWave Studio and waits for its scripting port
   .\scripts\Start-LiveView.ps1 -Startup   # resets the radar, loads firmware, opens the viewer
   ```

   `-Startup` resets the radar through the DCA1000, connects the radar UART, loads the radar firmware into RAM and opens SPI. It is needed after every power-up, DCA1000 power cycle or Studio restart. Within the same session you can leave it off.
3. Keep the area above the radar clear for the first 2 seconds. The viewer learns the empty scene.

Closing the viewer window stops the radar and the DCA1000 stream. Studio can stay open for the next run.

## The live viewer

The window has three panels:

1. **Live range**: the echo (object minus empty scene) against distance, with the contact zone from 12 to 30 cm shaded.
2. **Direction map**: a top-down beam map at the detected distance, from the 12 virtual antennas. It appears only while something is detected.
3. **Lidar-style points**: one point per detection, placed top-down and colored by distance. Points fade after 6 seconds.

The text at the top shows the state (`OBJECT IN ZONE 18 cm`), then the material or recognized object, then the measured numbers.

### Keys

| Key | Action |
|---|---|
| `b` | Re-learn the empty scene (keep the zone clear) |
| `p` | Save the metal plate reference for the reflectivity meter |
| `1`, `2`, `3` | Teach object 1, 2 or 3 (knife, ruler, hand) for 4 seconds; pressing again adds more samples |
| `0` | Forget all taught objects |
| `m`, `n` | Older two-point calibration: hold a metal or non-metal reference and press |
| `x` | Clear the material references |
| `c` | Clear the lidar points |
| `r` | Start or stop recording gap-free frames to `captures\live_record_*.bin` |
| `q` | Quit |

## Plate calibration (once per setup)

The reflectivity meter compares every echo against a flat metal plate at a known distance.

1. Make a plate by smoothing kitchen foil onto a piece of cardboard, at least 10 x 10 cm. Leave the foil on: the foil is the reference, the cardboard only keeps it flat.
2. With the zone empty, press `b`.
3. Hold the plate flat and level, facing the chip, about 18 to 25 cm above it. Wait for `OBJECT IN ZONE`, then press `p`.
4. Check: with the plate still there, the meter should read |Γ| close to 1.0.

The result is saved in `data\material-calibration.json`. The repository ships the calibration from the demo session (plate at 18.5 cm). Redo it on any new setup.

## Teaching the three objects

The demo recognizes the objects it was taught. It does not decide "metal or not" for arbitrary objects. The default names are `knife:metal`, `ruler:plastic` and `hand:skin (water)`. To use other objects, change the names:

```powershell
.\scripts\Start-LiveView.ps1 -Objects "spoon:metal,bottle:plastic,book:paper"
```

For each object:

1. Hold it in the zone, about 15 to 25 cm above the chip, roughly where it will be during the demo.
2. Press its key (`1`, `2` or `3`). For the next 4 seconds, tilt and turn it slowly. The status line counts down.
3. Repeat 3 to 5 times at slightly different heights and angles. Each press adds samples, up to the newest 600 per object.

Then test by holding each object in turn. The large label shows `KNIFE - metal (confidence)`. It shows `UNKNOWN` when the echo is far from everything taught. Models are saved in `data\object-models.json`. The demo-session models (knife 81, ruler 80 and hand 84 samples) are included in `data\demo\`.

Tips for a clean result:

- Keep the empty scene the same between teaching and the demo. Do not move the radar, and do not lean over it.
- If the hand is confused with another object, teach it again with the palm flat, then at an angle, at two heights.
- Press `b` again if people or furniture moved after the viewer started.

## Raw capture with integrity check

```powershell
.\scripts\Capture-Direct.ps1 -Name my_test           # 91 frames, 1 TX, about 12 MB
.\scripts\Capture-Direct.ps1 -Mimo -Name my_mimo     # 91 frames, 3 TX (12 virtual antennas), about 36 MB
```

Add `-Startup` if the radar firmware is not loaded yet. Each capture writes:

- `captures\<name>.bin`;
- the receiver report (`logs\<name>.receiver.out.txt`), which contains `"complete": true` when every packet arrived;
- for 1-TX captures, `captures\<name>.analysis.png`.

Keep `-Frames` a multiple of 91. The reason is explained in [how it works](04-how-it-works.md#packet-alignment).

## Where is the object (a still picture)

```powershell
.\scripts\Capture-Direct.ps1 -Mimo -Name empty_scene     # nothing above the radar
.\scripts\Capture-Direct.ps1 -Mimo -Name object_scene    # object held still above the chip
.\.venv\Scripts\python.exe python\image-object.py captures\empty_scene.bin captures\object_scene.bin
```

The result shows the object's distance and a coarse direction map. Each beam is about 25 to 30 degrees wide, so an object appears as a blob in the right place, not as its outline.

## Recording the demo video

See [06-demo-video.md](06-demo-video.md) for the shot list, script and rubric checklist.
