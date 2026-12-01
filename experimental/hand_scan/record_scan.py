"""Record a tracked hand scan: radar frames (DCA1000) + camera pose of the object marker.

Launch through Start-HandScan.ps1 (configures radar + DCA, then runs this).
Window keys:
  b  capture the EMPTY board background (3 s) - nothing on the board, hands away
  s  start / stop the scan recording (slide the object slowly, flat, covering the coverage map)
  q  save and quit (radar is stopped)
Real data only: radar frames overlapping a lost packet are dropped, never filled.
"""
import argparse, json, os, socket, struct, subprocess, sys, threading, time
from pathlib import Path
import numpy as np
import cv2
import scan_common as sc
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from radar_config import ROOT, PC_IP, DCA_IP, INVOKE_STUDIO, LUA_DIR

ap = argparse.ArgumentParser()
ap.add_argument('--name', required=True, help='scan name, e.g. knife_01, foil_cal, ruler_01')
ap.add_argument('--label', default='', help='ground-truth label for later evaluation, e.g. metal / plastic')
ap.add_argument('--marker-id', type=int, default=0)
ap.add_argument('--camera', type=int, default=-1, help='camera index; -1 = auto (finds the scan board)')
ap.add_argument('--max-scan-s', type=float, default=420)
ap.add_argument('--cover', type=float, default=50.0, help='half-size (mm) of the region the radar must sweep under the object: object half-length + 10 mm')
args = ap.parse_args()
OUT = Path(__file__).resolve().parent / 'scans'; OUT.mkdir(exist_ok=True)
base = OUT / args.name
if base.with_suffix('.radar.bin').exists():
    raise SystemExit(f'{base}.radar.bin exists - choose a new --name')

PS32 = str(Path(os.environ.get('WINDIR', r'C:\Windows')) / 'SysWOW64' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe')
def studio(lua):
    return subprocess.run([PS32, '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File',
                           str(INVOKE_STUDIO), '-LuaFile', str(LUA_DIR / lua)], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=60).returncode

# ---------------- camera ----------------
det = sc.detector()
def open_camera():
    idxs = [args.camera] if args.camera >= 0 else range(6)
    fallback = None
    for i in idxs:
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        if not cap.isOpened():
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        best = 0
        for _ in range(20):
            ok, fr = cap.read()
            if ok and fr.mean() > 5:
                _, ids, _ = det.detectMarkers(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY))
                n = 0 if ids is None else sum(int(v) in sc.BOARD_IDS for v in ids.ravel())
                best = max(best, n)
                if fallback is None: fallback = i
        if best >= 2 or args.camera >= 0:
            print(f'camera {i}: {best} board markers visible', flush=True); return cap, i
        cap.release()
    raise SystemExit('No camera sees the scan board (need >= 2 corner markers). Is Iriun connected and the phone '
                     f'looking down at the board? (first non-black camera: {fallback})')
cap, cam_index = open_camera()

# ---------------- radar ----------------
control = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); control.bind((PC_IP, 4096)); control.settimeout(2)
data = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
data.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16 * 1024 * 1024); data.bind((PC_IP, 4098)); data.settimeout(0.2)
def command(code):
    control.sendto(struct.pack('<HHHH', 0xA55A, code, 0, 0xEEAA), (DCA_IP, 4096))
    end = time.monotonic() + 2
    while time.monotonic() < end:
        try: reply, remote = control.recvfrom(2048)
        except socket.timeout: break
        if remote[0] == DCA_IP and len(reply) == 8:
            h, c, s, f = struct.unpack('<HHHH', reply)
            if h == 0xA55A and f == 0xEEAA and c == code: return s
    raise TimeoutError(f'No DCA1000 acknowledgement for command {code:#x}')

state = {'phase': 'idle', 'phase_until': 0.0, 'bg_frames': 0, 'scan_frames': 0, 'have_bg': False}
stats = {'good': 0, 'bad': 0, 'lost_bytes': 0}
stop_evt = threading.Event()
rad_bin = open(base.with_suffix('.radar.bin'), 'wb')
rad_idx = open(base.with_suffix('.radar.csv'), 'w'); rad_idx.write('file_frame,stream_frame,t,phase\n')
lock = threading.Lock(); file_frame = [0]
last_profile = [None]

def receiver():
    buf = bytearray(); buf_start = 0; bad = []
    while not stop_evt.is_set():
        try: pkt, remote = data.recvfrom(65535)
        except socket.timeout: continue
        if remote[0] != DCA_IP or len(pkt) < 10: continue
        off = int.from_bytes(pkt[4:10], 'little'); payload = pkt[10:]
        end = buf_start + len(buf)
        if off > end:
            bad.append((end, off)); stats['lost_bytes'] += off - end; buf.extend(bytes(off - end))
        elif off < end:
            continue
        buf.extend(payload)
        while len(buf) >= sc.FRAME_BYTES:
            fs, fe = buf_start, buf_start + sc.FRAME_BYTES
            ok = not any(s < fe and e > fs for s, e in bad)
            raw = bytes(buf[:sc.FRAME_BYTES]); t = time.monotonic()
            del buf[:sc.FRAME_BYTES]; buf_start = fe; bad = [(s, e) for s, e in bad if e > buf_start]
            if not ok: stats['bad'] += 1; continue
            stats['good'] += 1
            ph = state['phase']
            if ph in ('background', 'scan'):
                with lock:
                    rad_bin.write(raw); rad_idx.write(f'{file_frame[0]},{fs // sc.FRAME_BYTES},{t:.6f},{ph}\n')
                    file_frame[0] += 1
                if ph == 'background': state['bg_frames'] += 1
                else: state['scan_frames'] += 1
            if stats['good'] % 4 == 0:
                last_profile[0] = sc.frame_profiles(raw)

# ---------------- main loop ----------------
trk = open(base.with_suffix('.track.csv'), 'w'); trk.write('t,x_mm,y_mm,theta_rad,n_board,marker_px,phase\n')
CELL = 4.0
NC = int(round(args.cover / CELL)) + 3        # cells from centre to edge (incl. 3-cell margin)
cov = np.zeros((2 * NC + 1, 2 * NC + 1), int)  # aperture coverage in the object frame, 4 mm cells
bg_prof = None; win = 'Hand scan recorder - Team 26'
cv2.namedWindow(win, cv2.WINDOW_NORMAL); cv2.resizeWindow(win, 1600, 900)
rx_thread = threading.Thread(target=receiver, daemon=True)
prev = None; speed = 0.0; t_scan0 = None; seen = 0; frames_cam = 0
try:
    command(9); command(5); rx_thread.start()
    if studio('start-frames.lua') != 0:
        raise SystemExit('Studio StartFrame failed (is Studio running and the radar configured?)')
    while True:
        ok, fr = cap.read(); t = time.monotonic()
        if not ok: continue
        frames_cam += 1
        gray = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        corners, ids, _ = det.detectMarkers(gray)
        H, obj, nb, mpx = sc.pose_from_detection(corners, ids, args.marker_id)
        ph = state['phase']
        if ph == 'background' and t >= state['phase_until']:
            state['phase'] = 'idle'; state['have_bg'] = True; ph = 'idle'
        if ph == 'scan' and t - t_scan0 > args.max_scan_s:
            state['phase'] = 'idle'; ph = 'idle'
        if obj is not None:
            seen += 1
            trk.write(f'{t:.6f},{obj[0]:.3f},{obj[1]:.3f},{obj[2]:.5f},{nb},{mpx:.1f},{ph}\n')
            if prev is not None and t > prev[0]:
                v = np.hypot(obj[0] - prev[1], obj[1] - prev[2]) / (t - prev[0]); speed = 0.8 * speed + 0.2 * v
            prev = (t, obj[0], obj[1])
            if ph == 'scan':                  # radar (board origin) seen from the object frame
                c, s = np.cos(-obj[2]), np.sin(-obj[2])
                ax_, ay_ = -(c * obj[0] - s * obj[1]), -(s * obj[0] + c * obj[1])
                i, j = int(round(ay_ / CELL)) + NC, int(round(ax_ / CELL)) + NC
                if 0 <= i < 2 * NC + 1 and 0 <= j < 2 * NC + 1: cov[i, j] += 1
        # ---- draw ----
        vis = fr.copy()
        if ids is not None: cv2.aruco.drawDetectedMarkers(vis, corners, ids)
        if H is not None:
            Hi = np.linalg.inv(H)
            for x0, y0, x1, y1 in [(-50, -50, 50, -50), (50, -50, 50, 50), (50, 50, -50, 50), (-50, 50, -50, -50)]:
                p = cv2.perspectiveTransform(np.array([[[x0, y0], [x1, y1]]], np.float64), Hi)[0].astype(int)
                cv2.line(vis, tuple(p[0]), tuple(p[1]), (0, 255, 255), 3)
        vis = cv2.resize(vis, (1120, 630))
        panel = np.full((900, 1600, 3), 30, np.uint8); panel[:630, :1120] = vis
        cm = (np.clip(cov, 0, 6) * 40).astype(np.uint8)
        cmap = cv2.applyColorMap(cv2.resize(cm, (420, 420), interpolation=cv2.INTER_NEAREST), cv2.COLORMAP_VIRIDIS)
        nn = 2 * NC + 1
        cv2.rectangle(cmap, (int(420 * 3 / nn), int(420 * 3 / nn)), (int(420 * (nn - 3) / nn), int(420 * (nn - 3) / nn)), (255, 255, 255), 1)
        panel[40:460, 1150:1570] = cmap
        cv2.putText(panel, 'aperture coverage (object frame) - fill the white box', (1150, 30), 0, 0.6, (230, 230, 230), 1)
        filled = float(np.mean(cov[3:-3, 3:-3] > 0))
        lines = [f'phase: {ph.upper()}   (b = empty background 3 s, s = start/stop scan, q = save & quit)',
                 f'board markers {nb}/4   object marker {"FOUND" if obj else "NOT SEEN"}   camera {cam_index}',
                 f'radar frames good {stats["good"]}  lost {stats["bad"]}   background {state["bg_frames"]}   scan {state["scan_frames"]}',
                 f'speed {speed:5.1f} mm/s  ' + ('TOO FAST - keep under 12 mm/s' if speed > 12 else 'ok (5-12 mm/s)'),
                 f'coverage of +-{args.cover:.0f} mm box: {filled:.0%}  ' + ('- keep going' if filled < 0.85 else '- good, press s to stop')]
        if not state['have_bg']: lines.append('STEP 1: clear the board completely, hands away, press b')
        for k, txt in enumerate(lines):
            col = (80, 200, 255) if ('TOO FAST' in txt or 'STEP 1' in txt) else (235, 235, 235)
            cv2.putText(panel, txt, (20, 670 + 34 * k), 0, 0.75, col, 2)
        cv2.imshow(win, panel)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'): break
        if key == ord('b') and state['phase'] == 'idle':
            state['phase'] = 'background'; state['phase_until'] = time.monotonic() + 3.0
        if key == ord('s'):
            if state['phase'] == 'scan': state['phase'] = 'idle'
            elif state['phase'] == 'idle' and state['have_bg']:
                state['phase'] = 'scan'; t_scan0 = time.monotonic()
finally:
    stop_evt.set()
    try: studio('stop-frames.lua')
    finally:
        try: command(6)
        except Exception as e: print('DCA stop:', e)
        control.close(); data.close()
    with lock: rad_bin.close(); rad_idx.close()
    trk.close(); cap.release(); cv2.destroyAllWindows()
    meta = {'name': args.name, 'label': args.label, 'marker_id': args.marker_id, 'camera_index': cam_index,
            'frame_bytes': sc.FRAME_BYTES, 'loops': sc.LOOPS, 'tx': sc.TX, 'rx': sc.RX, 'samples': sc.N,
            'frame_period_s': 0.05, 'bg_frames': state['bg_frames'], 'scan_frames': state['scan_frames'],
            'radar_stats': stats, 'camera_frames': frames_cam, 'marker_seen_frames': seen,
            'cover_mm': args.cover, 'coverage_fraction': float(np.mean(cov[3:-3, 3:-3] > 0)),
            'board_marker_layout_mm': {str(k): v for k, v in sc.BOARD_IDS.items()}, 'saved': time.strftime('%Y-%m-%d %H:%M:%S')}
    base.with_suffix('.meta.json').write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2), flush=True)
