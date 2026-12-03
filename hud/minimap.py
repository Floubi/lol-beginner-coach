"""미니맵에서 챔피언 아이콘을 찾고 누구인지 맞춘다.

미니맵은 크기를 사람이 바꿀 수 있어 좌표를 못 박을 수 없다. 그래서 오른쪽 아래에서
테두리를 찾아 네모를 먼저 잡는다. 챔피언 아이콘은 파랑/빨강 고리를 두르고 있어
고리 색으로 후보를 모은 뒤, Data Dragon 챔피언 그림(data/icons)과 맞춰 본다.

한계: 720p 에서 아이콘은 지름 14px 안팎이라 생김새가 비슷한 챔피언은 갈라내기 어렵다.
그래서 '어느 편 누가 어디' 중 **위치와 편**이 먼저이고 이름은 그다음이다.
"""
import json
from pathlib import Path

import cv2
import numpy as np

ICONS = Path(__file__).resolve().parent.parent / "data" / "icons"
META = Path(__file__).resolve().parent.parent / "data" / "champions.json"
_T = {}


def find_minimap(frame, min_side=0.16, max_side=0.34, margin=10):
    """오른쪽 아래에서 미니맵 네모를 찾는다 -> (x, y, w, h) 또는 None.

    미니맵은 오른쪽 아래 모서리에 붙어 있고 정사각이다. 그러니 오른쪽·아래 끝은 거의 정해져 있고
    **왼쪽 세로 테두리 하나만** 찾으면 크기가 나온다. 화면 아래쪽 띠만 보기 때문에
    그 위의 챔피언 초상 줄에 속지 않는다.
    """
    h, w = frame.shape[:2]
    lo, hi = int(min_side * h), int(max_side * h)
    band = frame[h - lo:h - max(2, margin // 2), :]
    g = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
    # 평균이 아니라 '세로로 얼마나 길게 이어지는가'를 센다. 짧고 센 경계(HUD 판 모서리)에 안 속는다.
    line = (gx > 28).mean(0)
    right = w - margin
    lefts = np.arange(max(0, right - hi), right - lo)
    if len(lefts) == 0:
        return None
    best = line[lefts].max()
    if best < 0.3:
        return None
    cand = lefts[line[lefts] >= 0.92 * best]
    left = int(cand[-1])              # 여러 줄이면 가장 오른쪽(= 가장 작은 미니맵)이 테두리다
    side = right - left
    top = h - margin - side
    if top < 0:
        return None
    return (left, top, side, side)


def _templates(size, roster=None):
    """roster 를 주면 그 챔피언들하고만 견준다. 실전에서는 공식 API 가 열 명을 알려 주므로
    173 중 고르기가 10 중 고르기로 바뀐다 — 작은 아이콘에서는 이 차이가 결정적이다."""
    key = (int(size), tuple(sorted(roster)) if roster else None)
    if key in _T:
        return _T[key]
    names, imgs = [], []
    want = set(roster) if roster else None
    for p in sorted(ICONS.glob("*.png")):
        if want is not None and p.stem not in want:
            continue
        a = cv2.imread(str(p))
        if a is None:
            continue
        names.append(p.stem)
        imgs.append(cv2.resize(a, (int(size), int(size)), interpolation=cv2.INTER_AREA))
    if not names:
        _T[key] = (names, None)
        return _T[key]
    m = _circle_mask(int(size))
    X = np.stack([(i.astype(np.float32) * m[:, :, None]).ravel() for i in imgs])
    X -= X.mean(1, keepdims=True)
    X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-6
    _T[key] = (names, X)
    return _T[key]


def _circle_mask(n):
    yy, xx = np.mgrid[0:n, 0:n]
    c = (n - 1) / 2
    return (((yy - c) ** 2 + (xx - c) ** 2) <= (0.42 * n) ** 2).astype(np.float32)


def champion_blobs(mm, min_d=0.055, max_d=0.14):
    """고리 색으로 챔피언 후보를 모은다 -> [(cx, cy, d, team)] (미니맵 픽셀 기준)."""
    hsv = cv2.cvtColor(mm, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    side = mm.shape[0]
    red = ((H < 10) | (H > 168)) & (S > 110) & (V > 110)
    blue = (H > 95) & (H < 125) & (S > 110) & (V > 110)
    out = []
    for team, m in (("red", red), ("blue", blue)):
        m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        n, lab, stats, cent = cv2.connectedComponentsWithStats(m, 8)
        for i in range(1, n):
            x, y, w, h, area = stats[i]
            d = max(w, h)
            if not (min_d * side <= d <= max_d * side):
                continue
            if min(w, h) < 0.55 * d or area < 0.25 * w * h:
                continue
            out.append((float(cent[i][0]), float(cent[i][1]), float(d), team))
    return out


def identify(mm, blob, top_k=1, roster=None):
    cx, cy, d, team = blob
    n = int(round(d * 0.78))          # 고리 안쪽 그림만
    if n < 6:
        return []
    x, y = int(round(cx - n / 2)), int(round(cy - n / 2))
    if x < 0 or y < 0 or y + n > mm.shape[0] or x + n > mm.shape[1]:
        return []
    patch = mm[y:y + n, x:x + n]
    names, X = _templates(n, roster)
    if X is None:
        return []
    v = (patch.astype(np.float32) * _circle_mask(n)[:, :, None]).ravel()
    v -= v.mean()
    v /= np.linalg.norm(v) + 1e-6
    sc = X @ v
    idx = np.argsort(-sc)[:top_k]
    return [(names[i], round(float(sc[i]), 4)) for i in idx]


def read_minimap(frame, box=None, min_score=0.35, roster=None):
    box = box or find_minimap(frame)
    if box is None:
        return None
    x, y, w, h = box
    mm = frame[y:y + h, x:x + w]
    out = []
    for b in champion_blobs(mm):
        hits = identify(mm, b, roster=roster)
        name, sc = (hits[0] if hits else (None, 0.0))
        out.append({"x": round(b[0] / w, 4), "y": round(b[1] / h, 4),
                    "team": b[3], "d": round(b[2], 1),
                    "champion": name if sc >= min_score else None, "score": sc})
    return {"box": box, "units": out}


def champion_names_ko():
    if not META.exists():
        return {}
    return {k: v["name"] for k, v in json.loads(META.read_text())["champions"].items()}
