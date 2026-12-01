"""Form a real 2-D radar image from a tracked hand scan, then classify metal / non-metal.

The IMAGE is computed only from radar echoes. The camera track supplies the object's position
(x, y, rotation) at each radar frame - the role encoders play on the proposal's XY scanner.

Steps
 1. Decode radar frames -> coherent range profiles for 12 virtual channels (3 TX x 4 RX).
 2. Subtract the empty-board background (static board, leakage).
 3. Board height h from the specular echo; camera-to-radar delay tau and h refined by autofocus
    (image sharpness).
 4. Backprojection in the OBJECT frame (sliding the object over a fixed radar == moving the radar
    under the object): per channel coherent, channels combined incoherently (no inter-channel
    phase calibration needed).
 5. --make-cal: the scanned object is a flat foil square (|Gamma| = 1) -> image scale saved.
    Otherwise the image is scaled to |Gamma| and each object is classified with the
    plate-calibrated physical rule and the simulation-trained model (model/classifier.json).
"""
import argparse, json, time
from pathlib import Path
import numpy as np
from scipy import ndimage
import scan_common as sc

HERE = Path(__file__).resolve().parent
SCANS = HERE / 'scans'
CAL = HERE / 'calibration.json'

def load(name):
    base = SCANS / name
    idx = np.genfromtxt(base.with_suffix('.radar.csv'), delimiter=',', names=True, dtype=None, encoding='utf-8')
    trk = np.genfromtxt(base.with_suffix('.track.csv'), delimiter=',', names=True, dtype=None, encoding='utf-8')
    meta = json.loads(base.with_suffix('.meta.json').read_text())
    raw = np.fromfile(base.with_suffix('.radar.bin'), dtype=np.uint8)
    nfr = raw.size // sc.FRAME_BYTES
    prof = np.empty((nfr, sc.TX * sc.RX, sc.KMAX), np.complex64)
    for i in range(nfr):
        prof[i] = sc.frame_profiles(raw[i * sc.FRAME_BYTES:(i + 1) * sc.FRAME_BYTES].tobytes())
    phase = np.array([str(p) for p in np.atleast_1d(idx['phase'])])[:nfr]
    t = np.atleast_1d(idx['t']).astype(float)[:nfr]
    return prof, t, phase, trk, meta

def poses(trk, times, tau):
    """Object pose (x, y, theta) from the camera track at radar time + tau; NaN where track has gaps."""
    tt = np.atleast_1d(trk['t']).astype(float); o = np.argsort(tt); tt = tt[o]
    x = np.atleast_1d(trk['x_mm'])[o]; y = np.atleast_1d(trk['y_mm'])[o]
    th = np.unwrap(np.atleast_1d(trk['theta_rad'])[o])
    q = times + tau
    X, Y, TH = np.interp(q, tt, x), np.interp(q, tt, y), np.interp(q, tt, th)
    j = np.clip(np.searchsorted(tt, q), 1, len(tt) - 1)
    gap = (tt[j] - tt[j - 1] > 0.15) | (q < tt[0]) | (q > tt[-1])
    X[gap] = np.nan
    return X, Y, TH

def backproject(P, X, Y, TH, h_mm, half_mm, res_mm, stride=1):
    """P: (F, 12, KMAX) background-subtracted profiles. Returns amplitude image (ny, nx)."""
    g = np.arange(-half_mm, half_mm + 1e-9, res_mm)
    U, V = np.meshgrid(g, g); u, v = U.ravel(), V.ravel()
    acc = np.zeros((P.shape[1], u.size), np.complex64); n = 0
    k = 4 * np.pi * sc.F_ADC0 / sc.C
    for f in range(0, P.shape[0], stride):
        if not np.isfinite(X[f]):
            continue
        c, s = np.cos(TH[f]), np.sin(TH[f])
        qx = X[f] + c * u - s * v; qy = Y[f] + s * u + c * v            # board mm; radar at (0, 0, -h)
        d = np.sqrt(qx * qx + qy * qy + h_mm * h_mm) * 1e-3             # metres, monostatic approx
        b = d / sc.RR_PAD; i0 = np.clip(b.astype(int), 0, sc.KMAX - 2); fr = (b - i0).astype(np.float32)
        val = P[f][:, i0] * (1 - fr) + P[f][:, i0 + 1] * fr
        acc += val * (np.exp(-1j * k * d) * (d / 0.2) ** 2).astype(np.complex64)
        n += 1
    img = np.sqrt(np.mean(np.abs(acc / max(n, 1)) ** 2, axis=0)).reshape(U.shape)
    return img, g, n

def sharpness(img):
    e = img.astype(np.float64) ** 2
    return float((e ** 2).sum() / (e.sum() ** 2 + 1e-30))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('--make-cal', action='store_true', help='this scan is the flat foil square (|Gamma| = 1)')
    ap.add_argument('--half', type=float, default=60.0, help='image half-size in mm (object frame)')
    ap.add_argument('--res', type=float, default=1.0)
    ap.add_argument('--tau-range', type=float, nargs=2, default=[-0.10, 0.40])
    ap.add_argument('--focus-h', action='store_true', help='also autofocus the height (default: measured specular height)')
    args = ap.parse_args(); t0 = time.time()

    prof, t, phase, trk, meta = load(args.name)
    bg = phase == 'background'; sm = phase == 'scan'
    if bg.sum() < 10 or sm.sum() < 100:
        raise SystemExit(f'need >= 10 background and >= 100 scan frames (have {bg.sum()}, {sm.sum()})')
    P = prof[sm] - prof[bg].mean(axis=0, keepdims=True)
    T = t[sm]

    # board height from the specular echo (strongest frames, object covering the spot above the chip)
    pw = (np.abs(P) ** 2).mean(axis=1)
    lo, hi = int(0.06 / sc.RR_PAD), int(0.45 / sc.RR_PAD)
    pk = lo + pw[:, lo:hi].argmax(axis=1); strength = pw[np.arange(len(pk)), pk]
    strong = strength >= np.percentile(strength, 75)
    # sub-bin height: energy centroid of +-2 padded bins around each strong frame's specular peak
    cents = []
    for f in np.flatnonzero(strong):                       # 3-point parabolic peak on log power (unbiased)
        k0 = int(pk[f])
        if 1 <= k0 < sc.KMAX - 1:
            ym, y0, yp = np.log(pw[f, k0 - 1:k0 + 2] + 1e-30)
            den = ym - 2 * y0 + yp
            cents.append(k0 + (0.5 * (ym - yp) / den if den < 0 else 0.0))
    h0 = float(np.median(cents) * sc.RR_PAD * 1e3)

    # autofocus (coarse -> fine) on tau and h with a low-resolution image
    def score(tau, h):
        X, Y, TH = poses(trk, T, tau)
        img, _, n = backproject(P, X, Y, TH, h, args.half, 2.0, stride=3)
        return sharpness(img) if n > 30 else 0.0
    taus = np.arange(args.tau_range[0], args.tau_range[1] + 1e-9, 0.025)
    s_tau = [score(tau, h0) for tau in taus]; tau = float(taus[int(np.argmax(s_tau))])
    taus2 = np.arange(tau - 0.025, tau + 0.0251, 0.005)
    tau = float(taus2[int(np.argmax([score(x, h0) for x in taus2]))])
    # height: the specular-echo estimate is unbiased (sim: 150.09 vs 150.00 mm); sharpness-based
    # height autofocus was biased by ~2 mm, so it is opt-in only.
    hs = np.arange(h0 - 3, h0 + 3.01, 0.5)
    if args.focus_h:
        s_h = [score(tau, x) for x in hs]; h = float(hs[int(np.argmax(s_h))])
    else:
        s_h = [1.0 if abs(x - h0) < 0.26 else 0.0 for x in hs]; h = h0

    X, Y, TH = poses(trk, T, tau)
    img, g, nused = backproject(P, X, Y, TH, h, args.half, args.res, stride=1)
    np.save(SCANS / f'{args.name}.image.npy', img)
    c, s = np.cos(-TH), np.sin(-TH)                         # aperture (radar) positions in object frame
    ax_, ay_ = -(c * X - s * Y), -(s * X + c * Y)

    result = {'name': args.name, 'label': meta.get('label', ''), 'frames_used': nused, 'tau_s': tau,
              'h_mm_initial': h0, 'h_mm_autofocus': h, 'seconds': None}
    if args.make_cal:
        thr = 0.5 * img.max(); region = img > thr
        scale = 1.0 / float(np.median(img[region]))
        CAL.write_text(json.dumps({'scale': scale, 'from_scan': args.name, 'h_mm': h, 'res_mm': args.res,
                                   'saved': time.strftime('%Y-%m-%d %H:%M:%S')}, indent=2))
        result.update(calibration_scale=scale, foil_area_mm2=float(region.sum() * args.res ** 2))
        gimg = img * scale; objs = []
    else:
        cal = json.loads(CAL.read_text()) if CAL.exists() else None
        gimg = img * (cal['scale'] if cal else 1.0 / img.max())
        result['calibrated'] = bool(cal)
        objs = []
        smi = ndimage.gaussian_filter(gimg, 1.0)
        lab, nlab = ndimage.label(ndimage.binary_opening(smi > max(0.12, 0.25 * smi.max())))
        model = json.loads((HERE.parents[1] / 'model' / 'classifier.json').read_text())
        for i in range(1, nlab + 1):
            m = lab == i
            if m.sum() * args.res ** 2 < 60:
                continue
            v = gimg[m]
            feats = [float(v.max()), float(v.mean()), float(np.percentile(v, 90)),
                     float(np.sqrt(m.sum()) * args.res), float(np.mean(v > 0.5))]
            z = (np.array(feats) - np.array(model['mu'])) / np.array(model['sd'])
            p_model = float(1 / (1 + np.exp(-(z @ np.array(model['w']) + model['b']))))
            yy, xx = np.nonzero(m)
            objs.append({'p_metal_model': p_model, 'mean_gamma': feats[1], 'p90_gamma': feats[2],
                         'rule': 'METAL' if feats[2] >= 0.6 else 'NON-METAL', 'area_mm2': float(m.sum() * args.res ** 2),
                         'bbox_mm': [float(g[xx.min()]), float(g[xx.max()]), float(g[yy.min()]), float(g[yy.max()])]})
        result['objects'] = objs
    result['seconds'] = round(time.time() - t0, 1)
    (SCANS / f'{args.name}.result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))

    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    fig, axs = plt.subplots(1, 3, figsize=(18, 6.2))
    ext = [g[0], g[-1], g[0], g[-1]]
    im = axs[0].imshow(gimg, origin='lower', extent=ext, cmap='inferno', vmin=0, vmax=max(1.0, float(np.percentile(gimg, 99.9))))
    for o in objs:
        x0, x1, y0, y1 = o['bbox_mm']; metal = o['rule'] == 'METAL'; col = 'deepskyblue' if metal else 'lime'
        axs[0].add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=col, lw=2))
        axs[0].text(x0, y1 + 2, f"{o['rule']}  (|G| p90 {o['p90_gamma']:.2f}, model {o['p_metal_model']:.0%})", color=col, fontsize=10, weight='bold')
    axs[0].plot(0, 0, 'c+', ms=12); axs[0].set(title=f"REAL radar image of '{args.name}' (object frame, mm)", xlabel='mm', ylabel='mm')
    fig.colorbar(im, ax=axs[0], label='|Gamma| (foil-calibrated)' if (args.make_cal or result.get('calibrated')) else 'relative')
    axs[1].plot(ax_, ay_, ',', alpha=.5); axs[1].set_aspect('equal'); axs[1].set(xlim=ext[:2], ylim=ext[2:], title='synthetic aperture (radar positions, object frame)', xlabel='mm')
    axs[2].plot(taus, s_tau / np.max(s_tau), label='vs camera delay tau (s)'); axs[2].plot((hs - h0) / 100, s_h / np.max(s_h), label='vs height offset (x100 mm)')
    axs[2].set(title=f'autofocus: tau={tau:.3f} s, h={h:.1f} mm', xlabel='parameter'); axs[2].legend()
    fig.suptitle('Image formed ONLY from radar echoes; the camera track supplies object positions (like scanner encoders).', fontsize=11)
    fig.tight_layout(); fig.savefig(SCANS / f'{args.name}.image.png', dpi=110)
    print('figure:', SCANS / f'{args.name}.image.png')

if __name__ == '__main__':
    main()
