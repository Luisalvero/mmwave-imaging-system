# 4. How it works

## Control path

```
PowerShell script
  |-- Lua over TCP 2777 --> mmWave Studio --> UART (CP2105) + SPI (DCA1000 J1) --> IWR6843 radar
  |-- TI DCA1000 CLI ----> DCA1000 (UDP 4096): FPGA mode, packet settings
  '-- Python receiver ---> DCA1000 (UDP 4096 control, UDP 4098 data)
```

The radar is configured through mmWave Studio's Lua API (`scripts\Invoke-Studio.ps1`, which has to run in 32-bit PowerShell). The DCA1000 is configured with TI's command-line tool, not with Studio. Studio 2.1.1's `CaptureCardConfig_EthInit` throws a .NET `ArgumentOutOfRangeException` in a fresh session before it ever talks to the card.

Order for every capture:

1. Radar configuration (Lua): RF enable and init, channels, LVDS 2 lanes, profile, chirps, frames. The internal test source is explicitly disabled.
2. DCA1000: `reset_fpga`, then `fpga`, then `record` (`dca\dca-direct.json`: raw mode, 2-lane LVDS capture, Ethernet stream, 16-bit, 100 µs packet delay).
3. The Python receiver binds UDP 4096/4098, sends SYSTEM_CONNECT and RECORD_START, and prints `RECORDER_READY`.
4. Only then is `StartFrame` sent to the radar.
5. After the frames: RECORD_STOP, a 1.5 s drain, then the integrity check.

## Radar settings

| Setting | Value |
|---|---|
| Start frequency | 60.25 GHz |
| Slope | 120 MHz/µs, ramp 30 µs |
| ADC | 256 complex samples at 10 Msps, starting 4 µs into the ramp |
| Sampled band | 60.73 to 63.80 GHz |
| Range bin | 4.88 cm; maximum range 6.2 m |
| Capture mode | 1 TX x 4 RX, 32 chirps per frame, 50 ms frame period |
| MIMO / live mode | 3 TX (time-multiplexed) x 4 RX = 12 virtual channels. 32 loops per frame for captures, 16 for live (20 frames/s, 3.9 MB/s). |

## Packet format

Each UDP data packet carries a `uint32` sequence number (little-endian, starting at 1), a `uint48` byte offset, then the payload. Full packets carry 1,456 payload bytes.

### Packet alignment

The DCA1000 never sends a final partial packet. One 1-TX frame is 131,072 bytes, and 8 frames give 720 full packets plus 256 bytes that the card keeps. Use frame counts that are multiples of 91, because 91 x 131,072 = 8,192 x 1,456 exactly. `reset_fpga` before each capture clears held-back bytes so they cannot appear at the start of the next capture.

### Integrity rules

A capture counts as complete only if all of these hold:

- the size equals the expected byte count;
- the first sequence number is 1;
- no sequence numbers are missing;
- there are no gaps in the byte offsets.

Missing data is reported, never filled with zeros. The live viewer drops any frame that overlaps a lost packet.

## Sample layout

This was worked out from the data, not assumed.

- Little-endian `int16` in groups of four, `[I0, I1, Q0, Q1]`, giving the complex samples `I0 + jQ0` and `I1 + jQ1` (TI's 2-lane format).
- Within a chirp, RX0 samples 0 to 255 come first, then RX1, RX2 and RX3.
- In MIMO mode each loop holds the chirps of TX0, TX1 and TX2 in that order.
- Evidence: this decoding gives a 28 dB one-sided spectrum and 0.985 sample-to-sample coherence. Plain I/Q or Q/I decoding gives about 0 dB and 0.07.

`python\analyze-capture.py` repeats this test on every capture and picks the layout with the best score.

## Antenna geometry

From TI SWRU546E Fig. 4-8, in half-wavelength units:

| | Position | Note |
|---|---|---|
| RX1 | (1, 0) | 180 degree inverted |
| RX2 | (1, 1) | |
| RX3 | (0, 0) | 180 degree inverted |
| RX4 | (0, 1) | |
| TX1 | (0, 2) | |
| TX2 | (2, 0) | |
| TX3 | (0, 0) | |

The 12 virtual positions are TX + RX. A beamformer over them gives the direction map (beams about 25 to 30 degrees wide).

## Live viewer processing (`python\live-radar.py`)

1. **Background:** the first 30 frames, about 1.5 s, are averaged per range bin and channel as the empty scene.
2. **Detection:** each frame is coherently averaged over its loops, the background is subtracted, and the strongest bin between 12 cm and the zone limit is taken. A detection needs a 12 dB margin over the empty-scene residual. Offline on real captures this detected the object in 91 of 91 frames, with 1 false trigger in 61 empty frames at 10 dB (hence the 12 dB default).
3. **Direction and point:** 12-channel beamforming at the detected range gives the azimuth and elevation of the lidar-style point.
4. **Material features** over the last few seconds of detections:
   - echo strength at the object range, from the energy centroid of 3 bins;
   - shadowing, meaning how much the strong far echoes of the empty scene (the ceiling) drop while the object is there. Metal blocks 60 GHz; thin plastic and cardboard mostly let it through.
   - echo flicker while the object is tilted;
   - the double-bounce echo at twice the distance.
5. **Reflectivity meter:** |Γ| = 10^((echo - echo_plate)/20) * (R / R_plate), the flat-surface 1/R law against the saved foil plate, then εr = ((1 + |Γ|) / (1 - |Γ|))². Textbook 60 GHz values are metal about 1.0, water and skin 0.55 to 0.65, glass about 0.4, plastics 0.19 to 0.25, and dry wood or cardboard 0.1 to 0.2. The self-check on the plate gave a median of 1.00 (10 to 90 % range 0.88 to 1.04). The 1/R law was checked at two distances (2.0 dB measured vs 2.3 dB expected).
6. **Tilt and look:** the classifier uses the 90th percentile over the look window. A curved or angled metal surface produces a strong glint at some angle while it is tilted; a dielectric can never exceed its own |Γ|. Every common metal reflects almost 100 % at 60 GHz, so no per-metal calibration is needed.
7. **Three-object recognition:** each look window becomes a 5-number signature:
   - peak echo relative to the plate;
   - median echo relative to the plate;
   - echo flicker;
   - shadowing;
   - double-bounce ratio.

   All five are in dB. A k-nearest-neighbour vote (k up to 7, fixed scales 3, 3, 1.5, 3 and 4 dB) over the taught samples gives the name and confidence. If the nearest sample is further than 2.5 scaled units, the result is UNKNOWN. This follows the idea of RadarCat (Yeo et al., UIST 2016). It recognizes the taught objects under similar conditions, and it has not been tested on unseen objects.

Every teach event, signature and recognition is written twice a second to `logs\live-events.jsonl`.

## Simulated imaging model (`model\model_reconstruction.py`)

This is the "simple model reconstruction" used in the demo video. It is a simulation that uses this radar's real band. It is not a real scan.

1. **Forward model:**
   - 60.73 to 63.80 GHz, 250 mm standoff, λ/4 (1.25 mm) sampling over the aperture;
   - exact angular-spectrum propagation of planar targets, plus receiver noise at 25 dB SNR;
   - random targets (strip, disc, ring, L shape, knife) with random size, rotation, tilt, curvature and roughness;
   - metal |Γ| 0.92 to 1.0 and dielectric 0.10 to 0.35;
   - a low-loss cover sheet in half of the scenes.
2. **Reconstruction:** range migration (Sheen et al.) focused on the target plane, calibrated so that pixel values read about |Γ|. A flat cover's reflection is removed coherently using the complex median of the aperture interior.
3. **Classifier:** segmentation at |Γ| > 0.07, then class-balanced logistic regression on five features per object:
   - peak |Γ|;
   - mean |Γ|;
   - 90th-percentile |Γ|;
   - square root of the area;
   - bright fraction.

Result: balanced accuracy 1.00 on 149 held-out simulated objects (6 of 500 scenes had no detection). This number is optimistic. Clean simulation separates metal from dielectrics easily, while real scans add multipath, misalignment, position error and clutter. The proposal's target of 0.90 has to be shown on real scans from the XY scanner.

Outputs in `model\`:

- `demo_reconstruction.png` (knife, coin and ruler behind cardboard);
- `training_results.png`;
- `video_frame_1..3_*.png` (1920 x 1080);
- `classifier.json`, `metrics.json` and `demo_scene_results.json`.

## Limits

- One fixed radar gives the location of the strongest reflector, not the shape. Its aperture is about 1 cm, so beams are 25 to 30 degrees wide.
- A shape image needs a synthetic aperture with known positions. The proposal's XY scanner (200 x 200 mm raster at 1 mm steps, 250 mm standoff) would give about 3 mm resolution. A turntable with a known angle would also work. The experimental hand scan uses a camera as the position ruler.
- The orientation of the direction map (left/right, up/down) still needs a one-time off-axis test.
