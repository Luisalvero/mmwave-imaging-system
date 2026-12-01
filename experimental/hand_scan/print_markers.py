"""Printable sheets for the tracked hand scan (print at 100 % / "Actual size", NOT fit-to-page).

scan_board_letter.png : US-Letter sheet that is taped flat on the scan board. Its centre crosshair
    goes directly over the radar chip. Four ArUco corner markers (IDs 10-13, 30 mm) let the camera
    convert pixels to millimetres on the board plane (homography), so the phone need not be
    perfectly overhead. 10 mm grid, +-50 mm scan area, and a 100 mm scale bar to verify the print.
object_markers_letter.png : six 25 mm ArUco markers (IDs 0-5) to tape flat on top of objects.
"""
from pathlib import Path
import cv2
import numpy as np

OUT = Path(__file__).resolve().parent
DPI = 300
MM = DPI / 25.4
W_MM, H_MM = 215.9, 279.4                       # US Letter portrait
DICT = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
BOARD_IDS = {10: (-80.0, 115.0), 11: (80.0, 115.0), 12: (80.0, -115.0), 13: (-80.0, -115.0)}  # centre mm, y up
BOARD_MARKER_MM = 30.0

def px(x_mm, y_mm):                              # board mm (origin = sheet centre, y up) -> pixel
    return int(round((W_MM / 2 + x_mm) * MM)), int(round((H_MM / 2 - y_mm) * MM))

def put_marker(img, mid, cx, cy, size_mm):
    s = int(round(size_mm * MM)); m = cv2.aruco.generateImageMarker(DICT, mid, s)
    x0, y0 = px(cx - size_mm / 2, cy + size_mm / 2)
    img[y0:y0 + s, x0:x0 + s] = m

def board():
    img = np.full((int(H_MM * MM), int(W_MM * MM)), 255, np.uint8)
    for g in range(-100, 101, 10):                # 10 mm grid inside +-100 x +-130
        col = 170 if g % 50 else 110
        cv2.line(img, px(g, -130), px(g, 130), col, 1 if g % 50 else 3)
    for g in range(-130, 131, 10):
        col = 170 if g % 50 else 110
        cv2.line(img, px(-100, g), px(100, g), col, 1 if g % 50 else 3)
    cv2.rectangle(img, px(-50, 50), px(50, -50), 60, 4)                       # scan area
    cv2.putText(img, 'SCAN AREA +-50 mm', px(-48, 53), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 60, 3)
    cv2.line(img, px(-12, 0), px(12, 0), 0, 5); cv2.line(img, px(0, -12), px(0, 12), 0, 5)
    cv2.circle(img, px(0, 0), int(6 * MM), 0, 4)
    cv2.putText(img, 'RADAR CHIP DIRECTLY BELOW', px(-36, -16), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 3)
    for mid, (cx, cy) in BOARD_IDS.items():
        put_marker(img, mid, cx, cy, BOARD_MARKER_MM)
    x0, y = px(-50, -75); x1, _ = px(50, -75)                                  # scale bar
    cv2.line(img, (x0, y), (x1, y), 0, 6)
    cv2.putText(img, '100 mm scale bar - check with a ruler', px(-50, -79), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 3)
    cv2.putText(img, 'Team 26 hand-scan board - print at 100% (Actual size)', px(-95, -134), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 0, 3)
    cv2.imwrite(str(OUT / 'scan_board_letter.png'), img)

def object_sheet():
    img = np.full((int(H_MM * MM), int(W_MM * MM)), 255, np.uint8)
    pos = [(-50, 80), (50, 80), (-50, 0), (50, 0), (-50, -80), (50, -80)]
    for mid, (cx, cy) in enumerate(pos):
        put_marker(img, mid, cx, cy, 25.0)
        cv2.rectangle(img, px(cx - 17, cy + 17), px(cx + 17, cy - 17), 150, 2)    # cut line, 4 mm white border
        cv2.putText(img, f'ID {mid}  (25 mm)', px(cx - 16, cy - 21), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 0, 3)
    cv2.putText(img, 'Object markers - print at 100% - cut on grey lines, keep the white border',
                px(-100, 125), cv2.FONT_HERSHEY_SIMPLEX, 0.95, 0, 3)
    cv2.imwrite(str(OUT / 'object_markers_letter.png'), img)

if __name__ == '__main__':
    board(); object_sheet()
    print('wrote', OUT / 'scan_board_letter.png', OUT / 'object_markers_letter.png')
