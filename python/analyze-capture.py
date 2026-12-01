"""Validate and visualize a real DCA1000 raw ADC capture (IWR6843AOP, 2 LVDS lanes).

Only uses bytes actually received (the .capture.json must say complete=true).
Layout is chosen empirically from candidate decodings, not assumed:
  'ti_2lane'   int16 groups [I0 I1 Q0 Q1] -> samples (I0+jQ0, I1+jQ1)  (TI xWR16xx/68xx doc)
  'iq'         int16 pairs  [I Q]
  'qi'         int16 pairs  [Q I]
Per chirp the DCA raw stream is RX0[0..N-1], RX1[...], RX2, RX3 (non-interleaved).
A correct complex decode concentrates target energy on one side of the spectrum (the
IF beat frequency has one sign); a wrong decode gives a near-mirror-symmetric spectrum.
"""
import argparse, json
from pathlib import Path
import numpy as np

C = 299_792_458.0
ap = argparse.ArgumentParser()
ap.add_argument('bin', type=Path)
ap.add_argument('--samples', type=int, default=256)
ap.add_argument('--rx', type=int, default=4)
ap.add_argument('--chirps', type=int, default=32, help='chirps (loops) per frame')
ap.add_argument('--fs', type=float, default=10e6, help='ADC sample rate, Hz')
ap.add_argument('--slope', type=float, default=120e12, help='chirp slope, Hz/s')
ap.add_argument('--start-ghz', type=float, default=60.25)
ap.add_argument('--chirp-period', type=float, default=130e-6, help='idle+ramp, s')
args = ap.parse_args()

report_path = args.bin.with_suffix('.capture.json')
rep = json.loads(report_path.read_text())
if not rep.get('complete'):
    raise SystemExit(f'{report_path} is not complete=true; refusing to analyze.')
raw = np.fromfile(args.bin, dtype='<i2')
if raw.size * 2 != rep['payload_bytes']:
    raise SystemExit('File size does not match capture report.')

N, R = args.samples, args.rx
per_chirp_int16 = N * R * 2
n_chirps_total = raw.size // per_chirp_int16
if raw.size % per_chirp_int16:
    raise SystemExit('Payload is not a whole number of chirps.')
n_frames = n_chirps_total // args.chirps

stats = {
    'int16_count': int(raw.size), 'min': int(raw.min()), 'max': int(raw.max()),
    'mean': float(raw.mean()), 'std': float(raw.std()),
    'fraction_zero': float(np.mean(raw == 0)),
    'fraction_clipped': float(np.mean((raw == 32767) | (raw == -32768))),
    'distinct_values': int(np.unique(raw).size),
}

def decode(name):
    if name == 'ti_2lane':
        g = raw.reshape(-1, 4).astype(np.float32)
        cplx = np.empty(g.shape[0] * 2, np.complex64)
        cplx[0::2] = g[:, 0] + 1j * g[:, 2]
        cplx[1::2] = g[:, 1] + 1j * g[:, 3]
    elif name == 'iq':
        g = raw.reshape(-1, 2).astype(np.float32); cplx = g[:, 0] + 1j * g[:, 1]
    else:
        g = raw.reshape(-1, 2).astype(np.float32); cplx = g[:, 1] + 1j * g[:, 0]
    # (chirp, rx, sample)
    return cplx.reshape(n_chirps_total, R, N)

win = np.hanning(N).astype(np.float32)
scores = {}
cubes = {}
for name in ('ti_2lane', 'iq', 'qi'):
    cube = decode(name)
    cube = cube - cube.mean(axis=2, keepdims=True)           # remove per-chirp DC
    spec = np.fft.fft(cube * win, axis=2)
    pw = np.mean(np.abs(spec) ** 2, axis=(0, 1))             # mean power per bin
    pos = pw[2:N // 2].sum(); neg = pw[N // 2 + 1:N - 1].sum()
    # how well consecutive samples correlate (smoothness of a real IF signal)
    smooth = float(np.mean(np.abs(np.mean(cube[:, :, 1:] * np.conj(cube[:, :, :-1]), axis=2)))
                   / np.mean(np.abs(cube) ** 2))
    scores[name] = {'pos_over_neg_db': float(10 * np.log10(max(pos, 1e-12) / max(neg, 1e-12))),
                    'adjacent_sample_coherence': smooth}
    cubes[name] = cube
best = max(scores, key=lambda k: abs(scores[k]['pos_over_neg_db']) + 10 * scores[k]['adjacent_sample_coherence'])
cube = cubes[best]
pos_side = scores[best]['pos_over_neg_db'] >= 0

# Range axis: beat frequency f_b = 2*S*r/c -> bin spacing c*fs/(2*S*N)
range_res = C * args.fs / (2 * args.slope * N)
spec = np.fft.fft(cube * win, axis=2)
half = spec[:, :, :N // 2] if pos_side else np.flip(spec[:, :, N // 2:], axis=2)
rng = np.arange(half.shape[2]) * range_res
mag_db = 20 * np.log10(np.mean(np.abs(half), axis=(0, 1)) + 1e-6)

# Static-scene stability: phase of the strongest non-trivial bin across chirps (RX0)
k0 = int(np.argmax(mag_db[3:]) + 3)
ph = np.unwrap(np.angle(half[:, 0, k0]))
peaks = np.argsort(mag_db[3:])[::-1][:6] + 3

# Doppler on frame 0 (32 chirps), RX-summed
fr = half.reshape(n_frames, args.chirps, R, -1)
rd = np.fft.fftshift(np.fft.fft(fr[0] * np.hanning(args.chirps)[:, None, None], axis=0), axes=0)
rd_db = 20 * np.log10(np.mean(np.abs(rd), axis=1) + 1e-6)
lam = C / (args.start_ghz * 1e9 + args.slope * N / args.fs / 2)
v_res = lam / (2 * args.chirps * args.chirp_period)

out = {
    'capture': str(args.bin), 'source': rep['source'], 'frames': n_frames,
    'chirps_total': n_chirps_total, 'raw_stats': stats, 'layout_scores': scores,
    'chosen_layout': best, 'beat_sign_positive': bool(pos_side),
    'range_resolution_m': range_res, 'max_range_m': rng[-1],
    'strongest_range_bins': [{'bin': int(k), 'range_m': round(float(k * range_res), 3),
                              'level_db': round(float(mag_db[k]), 1)} for k in peaks],
    'phase_std_deg_at_strongest_bin_rx0': float(np.degrees(np.std(ph - ph.mean()))),
    'velocity_resolution_mps': v_res,
    'note': 'Stationary single-position range profile of whatever is in front of the AOP '
            'antenna (it faces up from the bench). This is NOT a SAR image or object reconstruction.',
}
json_path = args.bin.with_suffix('.analysis.json')
json_path.write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))

try:
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
except ImportError:
    print('matplotlib unavailable; analysis JSON written, no figure.'); raise SystemExit(0)
fig, ax = plt.subplots(2, 2, figsize=(13, 8.5))
ax[0, 0].plot(np.real(cube[0, 0]), lw=.8, label='I'); ax[0, 0].plot(np.imag(cube[0, 0]), lw=.8, label='Q')
ax[0, 0].set(title='Raw ADC, frame 0 chirp 0 RX0 (DC removed)', xlabel='sample', ylabel='ADC counts'); ax[0, 0].legend()
for r in range(R):
    ax[0, 1].plot(rng, 20 * np.log10(np.mean(np.abs(half[:, r]), axis=0) + 1e-6), lw=.9, label=f'RX{r}')
ax[0, 1].set(title=f'Range profile, mean of {n_chirps_total} chirps', xlabel='range (m)', ylabel='dB (arb.)', xlim=(0, rng[-1]))
ax[0, 1].legend(); ax[0, 1].grid(alpha=.3)
im = ax[1, 0].imshow(rd_db, aspect='auto', origin='lower', cmap='viridis',
                     extent=[0, rng[-1], -v_res * args.chirps / 2, v_res * args.chirps / 2])
ax[1, 0].set(title='Range-Doppler, frame 0 (RX-avg)', xlabel='range (m)', ylabel='velocity (m/s)'); fig.colorbar(im, ax=ax[1, 0])
t = np.arange(n_chirps_total) * args.chirp_period
ax[1, 1].plot(np.degrees(ph - ph[0]), lw=.8)
ax[1, 1].set(title=f'Phase at strongest bin ({k0 * range_res:.2f} m), RX0, all chirps', xlabel='chirp index', ylabel='phase change (deg)')
fig.suptitle(f'REAL IWR6843AOP ADC via DCA1000 - {args.bin.name} - layout {best} - stationary range data, not an image', fontsize=10)
fig.tight_layout()
png = args.bin.with_suffix('.analysis.png'); fig.savefig(png, dpi=110)
print(f'Figure: {png}')
