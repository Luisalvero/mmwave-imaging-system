"""Live IWR6843AOP + DCA1000 radar viewer with a near "contact zone" and lidar-style points.

Run through Start-LiveView.ps1 (which configures the radar and the DCA first).
Real data only: frames that overlap any lost packet are discarded, never filled.

Panels
  1. Live range profile (object minus empty scene), with the contact zone shaded.
  2. Top-down direction map at the detected range (12 virtual antennas, ~25-30 deg beams).
  3. Lidar-style accumulated points (x, y top-down; colour = distance from chip), fading.
Keys: b = re-learn empty scene, c = clear points, r = start/stop recording, q = quit.

Limits (shown in the window): one fixed radar gives LOCATION of the strongest reflector per
frame, not shape. Shape needs a known-motion aperture (turntable ISAR or the XY scanner).
"""
import argparse, collections, json, os, socket, struct, subprocess, sys, threading, time
from pathlib import Path
import numpy as np
from radar_config import ROOT, PC_IP, DCA_IP, INVOKE_STUDIO, LUA_DIR, DATA_DIR, LOG_DIR, CAPTURE_DIR

C = 299_792_458.0
LOOPS, TX, RX, N = 16, 3, 4, 256
FRAME_BYTES = LOOPS * TX * RX * N * 4
RX_POS = np.array([[1, 0], [1, 1], [0, 0], [0, 1]], float)   # TI SWRU546E Fig. 4-8 (lambda/2 units)
TX_POS = np.array([[0, 2], [2, 0], [0, 0]], float)
RX_SIGN = np.array([-1, 1, -1, 1], float)                    # RX1/RX3 180 deg inverted

ap = argparse.ArgumentParser()
ap.add_argument('--seconds', type=float, default=60)
ap.add_argument('--near', type=float, default=0.12, help='closest usable range (m); antenna leakage below')
ap.add_argument('--zone', type=float, default=0.30, help='contact zone limit (m)')
ap.add_argument('--threshold-db', type=float, default=12.0, help='detection margin over empty-scene residual')
ap.add_argument('--bg-frames', type=int, default=30, help='frames used to learn the empty scene')
ap.add_argument('--persist', type=float, default=6.0, help='seconds a lidar point stays visible')
ap.add_argument('--record-dir', type=Path, default=None, help='where r-key recordings are saved')
ap.add_argument('--no-start', action='store_true', help='do not call Studio StartFrame (testing)')
ap.add_argument('--objects', default='knife:metal,ruler:plastic,hand:skin (water)',
                help='names taught with keys 1,2,3 as name:material, comma-separated')
args = ap.parse_args()

PS32 = str(Path(os.environ.get('WINDIR', r'C:\Windows')) / 'SysWOW64' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe')
def studio(lua):
    return subprocess.run([PS32, '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File',
                           str(INVOKE_STUDIO), '-LuaFile', str(LUA_DIR / lua)], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=60).returncode

# ---------------------------------------------------------------- DCA sockets
control = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); control.bind((PC_IP, 4096)); control.settimeout(2)
data = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
data.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16 * 1024 * 1024); data.bind((PC_IP, 4098)); data.settimeout(0.2)

def command(code):
    control.sendto(struct.pack('<HHHH', 0xA55A, code, 0, 0xEEAA), (DCA_IP, 4096))
    end = time.monotonic() + 2
    while time.monotonic() < end:
        try:
            reply, remote = control.recvfrom(2048)
        except socket.timeout:
            break
        if remote[0] == DCA_IP and len(reply) == 8:
            h, c, s, f = struct.unpack('<HHHH', reply)
            if h == 0xA55A and f == 0xEEAA and c == code:
                return s
    raise TimeoutError(f'No DCA1000 acknowledgement for command {code:#x}')

# ---------------------------------------------------------------- receiver thread
frames = collections.deque(maxlen=200)          # (frame_index, t_arrival, bytes) good frames only
stats = {'packets': 0, 'lost_bytes': 0, 'bad_frames': 0, 'good_frames': 0}
stop_evt = threading.Event()

def receiver():
    buf = bytearray(); buf_start = 0; bad = []           # bad = [(start, end)) stream ranges with loss
    while not stop_evt.is_set():
        try:
            pkt, remote = data.recvfrom(65535)
        except socket.timeout:
            continue
        if remote[0] != DCA_IP or len(pkt) < 10:
            continue
        stats['packets'] += 1
        off = int.from_bytes(pkt[4:10], 'little'); payload = pkt[10:]
        end = buf_start + len(buf)
        if off > end:                                    # gap: keep alignment, mark range unusable
            bad.append((end, off)); stats['lost_bytes'] += off - end
            buf.extend(bytes(off - end))
        elif off < end:                                  # late/duplicate: its frame is already judged
            continue
        buf.extend(payload)
        while len(buf) >= FRAME_BYTES:
            fs, fe = buf_start, buf_start + FRAME_BYTES
            ok = not any(s < fe and e > fs for s, e in bad)
            if ok:
                frames.append((fs // FRAME_BYTES, time.monotonic(), bytes(buf[:FRAME_BYTES])))
                stats['good_frames'] += 1
            else:
                stats['bad_frames'] += 1
            del buf[:FRAME_BYTES]; buf_start = fe
            bad = [(s, e) for s, e in bad if e > buf_start]

# ---------------------------------------------------------------- processing
rr = C * 10e6 / (2 * 120e12 * N)
rng = np.arange(N // 2) * rr
kmax_show = int(0.8 / rr) + 1
gate = np.flatnonzero((rng >= args.near) & (rng <= args.zone))
win = np.hanning(N).astype(np.float32)
pos = np.array([TX_POS[t] + RX_POS[r] for t in range(TX) for r in range(RX)])
g = np.linspace(-0.95, 0.95, 77); U, V = np.meshgrid(g, g); inside = U ** 2 + V ** 2 < 0.95 ** 2
steer = np.exp(-1j * np.pi * (pos[:, 0, None, None] * U + pos[:, 1, None, None] * V))

def snapshot(raw):
    i16 = np.frombuffer(raw, dtype='<i2').reshape(-1, 4).astype(np.float32)
    x = np.empty(i16.shape[0] * 2, np.complex64)
    x[0::2] = i16[:, 0] + 1j * i16[:, 2]; x[1::2] = i16[:, 1] + 1j * i16[:, 3]   # verified layout
    cube = x.reshape(LOOPS, TX, RX, N); cube = cube - cube.mean(axis=3, keepdims=True)
    spec = np.fft.fft(cube * win, axis=3)[..., :N // 2]
    return spec.mean(axis=0) * RX_SIGN[None, :, None]                            # (tx, rx, bin)

state = {'bg_sum': None, 'bg_n': 0, 'bg': None, 'res': None, 'res_acc': [], 'learning': True,
         'points': collections.deque(), 'rec': None, 'rec_t': [], 'last_frame': -1, 'det': None,
         'bg_mag': None, 'feat': collections.deque(maxlen=60), 'last_det_t': 0.0}

# ---- material (metal vs non-metal) --------------------------------------------------------
# Two physical features per detection, median over the last ~0.6 s of detections:
#  reflect_db: echo strength at the object's range (object minus empty), normalised to 25 cm (R^4).
#  shadow_db : how much the strong FAR echoes of the empty scene (e.g. the ceiling) drop while the
#              object is present. 60 GHz passes through thin plastic/cardboard/wood but metal blocks it.
CAL_PATH = DATA_DIR / 'material-calibration.json'
calib = json.loads(CAL_PATH.read_text()) if CAL_PATH.exists() else {}
CAL_METHOD = 'peak90-v1'
if calib and calib.get('method') != CAL_METHOD:   # references taken with the older median method
    calib = {}                                      # are not comparable with peak features: ignore them

# "Tilt and look": while an object stays in the zone (up to the last 3 s of detections), use the
# 90th percentile of the echo features. A curved or angled METAL surface produces a strong specular
# glint whenever some part of it faces the chip; a dielectric can never exceed its own |Gamma|
# however it is turned. Range is the median sub-bin centroid.
def peak_features():
    a = np.array(state['feat'])
    return [float(np.percentile(a[:, 0], 90)), float(np.percentile(a[:, 1], 90)),
            float(np.percentile(a[:, 2], 90)), float(np.median(a[:, 3]))]

def material_features(s, diff, prof, k):
    """Returns (reflect_db, shadow_db, echo_db, range_m).
    echo_db: coherent echo energy of the object (object minus empty) summed over bins k-1..k+1
    (removes range-bin scalloping), averaged over the 12 virtual channels. Used by the
    reflectivity meter against a flat metal plate reference."""
    R = rng[k]
    reflect = float(prof[k] + 40 * np.log10(R / 0.25))
    cur = np.abs(s).mean(axis=(0, 1)); bgm = state['bg_mag']
    far_mask = (rng >= R + 0.25) & (rng <= 6.0)
    for n_b in range(2, 7):                 # skip plate<->board multiple-bounce echoes at n*R (seen with flat metal)
        far_mask &= np.abs(rng - n_b * R) > 0.08
    far = np.flatnonzero(far_mask)
    far_db = 20 * np.log10(bgm[far] + 1e-6)
    strong = far[far_db >= far_db.max() - 10]           # the clearly visible far reflectors
    shadow = float(20 * np.log10(bgm[strong].mean() / (cur[strong].mean() + 1e-6)))
    lo, hi = max(k - 1, 0), min(k + 2, diff.shape[2])
    e_bins = np.mean(np.abs(diff[:, :, lo:hi]) ** 2, axis=(0, 1))          # energy per neighbouring bin
    echo = float(10 * np.log10(e_bins.sum() + 1e-12))
    R_c = float(np.sum(rng[lo:hi] * e_bins) / (e_bins.sum() + 1e-12))     # sub-bin range (energy centroid)
    # multi-bounce: echo energy at twice the object's distance (object <-> radar board), relative to the
    # direct echo. Large flat conductors bounce strongly; weak reflectors' double bounce is ~|Gamma|^2 lower.
    k2 = int(round(2 * R_c / rr)); lo2, hi2 = max(k2 - 1, 0), min(k2 + 2, diff.shape[2])
    e2 = np.mean(np.abs(diff[:, :, lo2:hi2]) ** 2, axis=(0, 1)).sum()
    multibounce = float(10 * np.log10(e2 + 1e-12) - echo)
    return reflect, shadow, echo, R_c, multibounce

# ---- reflectivity meter (mSense-style reference measurement) -------------------------------
# Calibrate once with a FLAT metal plate (|Gamma| = 1), e.g. aluminium foil on cardboard >= 10x10 cm,
# held flat, facing the chip, directly above it (key p). For a flat surface facing the radar the
# specular echo amplitude falls ~1/R, so |Gamma| ~= 10^((echo - echo_plate)/20) * (R / R_plate).
# Valid for flat, roughly beam-facing surfaces >= ~4 cm across, near the calibration distance.
# eps_r assumes a thick, low-loss dielectric half-space: sqrt(eps_r) = (1+|G|)/(1-|G|).
GAMMA_BANDS = [(0.80, 'METAL / conductor', 'tab:blue'),
               (0.50, 'very high permittivity (water, skin, wet material)', 'tab:purple'),
               (0.32, 'glass / ceramic-like', 'tab:olive'),
               (0.12, 'plastic / wood / cardboard-like', 'tab:brown'),
               (0.00, 'very weak reflector (foam, thin, or not facing the chip)', 'tab:gray')]

def reflectivity(f):
    p = calib.get('plate')
    if not p:
        return None
    g = 10 ** ((f[2] - p['echo_db']) / 20) * (f[3] / p['range_m'])
    name, colour = next((n, c) for lim, n, c in GAMMA_BANDS if g >= lim)
    eps = ((1 + g) / (1 - g)) ** 2 if g < 0.95 else float('inf')
    far = abs(f[3] - p['range_m']) > 0.05
    return g, eps, name, colour, far

def classify(f):
    """f = (reflect_db, shadow_db). Returns (label, colour, detail)."""
    if 'metal' in calib and 'nonmetal' in calib:
        m, n = np.array(calib['metal']), np.array(calib['nonmetal']); d = m - n
        if np.dot(d, d) < 4:                       # references too similar to separate
            return 'UNCERTAIN (references too similar - recalibrate)', 'tab:gray', ''
        score = float(np.dot(np.array(f) - n, d) / np.dot(d, d))
        if score >= 0.65: return 'METAL', 'tab:blue', f'score {score:.2f} (calibrated)'
        if score <= 0.35: return 'NON-METAL', 'tab:brown', f'score {score:.2f} (calibrated)'
        return 'UNCERTAIN', 'tab:gray', f'score {score:.2f} (calibrated)'
    sh = f[1]                                      # uncalibrated: shadowing only
    if sh >= 8: return 'METAL (likely, uncalibrated)', 'tab:blue', 'blocks the beam'
    if sh <= 3: return 'NON-METAL (likely, uncalibrated)', 'tab:brown', 'beam passes through'
    return 'UNCERTAIN (uncalibrated)', 'tab:gray', 'press m / n with reference objects'

# ---- taught-object recognition (small closed-set demo, RadarCat-style) --------------------
# Keys 1/2/3 teach the object currently in the zone (~4 s while tilting slowly). Recognition is
# k-nearest-neighbour on a 5-number radar signature of the current look window. It recognises the
# TAUGHT objects only; anything far from all of them is reported as UNKNOWN.
OBJ_PATH = DATA_DIR / 'object-models.json'
OBJ_NAMES = {}
for i, item in enumerate(args.objects.split(','), start=1):
    name, _, mat = item.partition(':'); OBJ_NAMES[str(i)] = (name.strip(), mat.strip() or '?')
objects = json.loads(OBJ_PATH.read_text()) if OBJ_PATH.exists() else {}
SIG_SCALE = np.array([3.0, 3.0, 1.5, 3.0, 4.0])   # dB scales: peak gamma, median gamma, gamma flicker, shadow, multibounce
TEACH_SECONDS = 4.0

def signature():
    """[p90 gamma dB, median gamma dB, std gamma dB, median shadow dB, median multibounce dB] or None."""
    a = np.array(state['feat'])
    if len(a) < 8:
        return None
    r_ref = calib['plate']['range_m'] if 'plate' in calib else 0.185
    plate = calib['plate']['echo_db'] if 'plate' in calib else 0.0
    gdb = a[:, 2] - plate + 20 * np.log10(a[:, 3] / r_ref)   # flat-surface 1/R law, relative to plate
    return [float(np.percentile(gdb, 90)), float(np.median(gdb)), float(np.std(gdb)),
            float(np.median(a[:, 1])), float(np.median(a[:, 4]))]

def recognize(sig):
    if sig is None or len(objects) < 2:
        return None
    X, y = [], []
    for key, m in objects.items():
        for smp in m['samples']:
            X.append(smp); y.append(key)
    X = np.array(X); d = np.sqrt((((X - np.array(sig)) / SIG_SCALE) ** 2).sum(axis=1))
    kk = min(7, len(d)); idx = np.argsort(d)[:kk]
    votes = collections.Counter(y[i] for i in idx); key, n = votes.most_common(1)[0]
    dmin = float(d[idx[0]])
    if dmin > 2.5:
        return {'key': None, 'name': 'UNKNOWN', 'material': 'not a taught object', 'conf': 0.0, 'dist': dmin}
    m = objects[key]
    return {'key': key, 'name': m['name'], 'material': m['material'], 'conf': n / kk, 'dist': dmin}

def learn_reset():
    state.update(bg_sum=None, bg_n=0, bg=None, res=None, res_acc=[], learning=True, bg_mag=None)
    state['feat'].clear()

def process(fidx, t, raw):
    s = snapshot(raw)
    if state['rec'] is not None:
        state['rec'].write(raw); state['rec_t'].append((fidx, t))
    if state['learning']:
        state['bg_sum'] = s if state['bg_sum'] is None else state['bg_sum'] + s
        state['bg_n'] += 1; state['res_acc'].append(s)
        if state['bg_n'] >= args.bg_frames:
            state['bg'] = state['bg_sum'] / state['bg_n']
            res = np.array([np.abs(a - state['bg']).mean(axis=(0, 1)) for a in state['res_acc']])
            state['res'] = 20 * np.log10(res.mean(axis=0) + 1e-6); state['learning'] = False
            state['bg_mag'] = np.abs(state['bg']).mean(axis=(0, 1))
        return None
    diff = s - state['bg']
    prof = 20 * np.log10(np.abs(diff).mean(axis=(0, 1)) + 1e-6)
    margin = prof[gate] - state['res'][gate]
    j = int(np.argmax(margin)); k = int(gate[j])
    det = None
    img = np.abs(np.tensordot(diff[:, :, k].reshape(-1), steer, axes=(0, 0))) ** 2
    img[~inside] = np.nan
    if margin[j] >= args.threshold_db:
        iu, iv = np.unravel_index(np.nanargmax(img), img.shape)
        u, v = U[iu, iv], V[iu, iv]; R = rng[k]
        det = {'range_m': R, 'x': R * u, 'y': R * v, 'z': R * np.sqrt(max(0.0, 1 - u * u - v * v)),
               'margin_db': float(margin[j])}
        state['points'].append((t, det['x'], det['y'], det['z']))
        if t - state['last_det_t'] > 0.5:          # new object/visit: restart the feature window
            state['feat'].clear()
        state['feat'].append(material_features(s, diff, prof, k)); state['last_det_t'] = t
        det['reflect_db'], det['shadow_db'], det['echo_db'], det['feat_range_m'] = peak_features()
        det['looks'] = len(state['feat'])
        det['sig'] = signature()
        tch = state.get('teach')
        if tch and det['sig'] is not None:
            tch['samples'].append(det['sig'])
    tch = state.get('teach')
    if tch and t >= tch['until']:
        state['teach'] = None
        if len(tch['samples']) >= 10:
            name, mat = OBJ_NAMES.get(tch['key'], (f"object {tch['key']}", '?'))
            # Pressing the same key again ADDS a new pose/height/angle (keeps up to the newest 600 samples),
            # so variable objects such as a hand can be taught in several positions.
            old = objects.get(tch['key'], {}).get('samples', [])
            passes = objects.get(tch['key'], {}).get('passes', 0) + 1
            objects[tch['key']] = {'name': name, 'material': mat, 'samples': (old + tch['samples'])[-600:],
                                   'passes': passes, 'taught': time.strftime('%Y-%m-%d %H:%M:%S')}
            OBJ_PATH.write_text(json.dumps(objects, indent=1))
            sig = np.array(tch['samples'])
            log_event('object_taught', key=tch['key'], name=name, material=mat, samples=len(sig),
                      signature_median=[round(float(v), 1) for v in np.median(sig, axis=0)])
        else:
            log_event('teach_failed', key=tch['key'], reason='object not held in the zone long enough',
                      samples=len(tch['samples']))
    return prof, img, k, det

# ---------------------------------------------------------------- GUI
import matplotlib; matplotlib.use('TkAgg'); import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
fig = plt.figure(figsize=(15, 6.2))
axr = fig.add_subplot(1, 3, 1); axm = fig.add_subplot(1, 3, 2); axp = fig.add_subplot(1, 3, 3)
line, = axr.plot(rng[:kmax_show], np.zeros(kmax_show), lw=1.5)
resl, = axr.plot(rng[:kmax_show], np.zeros(kmax_show), lw=.8, ls='--', color='gray', label='empty-scene residual')
axr.axvspan(args.near, args.zone, color='tab:green', alpha=.12, label=f'contact zone {args.near*100:.0f}-{args.zone*100:.0f} cm')
axr.set(xlim=(0, rng[kmax_show - 1]), ylim=(30, 110), xlabel='distance from chip (m)', ylabel='dB (object minus empty)',
        title='Live range'); axr.legend(loc='upper right', fontsize=8); axr.grid(alpha=.3)
ext = [-100 * args.zone, 100 * args.zone, -100 * args.zone, 100 * args.zone]
im = axm.imshow(np.full(U.shape, np.nan), origin='lower', extent=ext, cmap='inferno', vmin=-15, vmax=0)
mark, = axm.plot([], [], 'c+', ms=16, mew=2)
axm.set(xlabel='cm (chip azimuth axis)', ylabel='cm (chip elevation axis)', title='Direction at detected range')
sc = axp.scatter([], [], c=[], cmap='viridis', vmin=args.near * 100, vmax=args.zone * 100, s=40)
axp.set(xlim=ext[:2], ylim=ext[2:], xlabel='cm', ylabel='cm', title=f'Lidar-style points (last {args.persist:.0f} s)')
axp.set_aspect('equal'); axp.grid(alpha=.3); fig.colorbar(sc, ax=axp, label='distance from chip (cm)')
status = fig.text(0.5, 0.955, 'starting...', ha='center', fontsize=13, weight='bold')
material = fig.text(0.5, 0.905, '', ha='center', fontsize=20, weight='bold')
featx = fig.text(0.5, 0.875, '', ha='center', fontsize=10, color='dimgray')
fig.text(0.5, 0.015, 'REAL radar data. One fixed radar = location of strongest reflector (~25-30 deg beam), not shape. '
         'Keys: b re-learn empty | 1/2/3 TEACH ' + ' / '.join(n for n, _ in OBJ_NAMES.values()) +
         ' | 0 forget objects | p metal plate ref | x clear refs | c clear | r record | q quit',
         ha='center', fontsize=9)
t_start = [None]

# ---- live event log (JSON lines) so the session can be followed from outside the window ----
EVENT_LOG = LOG_DIR / 'live-events.jsonl'
_last_log = [0.0]
def log_event(kind, **kw):
    rec = {'t': time.strftime('%H:%M:%S'), 'event': kind, **kw}
    with open(EVENT_LOG, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(rec, default=float) + '\n')

def on_key(ev):
    ok_feat = len(state['feat']) >= 5 and time.monotonic() - state['last_det_t'] < 0.5
    if ev.key in ('b', 'c', 'm', 'n', 'p', 'x', 'r', 'q', '0', '1', '2', '3'):
        log_event('key', key=ev.key, object_in_zone_now=ok_feat, looks=len(state['feat']))
    if ev.key in ('1', '2', '3'):
        if ok_feat and not state.get('teach'):
            state['teach'] = {'key': ev.key, 'until': time.monotonic() + TEACH_SECONDS, 'samples': []}
            log_event('teach_start', key=ev.key, name=OBJ_NAMES.get(ev.key, ('?',))[0])
        elif not ok_feat:
            log_event('key_ignored', key=ev.key, reason='hold the object in the zone first, then press the key')
        return
    if ev.key == '0':
        objects.clear()
        if OBJ_PATH.exists(): OBJ_PATH.unlink()
        return
    if ev.key in ('m', 'n', 'p') and not ok_feat:
        log_event('key_ignored', key=ev.key, reason='no object currently detected in the zone (need >= 5 looks)')
    if ev.key == 'b': learn_reset()
    elif ev.key == 'c': state['points'].clear()
    elif ev.key in ('m', 'n', 'p') and len(state['feat']) >= 5 and time.monotonic() - state['last_det_t'] < 0.5:
        f = peak_features()
        calib['method'] = CAL_METHOD
        if ev.key == 'p':                       # flat metal plate reference for the reflectivity meter
            calib['plate'] = {'echo_db': f[2], 'range_m': f[3], 'saved': time.strftime('%Y-%m-%d %H:%M:%S')}
        else:
            calib['metal' if ev.key == 'm' else 'nonmetal'] = f[:2]
        CAL_PATH.write_text(json.dumps(calib, indent=2))
        log_event('calibration_saved', key=ev.key, reflect_db=f[0], shadow_db=f[1], echo_db=f[2], range_m=f[3])
    elif ev.key == 'x':
        calib.clear()
        if CAL_PATH.exists(): CAL_PATH.unlink()
    elif ev.key == 'q': plt.close(fig)
    elif ev.key == 'r':
        if state['rec'] is None:
            d = args.record_dir or CAPTURE_DIR
            name = d / time.strftime('live_record_%Y%m%d_%H%M%S.bin'); state['rec'] = open(name, 'wb')
            state['rec_name'] = name; state['rec_t'] = []
        else:
            close_recording()
fig.canvas.mpl_connect('key_press_event', on_key)

def close_recording():
    if state['rec'] is None: return
    state['rec'].close(); name = state['rec_name']
    meta = {'frames': len(state['rec_t']), 'frame_bytes': FRAME_BYTES, 'loops': LOOPS, 'tx_order': 'TX0,TX1,TX2',
            'rx': RX, 'samples': N, 'frame_period_s': 0.05, 'layout': 'TI 2-lane [I0 I1 Q0 Q1]',
            'frame_index_and_arrival_time': state['rec_t'], 'note': 'only gap-free frames are stored'}
    name.with_suffix('.json').write_text(json.dumps(meta)); state['rec'] = None

def periodic_log(det, label):
    now = time.monotonic()
    if now - _last_log[0] < 0.5:
        return
    _last_log[0] = now
    entry = {'learning': state['learning'], 'detected': bool(det), 'label': label,
             'good_frames': stats['good_frames'], 'lost_frames': stats['bad_frames'], 'plate_cal': 'plate' in calib}
    if det:
        rf = reflectivity((det['reflect_db'], det['shadow_db'], det['echo_db'], det['feat_range_m']))
        entry.update(range_cm=round(det['feat_range_m'] * 100, 1), x_cm=round(det['x'] * 100, 1), y_cm=round(det['y'] * 100, 1),
                     margin_db=round(det['margin_db'], 1), reflect_db=round(det['reflect_db'], 1),
                     shadow_db=round(det['shadow_db'], 1), echo_db=round(det['echo_db'], 1), looks=det['looks'])
        if rf:
            entry.update(gamma=round(rf[0], 2), eps_r=(None if rf[1] == float('inf') else round(rf[1], 1)),
                         far_from_plate_distance=rf[4])
        if det.get('sig') is not None:
            entry['signature'] = [round(v, 1) for v in det['sig']]
        if det.get('recog'):
            entry['recognized'] = det['recog']['name']; entry['recog_conf'] = round(det['recog']['conf'], 2)
            entry['recog_dist'] = round(det['recog']['dist'], 2)
    if state.get('teach'):
        entry['teaching'] = state['teach']['key']
    log_event('status', **entry)

def update(_):
    if args.seconds > 0 and t_start[0] is not None and time.monotonic() - t_start[0] > args.seconds + 2:
        plt.close(fig); return
    out = None
    while frames:
        fidx, t, raw = frames.popleft()
        r = process(fidx, t, raw)
        if r is not None: out = r
    now = time.monotonic()
    while state['points'] and now - state['points'][0][0] > args.persist:
        state['points'].popleft()
    rec = '  [REC]' if state['rec'] is not None else ''
    lost = f"  lost frames {stats['bad_frames']}" if stats['bad_frames'] else ''
    if state['learning']:
        status.set_text(f"Learning empty scene - keep the zone clear ({state['bg_n']}/{args.bg_frames}){rec}{lost}")
        status.set_color('tab:orange'); periodic_log(None, 'learning empty scene'); return
    if out is None: return
    prof, img, k, det = out
    line.set_ydata(prof[:kmax_show]); resl.set_ydata(state['res'][:kmax_show])
    # Only show a direction map when something is actually detected; otherwise it is normalised noise.
    im.set_data(10 * np.log10(img / np.nanmax(img)) if det else np.full(U.shape, np.nan))
    refs = ' | '.join(f"{k_} ref: reflect {v[0]:.0f} dB, shadow {v[1]:.1f} dB" for k_, v in calib.items() if k_ in ('metal', 'nonmetal'))
    if 'plate' in calib:
        refs = (f"plate ref @ {calib['plate']['range_m'] * 100:.0f} cm" + (f" | {refs}" if refs else ''))
    if det:
        feats = (det['reflect_db'], det['shadow_db'], det['echo_db'], det['feat_range_m'])
        rf = reflectivity(feats)
        if rf:                                   # calibrated reflectivity meter takes priority
            g, eps, name, colour, far = rf
            eps_txt = 'conductor' if eps == float('inf') else f'eps_r ~ {eps:.1f}'
            material.set_text(f"|Gamma| ~ {g:.2f}  ->  {name}"); material.set_color(colour)
            warn = '   (move to within 5 cm of the plate distance for a valid reading)' if far else ''
            featx.set_text(f"{eps_txt}   shadowing of far echoes {det['shadow_db']:.1f} dB   "
                           f"[{det['looks']} looks - tilt/turn slowly ~2 s]{warn}\n{refs}")
        else:
            label, colour, detail = classify((det['reflect_db'], det['shadow_db']))
            material.set_text(label); material.set_color(colour)
            featx.set_text(f"reflection {det['reflect_db']:.0f} dB (at 25 cm)   shadowing of far echoes {det['shadow_db']:.1f} dB"
                           f"   {detail}   [{det['looks']} looks - tilt/turn slowly ~2 s]" + (f"\n{refs}" if refs else
                           '\n(one-time setup: flat foil plate ~25 cm above the chip, press p)'))
        # Taught-object recognition overrides the big label once >= 2 objects are taught.
        recog = recognize(det.get('sig')); det['recog'] = recog
        taught = ', '.join(f"{k_}={m['name']} x{m.get('passes', 1)}" for k_, m in sorted(objects.items()))
        if recog:
            meter = material.get_text()
            if recog['key'] is None:
                material.set_text('UNKNOWN object (not one of the taught ones)'); material.set_color('tab:gray')
            else:
                material.set_text(f"{recog['name'].upper()}  -  {recog['material']}   ({recog['conf']:.0%})")
                material.set_color('tab:green')
            featx.set_text(f"meter: {meter}   |   match distance {recog['dist']:.1f}   |   taught: {taught}")
        elif len(objects) < 2:
            featx.set_text(featx.get_text() + f"\nteach objects: hold one in the zone and press 1/2/3"
                           f"{' (taught: ' + taught + ')' if taught else ''}")
    else:
        material.set_text(''); featx.set_text(refs)
    tch = state.get('teach')
    if det:
        mark.set_data([100 * det['x']], [100 * det['y']])
        status.set_text(f"OBJECT IN ZONE: {det['range_m'] * 100:.0f} cm  (+{det['margin_db']:.0f} dB){rec}{lost}")
        status.set_color('tab:red')
        if tch:
            left = max(0.0, tch['until'] - time.monotonic())
            status.set_text(f"TEACHING {OBJ_NAMES.get(tch['key'], ('?',))[0].upper()}: {left:.1f} s left - tilt/turn it slowly "
                            f"({len(tch['samples'])} samples){rec}{lost}")
            status.set_color('tab:purple')
    else:
        mark.set_data([], []); status.set_text(f'Nothing within {args.zone * 100:.0f} cm{rec}{lost}'); status.set_color('tab:green')
    periodic_log(det, material.get_text() if det else 'nothing in zone')
    if state['points']:
        p = np.array([(x, y, z) for _, x, y, z in state['points']]) * 100
        sc.set_offsets(p[:, :2]); sc.set_array(p[:, 2])
    else:
        sc.set_offsets(np.empty((0, 2))); sc.set_array(np.array([]))

rx_thread = threading.Thread(target=receiver, daemon=True)
try:
    command(9); command(5)
    rx_thread.start()
    print('RECORDER_READY', flush=True)
    log_event('session_start', seconds=args.seconds, zone_m=args.zone, plate_cal=('plate' in calib))
    if not args.no_start:
        if studio('start-frames.lua') != 0:
            raise SystemExit('Studio StartFrame failed')
    t_start[0] = time.monotonic()
    anim = FuncAnimation(fig, update, interval=100, cache_frame_data=False)
    try:                                    # open in front of mmWave Studio, then behave normally
        w = fig.canvas.manager.window
        fig.canvas.manager.set_window_title('Live radar - IWR6843AOP + DCA1000')
        w.state('zoomed'); w.attributes('-topmost', 1); w.after(1500, lambda: w.attributes('-topmost', 0))
    except Exception:
        pass
    plt.show()
finally:
    stop_evt.set()
    close_recording()
    try:
        if not args.no_start: studio('stop-frames.lua')
    finally:
        try: command(6)
        except Exception as e: print('DCA stop:', e)
        control.close(); data.close()
    print(json.dumps({'live_stats': stats}), flush=True)
    log_event('session_end', **stats)
