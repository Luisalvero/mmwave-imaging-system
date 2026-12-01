# 6. Demo video plan

**Title (exact format):** `Team 26 - Introduction - Millimeter-Wave Imaging System`

**Length:** 60 s. Aim for 0:58 to 1:02; the allowed range is 0:50 to 1:10.

**Format:** 1920 x 1080 landscape, full frame, no black bars, no virtual backgrounds, not marked "made for kids".

## Rubric checklist

| Code | Requirement | Where it is covered |
|---|---|---|
| 1 | Title still | Shot 1 |
| 29 | Team member on camera in the intro | Shot 2 |
| 21 | Project explained well | Shots 2 and 3 |
| 37 | Demo clearly shows progress | Shots 4, 5 and 6 |
| 2 | Team picture | Shot 7 |
| 31 / 8 | Music added, not too loud | Royalty-free track about 20 to 25 dB under the voice |
| 9 | No background noise | Quiet room, mic close to the speaker, or narration recorded separately |
| 16 | No shaky shots | Tripod for every camera shot; screen recordings for software |
| 32 | Full screen, no black bars | Everything at 1920 x 1080; the supplied frames are 1920 x 1080 |
| 36 | Title format | See the top of this page |
| - | Duration | Timed script below |

## Shot list and script

| Time | Shot | Narration | On-screen text |
|---|---|---|---|
| 0:00 to 0:03 | 1. Title card | (music only) | Team 26 - Introduction - Millimeter-Wave Imaging System, EEL-4920 Senior Design |
| 0:03 to 0:11 | 2. Presenter on camera, radar setup visible behind | "Hi, we're Team 26. We're building a millimeter-wave scanner that finds objects hidden behind non-metal covers and tells whether they're metal." | Presenter name |
| 0:11 to 0:18 | 3. Hardware close-ups: radar, DCA1000, laptop | "A 60-gigahertz TI radar sends raw signals through a capture card to our computer, and our software turns them into images." | IWR6843AOP radar, DCA1000 capture card, raw ADC over Ethernet |
| 0:18 to 0:25 | 4. Progress 1: the analysis plot and the receiver output `8192 / 8192 packets, complete: true` | "First milestone: raw radar data now streams end to end, with every packet verified." | Real data, 8,192 / 8,192 packets, no gaps |
| 0:25 to 0:41 | 5. Progress 2, live demo. Split screen: camera on the knife and ruler above the radar, and the live viewer | "Live: when something enters our 30-centimeter zone, the radar measures its distance and recognizes it. The knife is metal, the ruler is plastic." | LIVE, real radar. OBJECT IN ZONE 18 cm. KNIFE - metal. RULER - plastic. |
| 0:41 to 0:53 | 6. Progress 3, imaging. `model\video_frame_1_raw.png`, then `_2_focused`, then `_3_labeled`, about 4 s each | "Next, imaging. In a simulation with our radar's exact settings, range-migration focusing reveals a knife, a coin and a ruler behind cardboard, and our model labels each one." | Simulated with our radar's parameters (already on the frames) |
| 0:53 to 1:00 | 7. Team picture | "Next we build the X-Y scanner to capture real images. Thanks for watching!" | Team names. Next: XY scanner and real scans |

The narration is about 120 words, which is a comfortable pace for 50 seconds of speech. Rehearse once with a timer, and shorten shot 3 or 6 if it runs long.

## Capturing each part

**Live demo (shot 5)**

1. Run `scripts\Start-Demo.ps1`. The taught knife, ruler and hand load automatically from `data\`.
2. Record the viewer with OBS Studio at 1920 x 1080 (Display Capture, or Window Capture of "Live radar").
3. At the same time, film the knife, then the ruler, held about 18 cm above the chip, with a phone on a tripod in landscape.
4. Do two or three takes and keep the one where the label settles fastest (about 1 s).
5. Say "recognizes our taught objects". Do not call it a general metal detector.

**Verified data (shot 4)**

Run `scripts\Capture-Direct.ps1` and record the console showing `"complete": true`. Then show the `.analysis.png` it writes, or `docs\images\direct_real_91f_1623.analysis.png`.

**Imaging (shot 6)**

Use the three frames in `model\`. Keep the "SIMULATED" footer visible.

**Editing**

- Timeline at 1920 x 1080, 30 fps. Scale every clip to fill the frame.
- Music about 25 dB under the voice, fading in at 0:00 and out at 1:00.
- Export as H.264 MP4. Upload to YouTube as Public or Unlisted with the exact title, and leave "Made for kids" unset.

## What to call real and what to call simulated

- **Real:** raw ADC capture, packet verification, live distance and direction, live recognition of the taught objects, and the plate-calibrated reflectivity meter.
- **Simulated:** the knife, coin and ruler image, and the 100 % model accuracy.
- **Not built yet:** the XY scanner. Say "next".
