"""본 화면에서 **순간이동(점멸·돌진)** 을 잡는다.

생각: 점멸은 정해진 거리를 한 순간에 건너뛴다. 걸어서는 그 거리가 한 장 사이에 안 나온다.
그러니 적 체력바를 장마다 따라가다가 **걷기로는 불가능한 뜀**이 보이면 깜빡이다.

함정 하나: 카메라가 움직이면 화면의 모든 것이 같이 움직여 전부 뛴 것처럼 보인다.
그래서 먼저 **화면 전체의 이동량**을 재서 빼고, 남은 움직임만 본다(phaseCorrelate).

이 검출기가 실제로 잡는 것은 '적 편 무언가가 깜빡했다' 이지 '점멸을 썼다' 가 아니다.
챔피언 돌진기(이즈리얼 E, 리 신 Q2 …)도 같이 걸린다. 둘을 가르는 건 다음 일이다.
"""
from dataclasses import dataclass, field

import cv2
import numpy as np

from .champions import find_bars


@dataclass
class Blink:
    t: float
    dx: float
    dy: float
    dist: float
    x: float
    y: float
    bar_w: float
    cam_dx: float
    cam_dy: float


def camera_shift(prev_gray, gray, roi):
    """두 장 사이 화면 전체가 얼마나 밀렸는지. roi = (x, y, w, h) 게임 화면만."""
    x, y, w, h = roi
    a = prev_gray[y:y + h, x:x + w].astype(np.float32)
    b = gray[y:y + h, x:x + w].astype(np.float32)
    if a.shape != b.shape or a.size == 0:
        return 0.0, 0.0, 0.0
    (sx, sy), resp = cv2.phaseCorrelate(a, b)
    return float(sx), float(sy), float(resp)


def match(prev, cur, cam, cap_px, w_tol=0.22, ratio=0.6):
    """앞 장의 바와 이번 장의 바를 이어 준다. 카메라 이동을 뺀 자리로 견준다.

    바가 사라지면(죽음·시야 밖) 엉뚱하게 먼 바와 이어져 '거대한 점멸'이 생긴다. 그래서
    (1) 이을 수 있는 거리를 못 박고, (2) 두 번째 후보가 충분히 멀 때만 잇는다(ratio test).
    """
    pairs, used = [], set()
    for p in prev:
        px, py = p.cx - cam[0], p.y - cam[1]
        ds = []
        for i, c in enumerate(cur):
            if i in used or abs(c.w - p.w) > w_tol * max(p.w, 1):
                continue
            d = ((c.cx - px) ** 2 + (c.y - py) ** 2) ** 0.5
            if d <= cap_px:
                ds.append((d, i))
        if not ds:
            continue
        ds.sort()
        if len(ds) > 1 and ds[0][0] > ratio * ds[1][0]:
            continue                      # 어느 바인지 헷갈린다 — 잇지 않는다
        used.add(ds[0][1])
        pairs.append((p, cur[ds[0][1]], ds[0][0], px, py))
    return pairs


def detect(path, fps_sample=30.0, min_dist_frac=0.045, max_dist_frac=0.26,
           max_cam=140.0, resp_min=0.05, exclude=None, limit_s=None,
           settle=2, speed_ok_frac=0.022):
    """[Blink] — 영상에서 깜빡임 후보.

    거리는 화면 너비에 대한 비율로 둔다(해상도가 달라도 같은 뜻이 되게).
    걸어서 날 수 있는 거리(speed_ok_frac)보다 한참 크고, 점멸로 갈 수 있는 거리보다
    작을 때만 깜빡임으로 본다. 뜀 직전·직후에 그 바가 잠깐이라도 이어져 보여야(settle) 한다 —
    한 장짜리 반짝임은 보통 다른 바를 잘못 이은 것이다.
    """
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
    step = max(1, int(round(fps / fps_sample)))
    hist = []                       # [(t, bars, gray)]
    out, n = [], -1
    roi = None
    W = H = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        n += 1
        if n % step:
            continue
        t = n / fps
        if limit_s and t > limit_s:
            break
        H, W = frame.shape[:2]
        if roi is None:
            roi = (int(W * 0.05), int(H * 0.05), int(W * 0.70), int(H * 0.70))
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        hist.append((t, find_bars(frame, "red", exclude=exclude), gray))
        if len(hist) > settle * 2 + 2:
            hist.pop(0)
        if len(hist) < settle * 2 + 2:
            continue
        i = settle                                    # 뜀은 hist[i] -> hist[i+1] 사이
        t0, b0, g0 = hist[i]
        t1, b1, g1 = hist[i + 1]
        sx, sy, resp = camera_shift(g0, g1, roi)
        if abs(sx) > max_cam or abs(sy) > max_cam or resp < resp_min:
            continue
        cap_px = max_dist_frac * W
        for p, c, d, px, py in match(b0, b1, (sx, sy), cap_px):
            if d < min_dist_frac * W:
                continue
            if not (_seen_before(hist[:i + 1], p, roi) and _seen_after(hist[i + 1:], c, roi)):
                continue
            out.append(Blink(round(t1, 3), round(c.cx - px, 1), round(c.y - py, 1),
                             round(d, 1), round(c.cx, 1), round(c.y, 1),
                             round(c.w, 1), round(sx, 2), round(sy, 2)))
    cap.release()
    return out


def _near(bars, x, y, w, tol=22.0):
    return any(abs(b.cx - x) < tol and abs(b.y - y) < tol and abs(b.w - w) < 0.3 * max(w, 1)
               for b in bars)


def _seen_before(frames, bar, roi):
    """뜀 전에 그 바가 (카메라 이동을 감안해) 같은 자리에 있었나."""
    if len(frames) < 2:
        return True
    t, bars, g = frames[-2]
    sx, sy, _ = camera_shift(g, frames[-1][2], roi)
    return _near(bars, bar.cx + sx, bar.y + sy, bar.w)


def _seen_after(frames, bar, roi):
    if len(frames) < 2:
        return True
    sx, sy, _ = camera_shift(frames[0][2], frames[1][2], roi)
    return _near(frames[1][1], bar.cx - sx, bar.y - sy, bar.w)
