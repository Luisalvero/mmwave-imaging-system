"""End-to-end test of the hand-scan chain with SYNTHETIC data in the exact recorder file formats.

Generates raw int16 radar frames (TI 2-lane layout, 3TX x 4RX x 16 loops) for a scatterer model
of a flat object sliding over the radar, a camera track with latency and noise, and the empty
background. image_scan.py is then run unchanged on it. Files are named sim_* and labelled SIMULATED.
"""
import argparse, json
from pathlib import Path
import numpy as np
from scipy import ndimage
import scan_common as sc

rng = np.random.default_rng(7)
OUT = Path(__file__).resolve().parent / 'scans'; OUT.mkdir(exist_ok=True)
# virtual phase centres (TI SWRU546E Fig 4-8; lambda/2 units -> phase centre = (tx+rx)/2), metres
RXP = np.array([[1, 0], [1, 1], [0, 0], [0, 1]], float); TXP = np.array([[0, 2], [2, 0], [0, 0]], float)
PC = np.array([(TXP[t] + RXP[r]) / 2 * 2.5e-3 for t in range(3) for r in range(4)])
RX_SIGN = np.array([-1, 1, -1, 1] * 3, float)
CH_PHASE = np.exp(1j * rng.uniform(0, 2 * np.pi, 12)) * RX_SIGN          # unknown per-channel offsets

def shape(kind):
    g = np.arange(-80, 80.01, 1.5); U, V = np.meshgrid(g, g)
    if kind == 'knife':
        m = ((U >= -20) & (U <= 70) & (np.abs(V) <= 9 * (1 - np.clip(U / 70, 0, 1) ** 2))) | ((U < -20) & (U >= -60) & (np.abs(V) <= 7))
        gam = 1.0
    elif kind == 'foil':
        m = (np.abs(U) <= 25) & (np.abs(V) <= 25); gam = 1.0
    elif kind == 'ruler':
        m = (np.abs(U) <= 60) & (np.abs(V) <= 14); gam = 0.2
    return U[m] * 1e-3, V[m] * 1e-3, gam

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('kind', choices=['knife', 'foil', 'ruler'])
    ap.add_argument('--h-mm', type=float, default=150.0)
    ap.add_argument('--tau', type=float, default=0.12, help='camera lag minus radar lag (s)')
    ap.add_argument('--span', type=float, default=40.0, help='object travels +-span mm')
    ap.add_argument('--pitch', type=float, default=3.5, help='raster pass spacing (mm)')
    ap.add_argument('--speed', type=float, default=12.0, help='mm/s')
    args = ap.parse_args()
    name = f'sim_{args.kind}'; base = OUT / name
    su, sv, gam = shape(args.kind); h = args.h_mm * 1e-3
    # raster path of the object centre (board mm) with slight rotation drift
    pts = []; y = -args.span; d = 1
    while y <= args.span + 1e-9:
        xs = np.arange(-args.span, args.span + 1e-9, args.speed * 0.05)[::d]
        pts += [(x, y) for x in xs]; y += args.pitch; d = -d
    pts = np.array(pts); nfr = len(pts)
    theta = np.deg2rad(4) * np.sin(np.linspace(0, 6 * np.pi, nfr))
    t_true = np.arange(nfr) * 0.05
    n = np.arange(sc.N)
    raw_f = open(base.with_suffix('.radar.bin'), 'wb'); idx = open(base.with_suffix('.radar.csv'), 'w')
    idx.write('file_frame,stream_frame,t,phase\n')
    static = [(0.0, 0.0, h, 0.35), (0.004, -0.002, 0.03, 2.0)]                # board + leakage-like static
    def frame(ox, oy, th, with_object):
        cube = np.zeros((sc.LOOPS, sc.TX, sc.RX, sc.N), np.complex64); loop = np.zeros((12, sc.N), np.complex64)
        xs, ys, zs, amps = [], [], [], []
        if with_object:
            c, s = np.cos(th), np.sin(th)
            xs.append(ox * 1e-3 + c * su - s * sv); ys.append(oy * 1e-3 + s * su + c * sv)
            zs.append(np.full(su.size, h)); amps.append(np.full(su.size, gam * 0.02))
        for x0, y0, z0, a0 in static:
            xs.append(np.array([x0])); ys.append(np.array([y0])); zs.append(np.array([z0])); amps.append(np.array([a0]))
        X, Y, Z, A = map(np.concatenate, (xs, ys, zs, amps))
        for ch in range(12):
            dd = np.sqrt((X - PC[ch, 0]) ** 2 + (Y - PC[ch, 1]) ** 2 + Z ** 2)
            tau = 2 * dd / sc.C
            ph = 2 * np.pi * (sc.SLOPE * tau[:, None] * n[None] / sc.FS + sc.F_ADC0 * tau[:, None])
            loop[ch] = (A[:, None] / (dd[:, None] / 0.2) ** 2 * np.exp(1j * ph)).sum(axis=0) * CH_PHASE[ch] * 800
        cube[:] = loop.reshape(3, 4, sc.N)[None]
        cube += (rng.standard_normal(cube.shape) + 1j * rng.standard_normal(cube.shape)).astype(np.complex64) * 6
        return sc.encode_frame(cube)
    k = 0
    for i in range(60):                                                          # empty background
        raw_f.write(frame(0, 0, 0, False)); idx.write(f'{k},{k},{-5 + i * 0.05:.6f},background\n'); k += 1
    for i in range(nfr):
        raw_f.write(frame(pts[i, 0], pts[i, 1], theta[i], True))
        idx.write(f'{k},{k},{t_true[i] + 0.02:.6f},scan\n'); k += 1             # radar lag 20 ms
    raw_f.close(); idx.close()
    with open(base.with_suffix('.track.csv'), 'w') as fh:                       # camera 30 fps, lag 20 ms + tau
        fh.write('t,x_mm,y_mm,theta_rad,n_board,marker_px,phase\n')
        tc = np.arange(0, t_true[-1], 1 / 30)
        xc = np.interp(tc, t_true, pts[:, 0]) + rng.normal(0, 0.15, tc.size)
        yc = np.interp(tc, t_true, pts[:, 1]) + rng.normal(0, 0.15, tc.size)
        thc = np.interp(tc, t_true, theta) + rng.normal(0, np.deg2rad(0.2), tc.size)
        for a, b, c_, d_ in zip(tc + 0.02 + args.tau, xc, yc, thc):
            fh.write(f'{a:.6f},{b:.3f},{c_:.3f},{d_:.5f},4,60.0,scan\n')
    base.with_suffix('.meta.json').write_text(json.dumps({'name': name, 'label': 'SIMULATED ' + args.kind, 'simulated': True,
        'true_h_mm': args.h_mm, 'true_tau_s': args.tau, 'frames': nfr, 'bg_frames': 60}, indent=2))
    print(f'{name}: {nfr} scan frames written ({nfr * 0.05:.0f} s of scanning simulated)')

if __name__ == '__main__':
    main()
