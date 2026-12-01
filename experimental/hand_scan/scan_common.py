"""Shared constants and helpers for the tracked hand scan (recorder, imager, simulator)."""
import numpy as np
import cv2

C = 299_792_458.0
LOOPS, TX, RX, N = 16, 3, 4, 256                     # live 3-TX MIMO config (configure-live-template.lua)
FRAME_BYTES = LOOPS * TX * RX * N * 4
FS = 10e6
SLOPE = 120e12
F_ADC0 = 60.25e9 + SLOPE * 4e-6                      # carrier at the first ADC sample (ADC start 4 us)
NPAD = 2048                                          # range-FFT zero padding for interpolation
RR_PAD = C * FS / (2 * SLOPE * NPAD)                 # one-way metres per padded range bin
KMAX = int(0.60 / RR_PAD) + 2                        # keep 0..0.6 m
RANGE_AXIS = np.arange(KMAX) * RR_PAD

DICT = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
BOARD_IDS = {10: (-80.0, 115.0), 11: (80.0, 115.0), 12: (80.0, -115.0), 13: (-80.0, -115.0)}
BOARD_MARKER_MM = 30.0

def detector():
    p = cv2.aruco.DetectorParameters()
    p.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX   # sub-pixel corners
    return cv2.aruco.ArucoDetector(DICT, p)

def board_corners_mm(mid):
    cx, cy = BOARD_IDS[mid]; h = BOARD_MARKER_MM / 2
    return np.array([[cx - h, cy + h], [cx + h, cy + h], [cx + h, cy - h], [cx - h, cy - h]], np.float64)

def pose_from_detection(corners, ids, object_id):
    """Returns (H px->mm or None, object (x_mm, y_mm, theta_rad) or None, n_board_markers, marker_px)."""
    if ids is None:
        return None, None, 0, 0.0
    ids = ids.ravel().tolist()
    src, dst = [], []
    for c, i in zip(corners, ids):
        if i in BOARD_IDS:
            src.append(c.reshape(4, 2)); dst.append(board_corners_mm(i))
    nb = len(src)
    if nb < 2:
        return None, None, nb, 0.0
    H, _ = cv2.findHomography(np.vstack(src).astype(np.float64), np.vstack(dst), 0)
    obj = None; mpx = 0.0
    if object_id in ids:
        c = corners[ids.index(object_id)].reshape(4, 2).astype(np.float64)
        mm = cv2.perspectiveTransform(c[None], H)[0]
        centre = mm.mean(axis=0)
        ex = (mm[1] - mm[0]) + (mm[2] - mm[3])                 # marker x-axis (TL->TR, BL->BR)
        obj = (float(centre[0]), float(centre[1]), float(np.arctan2(ex[1], ex[0])))
        mpx = float(np.linalg.norm(c[1] - c[0]))
    return H, obj, nb, mpx

def decode_frame(raw):
    i16 = np.frombuffer(raw, dtype='<i2').reshape(-1, 4).astype(np.float32)
    x = np.empty(i16.shape[0] * 2, np.complex64)
    x[0::2] = i16[:, 0] + 1j * i16[:, 2]; x[1::2] = i16[:, 1] + 1j * i16[:, 3]     # verified TI 2-lane layout
    return x.reshape(LOOPS, TX, RX, N)

def encode_frame(cube):
    """Inverse of decode_frame (used by the simulator)."""
    x = cube.reshape(-1)
    g = np.empty((x.size // 2, 4), np.float32)
    g[:, 0] = x[0::2].real; g[:, 1] = x[1::2].real; g[:, 2] = x[0::2].imag; g[:, 3] = x[1::2].imag
    return np.clip(np.round(g), -32768, 32767).astype('<i2').tobytes()

_WIN = np.hanning(N).astype(np.float32)
def frame_profiles(raw):
    """Coherent (over loops) range profiles, shape (12, KMAX), complex64, channel order tx-major."""
    cube = decode_frame(raw)
    cube = cube - cube.mean(axis=3, keepdims=True)
    spec = np.fft.fft(cube * _WIN, n=NPAD, axis=3)[..., :KMAX]
    return spec.mean(axis=0).reshape(TX * RX, KMAX).astype(np.complex64)
