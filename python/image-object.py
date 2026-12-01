"""Background-subtracted radar picture of an object above the IWR6843AOP (single position).

Inputs: two COMPLETE 3-TX MIMO captures from Capture-Direct.ps1 -Mimo:
  background (nothing placed) and object (object held still above the chip).
Output: range profiles + a top-down angle heatmap at the object's range.

What this is: a coarse radar intensity map from a 12-element virtual array whose aperture is
only ~4 half-wavelengths (~10 mm), so each beam is ~25-30 degrees wide. It shows WHERE the
object is (distance and direction), not its shape. A shape image needs the proposal's
mechanical synthetic-aperture scan.

Geometry (TI SWRU546E Fig. 4-8, units of lambda/2): RX1(1,0) RX2(1,1) RX3(0,0) RX4(0,1);
TX1(0,2) TX2(2,0) TX3(0,0). RX1 and RX3 are 180 deg out of phase -> sign flip.
Device indices: rx0..3 = TI RX1..RX4, tx0..2 = TI TX1..TX3. Chirp order per loop tx0,tx1,tx2.
"""
import argparse, json
from pathlib import Path
import numpy as np

C = 299_792_458.0
ap = argparse.ArgumentParser()
ap.add_argument('background', type=Path)
ap.add_argument('object', type=Path)
ap.add_argument('--out', type=Path, default=None)
ap.add_argument('--samples', type=int, default=256)
ap.add_argument('--fs', type=float, default=10e6)
ap.add_argument('--slope', type=float, default=120e12)
ap.add_argument('--min-range', type=float, default=0.20, help='ignore antenna leakage closer than this (m)')
ap.add_argument('--max-range', type=float, default=1.50)
args = ap.parse_args()
N, R, T = args.samples, 4, 3
RX_POS = np.array([[1, 0], [1, 1], [0, 0], [0, 1]], float)
TX_POS = np.array([[0, 2], [2, 0], [0, 0]], float)
RX_SIGN = np.array([-1, 1, -1, 1], float)

def load(path):
    rep = json.loads(path.with_suffix('.capture.json').read_text())
    if not rep.get('complete'):
        raise SystemExit(f'{path} is not a complete capture; refusing to use it.')
    raw = np.fromfile(path, dtype='<i2')
    g = raw.reshape(-1, 4).astype(np.float32)
    x = np.empty(g.shape[0] * 2, np.complex64)
    x[0::2] = g[:, 0] + 1j * g[:, 2]; x[1::2] = g[:, 1] + 1j * g[:, 3]   # verified TI 2-lane layout
    cube = x.reshape(-1, T, R, N)                                         # (loop, tx, rx, sample)
    cube = cube - cube.mean(axis=3, keepdims=True)
    spec = np.fft.fft(cube * np.hanning(N), axis=3)[..., :N // 2]       # positive beat side
    return spec, rep

bg, rep_bg = load(args.background)
ob, rep_ob = load(args.object)
rr = C * args.fs / (2 * args.slope * N)
rng = np.arange(N // 2) * rr
bg_mean = bg.mean(axis=0)            # coherent mean over all loops -> static scene (tx, rx, bin)
ob_mean = ob.mean(axis=0)
diff = (ob_mean - bg_mean) * RX_SIGN[None, :, None]
pow_bg = 20 * np.log10(np.abs(bg).mean(axis=(0, 1, 2)) + 1e-6)
pow_ob = 20 * np.log10(np.abs(ob).mean(axis=(0, 1, 2)) + 1e-6)
pow_diff = 20 * np.log10(np.abs(diff).mean(axis=(0, 1)) + 1e-6)

sel = (rng >= args.min_range) & (rng <= args.max_range)
k = int(np.flatnonzero(sel)[np.argmax(pow_diff[sel])])
noise = float(np.median(pow_diff[sel]))

# Virtual array (12 elements) and beamforming on a direction-cosine grid
pos = np.array([TX_POS[t] + RX_POS[r] for t in range(T) for r in range(R)])     # (12, 2)
a = diff[:, :, k].reshape(T * R)
g = np.linspace(-0.95, 0.95, 191)
U, V = np.meshgrid(g, g)                       # U: azimuth axis, V: elevation axis
inside = U ** 2 + V ** 2 < 0.95 ** 2
steer = np.exp(-1j * np.pi * (pos[:, 0, None, None] * U + pos[:, 1, None, None] * V))
img = np.abs(np.tensordot(a, steer, axes=(0, 0))) ** 2
img[~inside] = np.nan
img_db = 10 * np.log10(img / np.nanmax(img))
iu, iv = np.unravel_index(np.nanargmax(img), img.shape)
u0, v0 = U[iu, iv], V[iu, iv]
Rk = k * rr

out = {
    'background': str(args.background), 'object': str(args.object),
    'object_range_bin': k, 'object_range_m': round(Rk, 3),
    'object_minus_background_db_at_bin': round(float(pow_diff[k] - noise), 1),
    'peak_direction_cosines': {'u_azimuth_axis': round(float(u0), 3), 'v_elevation_axis': round(float(v0), 3)},
    'peak_offset_at_range_cm': {'x_along_azimuth_axis': round(float(100 * Rk * u0), 1),
                                'y_along_elevation_axis': round(float(100 * Rk * v0), 1)},
    'range_resolution_m': rr,
    'note': 'Coarse 12-element radar intensity map at one position: location, not shape. '
            'Axis signs follow TI Fig. 4-8 orientation and are not yet verified with an off-axis test.',
}
dest = args.out or args.object.with_name(args.object.stem + '.picture')
dest.with_suffix('.json').write_text(json.dumps(out, indent=2))
print(json.dumps(out, indent=2))

import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
fig, ax = plt.subplots(1, 2, figsize=(14, 6))
ax[0].plot(rng, pow_bg, label='empty scene', lw=1)
ax[0].plot(rng, pow_ob, label='with object', lw=1)
ax[0].plot(rng, pow_diff, label='object minus empty (coherent)', lw=1.6)
ax[0].axvline(Rk, color='k', ls='--', lw=.8)
ax[0].annotate(f'object ~{Rk * 100:.0f} cm', (Rk, pow_diff[k]), textcoords='offset points', xytext=(10, 10))
ax[0].set(xlim=(0, 2.0), xlabel='distance from antenna (m)', ylabel='dB (arb.)', title='Range: where along the beam')
ax[0].legend(); ax[0].grid(alpha=.3)
ext = [100 * Rk * g[0], 100 * Rk * g[-1], 100 * Rk * g[0], 100 * Rk * g[-1]]
im = ax[1].imshow(img_db, origin='lower', extent=ext, cmap='inferno', vmin=-15, vmax=0)
ax[1].plot(100 * Rk * u0, 100 * Rk * v0, 'c+', ms=14, mew=2)
ax[1].set(xlabel='cm across (azimuth axis of chip)', ylabel='cm across (elevation axis of chip)',
          title=f'Top-down radar picture at {Rk * 100:.0f} cm (object minus empty)')
fig.colorbar(im, ax=ax[1], label='dB rel. peak')
fig.suptitle('REAL IWR6843AOP data, single position, 12 virtual antennas: shows object LOCATION (blob ~beam width), not its shape',
             fontsize=10)
fig.tight_layout(); png = dest.with_suffix('.png'); fig.savefig(png, dpi=110)
print(f'Figure: {png}')
