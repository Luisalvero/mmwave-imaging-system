"""Simple model reconstruction for the Team 26 mmWave imaging proposal (Fragment C).

1. SIMULATE a near-field monostatic scan with the IWR6843AOP settings used in the lab:
   60.73-63.80 GHz sampled band (60.25 GHz start, 120 MHz/us, ADC 4-29.6 us), 250 mm standoff,
   planar aperture sampled at 1.25 mm (lambda/4). Forward model: exact angular-spectrum
   (exploding-reflector, 2k) propagation of a planar reflectivity map, then cropped to the
   finite aperture, plus receiver noise.  Targets: metal (|Gamma| ~1) or non-metal dielectric
   (|Gamma| ~0.1-0.35) shapes with random size, rotation, tilt, curvature and roughness;
   optional low-loss cover sheet in front (proposal Assumption 4).
2. RECONSTRUCT with the range-migration algorithm (Sheen et al.) focused on the target plane,
   calibrated with a simulated flat metal plate so pixels read approximately |Gamma|.
3. LEARN a simple metal / non-metal classifier (logistic regression, NumPy) on per-object
   features of reconstructed images; report held-out balanced accuracy.

Everything here is SIMULATED. It validates the processing chain and gives a starting model;
real-scan validation needs the XY scanner. Simulation accuracy is optimistic.
"""
import argparse, json, time
from pathlib import Path
import numpy as np
from scipy import ndimage

C = 299_792_458.0
OUT = Path(__file__).resolve().parent
rng_np = np.random.default_rng(26)

# ---------------- radar / scan geometry (from the lab configuration) ----------------
F0 = 60.25e9 + 120e12 * 4e-6                 # first sampled frequency (ADC starts at 4 us)
BW = 120e12 * 25.6e-6                        # 256 samples at 10 Msps -> 3.072 GHz
Z0 = 0.250                                   # standoff to the target plane (proposal)

def make_grid(field_mm, step_mm=1.25):
    n = int(round(field_mm / step_mm))
    ax = (np.arange(n) - n / 2 + 0.5) * step_mm
    X, Y = np.meshgrid(ax, ax)
    return X, Y, step_mm * 1e-3

def kspace(n, d, nf):
    f = F0 + BW * np.arange(nf) / max(nf - 1, 1)
    k = 2 * np.pi * f / C
    kx = 2 * np.pi * np.fft.fftfreq(n, d)
    KX, KY = np.meshgrid(kx, kx)
    kz2 = (2 * k[:, None, None]) ** 2 - KX ** 2 - KY ** 2
    prop = kz2 > 0
    kz = np.sqrt(np.where(prop, kz2, 0.0))
    return f, k, kz, prop

def forward(refl_planes, kz, prop, aperture_mask):
    """refl_planes: list of (complex map, z). Returns data cube (nf, n, n) on the aperture."""
    S = 0
    for t, z in refl_planes:
        S = S + np.fft.fft2(t)[None] * np.exp(-1j * kz * z) * prop
    s = np.fft.ifft2(S, axes=(1, 2))
    return s * aperture_mask[None]

def rma(s, kz, prop, z, inner=None):
    """Range-migration focusing to plane z. A flat cover sheet reflects a plane wave that focuses to a
    uniform complex floor; it is removed coherently by subtracting the complex median over the
    aperture interior (most of which is background)."""
    S = np.fft.fft2(s, axes=(1, 2))
    img = np.fft.ifft2((S * np.exp(1j * kz * z) * prop).sum(axis=0))
    if inner is not None:
        img = img - (np.median(img[inner].real) + 1j * np.median(img[inner].imag))
    return np.abs(img)

# ---------------- target shapes (mm coordinates) ----------------
def rot(X, Y, cx, cy, ang):
    c, s = np.cos(ang), np.sin(ang)
    return (X - cx) * c + (Y - cy) * s, -(X - cx) * s + (Y - cy) * c

def shape_mask(kind, X, Y, cx, cy, size, ang, aspect):
    u, v = rot(X, Y, cx, cy, ang)
    if kind == 'strip':                       # ruler / blade-like strip
        return (np.abs(u) <= size / 2) & (np.abs(v) <= size * aspect / 2)
    if kind == 'disc':                        # coin / washer
        return u ** 2 + v ** 2 <= (size / 2) ** 2
    if kind == 'ring':
        r2 = u ** 2 + v ** 2
        return (r2 <= (size / 2) ** 2) & (r2 >= (size * 0.3) ** 2)
    if kind == 'L':
        w = size * max(aspect, 0.2)
        return ((np.abs(u) <= size / 2) & (np.abs(v) <= w / 2)) | ((np.abs(u + size / 2 - w / 2) <= w / 2) & (np.abs(v - size / 4) <= size / 4 + w / 2))
    if kind == 'knife':                       # tapered blade + handle
        blade = (u >= -size * 0.1) & (u <= size * 0.6) & (np.abs(v) <= size * 0.07 * (1 - np.clip(u / (size * 0.6), 0, 1) ** 2))
        handle = (u < -size * 0.1) & (u >= -size * 0.4) & (np.abs(v) <= size * 0.06)
        return blade | handle
    raise ValueError(kind)

def surface(mask, X, Y, k0, metal, rough):
    """Complex reflectivity of one object: |Gamma|, tilt, curvature, roughness and (dielectric) thickness ripple."""
    g = rng_np.uniform(0.92, 1.0) if metal else rng_np.uniform(0.10, 0.35)
    tilt = np.deg2rad(rng_np.uniform(0, 6)); az = rng_np.uniform(0, 2 * np.pi)
    curv = rng_np.uniform(0, 1 / 300.0)                       # 1/mm, up to ~300 mm radius
    xm, ym = X[mask].mean(), Y[mask].mean()
    h = np.tan(tilt) * ((X - xm) * np.cos(az) + (Y - ym) * np.sin(az)) + curv * ((X - xm) ** 2 + (Y - ym) ** 2) / 2
    phase = 2 * k0 * h * 1e-3 + rough * rng_np.standard_normal(X.shape)
    amp = g * (1 if metal else rng_np.uniform(0.7, 1.3, X.shape) ** 0.5)
    return mask * amp * np.exp(1j * phase), g

def random_scene(X, Y, k0, n_obj=1, cover_p=0.5, field=None):
    t = np.zeros(X.shape, complex); objs = []
    lim = (field or X.max() * 2) * 0.30
    for _ in range(n_obj):
        kind = rng_np.choice(['strip', 'disc', 'ring', 'L', 'knife'])
        metal = bool(rng_np.random() < 0.5)
        size = rng_np.uniform(12, 60) if kind != 'knife' else rng_np.uniform(50, 80)
        m = shape_mask(kind, X, Y, rng_np.uniform(-lim, lim), rng_np.uniform(-lim, lim), size,
                       rng_np.uniform(0, np.pi), rng_np.uniform(0.15, 0.5))
        if m.sum() < 20:
            continue
        refl, g = surface(m, X, Y, k0, metal, rough=rng_np.uniform(0, 0.6))
        t = np.where(m, refl, t); objs.append({'kind': kind, 'metal': metal, 'gamma': g, 'mask': m})
    planes = [(t, Z0)]
    cover = None
    if rng_np.random() < cover_p:              # low-loss cover sheet 10-40 mm in front of the targets
        gc = rng_np.uniform(0.05, 0.3); dz = rng_np.uniform(0.010, 0.040)
        planes = [(t * (1 - gc ** 2), Z0), (np.full(X.shape, gc, complex), Z0 - dz)]
        cover = {'gamma': gc, 'dz_mm': dz * 1e3}
    return planes, objs, cover

# ---------------- features + simple model ----------------
FEATS = ['peak_gamma', 'mean_gamma', 'p90_gamma', 'sqrt_area_mm', 'bright_fraction']
def object_features(img, mask_guess, step_mm):
    vals = img[mask_guess]
    return [float(vals.max()), float(vals.mean()), float(np.percentile(vals, 90)),
            float(np.sqrt(mask_guess.sum()) * step_mm), float(np.mean(vals > 0.5))]

def segment(img, inner, thr=0.07, min_px=30):
    """Absolute, plate-calibrated threshold (|Gamma| units) so weak dielectrics are found even next
    to bright metal; light smoothing only for the mask; only inside the aperture interior (edge
    ringing excluded). Same function for training and the demo."""
    sm = ndimage.gaussian_filter(img, 1.2)
    m = ndimage.binary_opening((sm > thr) & inner, iterations=1)
    lab, n = ndimage.label(m)
    return [lab == i for i in range(1, n + 1) if (lab == i).sum() >= min_px]

class Logistic:
    def fit(self, X, y, iters=4000, lr=0.2, l2=1e-3):
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.mu) / self.sd; w = np.zeros(Z.shape[1]); b = 0.0
        pos = y.mean(); cw = np.where(y == 1, 0.5 / pos, 0.5 / (1 - pos))   # class-balanced
        for _ in range(iters):
            p = 1 / (1 + np.exp(-(Z @ w + b)))
            gr = cw * (p - y)
            w -= lr * (Z.T @ gr / len(y) + l2 * w); b -= lr * gr.mean()
        self.w, self.b = w, b; return self
    def proba(self, X):
        return 1 / (1 + np.exp(-(((X - self.mu) / self.sd) @ self.w + self.b)))
    def to_json(self):
        return {'features': FEATS, 'mu': self.mu.tolist(), 'sd': self.sd.tolist(), 'w': self.w.tolist(), 'b': float(self.b)}

def balanced_acc(y, yp):
    tpr = np.mean(yp[y == 1] == 1); tnr = np.mean(yp[y == 0] == 0); return 0.5 * (tpr + tnr), tpr, tnr

# ---------------- main ----------------
def calib_constant(X, kz, prop, apm, n):
    plate = np.ones(X.shape, complex)
    img = rma(forward([(plate, Z0)], kz, prop, apm), kz, prop, Z0)
    return float(img[n // 2 - 4:n // 2 + 4, n // 2 - 4:n // 2 + 4].mean())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--train-scenes', type=int, default=500)
    ap.add_argument('--snr-db', type=float, default=25.0, help='per-sample SNR of a metal echo')
    args = ap.parse_args()
    t0 = time.time()

    # Training geometry: 160 mm field, 100 mm aperture (fast); demo geometry below uses 200 mm.
    X, Y, d = make_grid(160); n = X.shape[0]; nf = 24
    f, k, kz, prop = kspace(n, d, nf); k0 = k.mean()
    apm = ((np.abs(X) <= 50) & (np.abs(Y) <= 50)).astype(float)
    cal = calib_constant(X, kz, prop, apm, n)
    inner = (np.abs(X) <= 44) & (np.abs(Y) <= 44)
    noise_rms = 10 ** (-args.snr_db / 20)

    rows, labels, meta = [], [], []
    for i in range(args.train_scenes):
        planes, objs, cover = random_scene(X, Y, k0, n_obj=1, field=90)
        if not objs:
            continue
        s = forward(planes, kz, prop, apm)
        s = s + apm[None] * noise_rms * (rng_np.standard_normal(s.shape) + 1j * rng_np.standard_normal(s.shape)) / np.sqrt(2)
        img = rma(s, kz, prop, Z0, inner) / cal
        truth = objs[0]
        segs = segment(img, inner)
        if not segs:
            rows.append(None); labels.append(int(truth['metal'])); meta.append({'missed': True}); continue
        best = max(segs, key=lambda m: (m & truth['mask']).sum())
        rows.append(object_features(img, best, d * 1e3)); labels.append(int(truth['metal']))
        meta.append({'kind': truth['kind'], 'gamma': truth['gamma'], 'cover': cover is not None,
                     'size_mm': float(np.sqrt(truth['mask'].sum()) * d * 1e3), 'missed': False})
    keep = [i for i, r in enumerate(rows) if r is not None]
    Xf = np.array([rows[i] for i in keep]); yf = np.array([labels[i] for i in keep])
    mf = [meta[i] for i in keep]
    idx = rng_np.permutation(len(yf)); cut = int(0.7 * len(yf)); tr, te = idx[:cut], idx[cut:]
    model = Logistic().fit(Xf[tr], yf[tr])
    pred = (model.proba(Xf[te]) >= 0.5).astype(int)
    ba, tpr, tnr = balanced_acc(yf[te], pred)
    small = np.array([mf[i]['size_mm'] < 20 for i in te]); cov = np.array([mf[i]['cover'] for i in te])
    sub = lambda m: (balanced_acc(yf[te][m], pred[m])[0] if m.sum() and len(set(yf[te][m])) == 2 else None)
    metrics = {'note': 'SIMULATED data with the lab radar parameters; optimistic vs real scans',
               'scenes': len(rows), 'detected_objects': len(yf), 'missed_detections': len(rows) - len(yf),
               'train': int(len(tr)), 'test': int(len(te)), 'balanced_accuracy_test': round(float(ba), 3),
               'metal_recall': round(float(tpr), 3), 'nonmetal_recall': round(float(tnr), 3),
               'balanced_accuracy_small_objects_lt20mm': sub(small), 'balanced_accuracy_with_cover': sub(cov),
               'features': FEATS, 'snr_db': args.snr_db, 'band_GHz': [F0 / 1e9, (F0 + BW) / 1e9], 'standoff_m': Z0,
               'seconds': round(time.time() - t0, 1)}
    (OUT / 'classifier.json').write_text(json.dumps(model.to_json(), indent=2))
    (OUT / 'metrics.json').write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))

    # ---------------- demo scene (proposal geometry: 200 mm aperture, 250 mm standoff) ----------------
    Xd, Yd, dd = make_grid(240); nd = Xd.shape[0]; nfd = 32
    fdm, kd, kzd, propd = kspace(nd, dd, nfd); k0d = kd.mean()
    apd = ((np.abs(Xd) <= 100) & (np.abs(Yd) <= 100)).astype(float)
    cald = calib_constant(Xd, kzd, propd, apd, nd)
    innerd = (np.abs(Xd) <= 94) & (np.abs(Yd) <= 94)
    scene = [('knife', True, (-35, 30), 150, np.deg2rad(10), 0.3, 'metal knife'),
             ('strip', False, (20, -45), 140, np.deg2rad(-5), 0.22, 'plastic ruler'),
             ('disc', True, (70, 72), 24, 0.0, 0.3, 'metal coin')]
    t = np.zeros(Xd.shape, complex); truth = []
    for kind, metal, (cx, cy), size, ang, asp, name in scene:
        m = shape_mask(kind, Xd, Yd, cx, cy, size, ang, asp)
        refl, g = surface(m, Xd, Yd, k0d, metal, rough=0.3)
        t = np.where(m, refl, t); truth.append((name, metal, m))
    gc, dz = 0.12, 0.020                                  # cardboard-like cover 20 mm in front
    planes = [(t * (1 - gc ** 2), Z0), (np.full(Xd.shape, gc, complex), Z0 - dz)]
    s = forward(planes, kzd, propd, apd)
    s = s + apd[None] * noise_rms * (rng_np.standard_normal(s.shape) + 1j * rng_np.standard_normal(s.shape)) / np.sqrt(2)
    img = rma(s, kzd, propd, Z0, innerd) / cald
    results = []
    for m in segment(img, innerd):
        x = np.array([object_features(img, m, dd * 1e3)]); p = float(model.proba(x)[0])
        yy, xx = np.nonzero(m)
        results.append({'p_metal': p, 'bbox_mm': [float(Xd[0, xx.min()]), float(Xd[0, xx.max()]),
                                                  float(Yd[yy.min(), 0]), float(Yd[yy.max(), 0])],
                        'peak_gamma': x[0, 0], 'size_mm': x[0, 3]})
    (OUT / 'demo_scene_results.json').write_text(json.dumps(results, indent=2, default=float))

    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    ext = [Xd.min(), Xd.max(), Yd.min(), Yd.max()]
    fig, ax = plt.subplots(1, 3, figsize=(17, 6))
    gt = np.zeros(Xd.shape)
    for name, metal, m in truth: gt[m] = 1.0 if metal else 0.25
    ax[0].imshow(gt, origin='lower', extent=ext, cmap='gray', vmin=0, vmax=1)
    for name, metal, m in truth:
        yy, xx = np.nonzero(m); ax[0].text(Xd[0, xx].mean(), Yd[yy, 0].max() + 6, name, color='w', ha='center', fontsize=9)
    ax[0].add_patch(Rectangle((-100, -100), 200, 200, fill=False, ec='c', ls='--')); ax[0].text(-98, 103, '200 mm scan aperture', color='c', fontsize=8)
    ax[0].set(title='Ground truth (behind a cardboard cover)', xlabel='mm', ylabel='mm')
    raw = np.abs(s).sum(axis=0); ax[1].imshow(raw, origin='lower', extent=ext, cmap='viridis')
    ax[1].set(title='Raw scan energy before focusing', xlabel='mm')
    im = ax[2].imshow(np.clip(img, 0, 1.2), origin='lower', extent=ext, cmap='inferno', vmin=0, vmax=1.0)
    for r in results:
        x0, x1, y0, y1 = r['bbox_mm']; metal = r['p_metal'] >= 0.5
        ax[2].add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec='deepskyblue' if metal else 'lime', lw=1.8))
        ax[2].text(x0, y1 + 3, f"{'METAL' if metal else 'NON-METAL'} {max(r['p_metal'], 1 - r['p_metal']):.0%}",
                   color='deepskyblue' if metal else 'lime', fontsize=9, weight='bold')
    ax[2].set(title='Range-migration reconstruction + learned classifier', xlabel='mm')
    fig.colorbar(im, ax=ax[2], label='reflectivity |Gamma| (plate-calibrated)')
    fig.suptitle(f"SIMULATED scan with the lab radar's parameters ({F0/1e9:.2f}-{(F0+BW)/1e9:.2f} GHz, 250 mm standoff, "
                 f"1.25 mm steps) - held-out balanced accuracy {metrics['balanced_accuracy_test']:.0%} (simulation)", fontsize=11)
    fig.tight_layout(); fig.savefig(OUT / 'demo_reconstruction.png', dpi=120)

    # Full-screen 16:9 frames for the video (1920x1080, no black bands): raw -> focused -> labelled.
    def frame(name, data, title, cmap, vmax, boxes):
        fg = plt.figure(figsize=(16, 9), dpi=120, facecolor='black')
        axf = fg.add_axes([0.25, 0.08, 0.5, 0.80]); axf.set_facecolor('black')
        axf.imshow(data, origin='lower', extent=ext, cmap=cmap, vmin=0, vmax=vmax)
        axf.set_xlim(-110, 110); axf.set_ylim(-110, 110); axf.axis('off')
        if boxes:
            for r in results:
                x0, x1, y0, y1 = r['bbox_mm']; metal = r['p_metal'] >= 0.5; col = 'deepskyblue' if metal else 'lime'
                axf.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=col, lw=3))
                axf.text(x0, y1 + 4, f"{'METAL' if metal else 'NON-METAL'} {max(r['p_metal'], 1 - r['p_metal']):.0%}",
                         color=col, fontsize=20, weight='bold')
        fg.text(0.5, 0.94, title, color='white', ha='center', fontsize=30, weight='bold')
        fg.text(0.5, 0.025, 'SIMULATED with our radar\'s real parameters (60-64 GHz, 250 mm standoff) - real scans need the XY scanner',
                color='#bbbbbb', ha='center', fontsize=15)
        fg.savefig(OUT / name, dpi=120, facecolor='black'); plt.close(fg)
    frame('video_frame_1_raw.png', raw, '1. Raw radar scan (hidden objects are blurred)', 'viridis', raw.max(), False)
    frame('video_frame_2_focused.png', np.clip(img, 0, 1.2), '2. Range-migration focusing reveals the shapes', 'inferno', 1.0, False)
    frame('video_frame_3_labeled.png', np.clip(img, 0, 1.2), '3. Trained model labels metal vs non-metal', 'inferno', 1.0, True)

    fig2, ax2 = plt.subplots(1, 2, figsize=(12, 4.8))
    pm = model.proba(Xf[te])
    ax2[0].hist(pm[yf[te] == 1], bins=20, alpha=.7, label='metal objects'); ax2[0].hist(pm[yf[te] == 0], bins=20, alpha=.7, label='non-metal objects')
    ax2[0].axvline(.5, color='k', ls='--'); ax2[0].set(xlabel='model P(metal)', ylabel='held-out objects', title='Model output on unseen simulated objects'); ax2[0].legend()
    cm = np.array([[np.sum((yf[te] == a) & (pred == b)) for b in (1, 0)] for a in (1, 0)])
    ax2[1].imshow(cm, cmap='Blues'); [ax2[1].text(j, i, cm[i, j], ha='center', va='center', fontsize=14) for i in range(2) for j in range(2)]
    ax2[1].set(xticks=[0, 1], yticks=[0, 1], xticklabels=['pred metal', 'pred non-metal'], yticklabels=['metal', 'non-metal'],
               title=f"Balanced accuracy {ba:.0%} (simulated, n={len(te)})")
    fig2.tight_layout(); fig2.savefig(OUT / 'training_results.png', dpi=120)
    print('figures:', OUT / 'demo_reconstruction.png', OUT / 'training_results.png', f'({time.time() - t0:.0f} s)')

if __name__ == '__main__':
    main()
