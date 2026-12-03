"""HUD 숫자 읽기. 글자본 맞추기(template matching)다 — 새 OCR 을 만들지 않는다.

League HUD 글꼴은 해상도·HUD 크기만 정해지면 늘 같은 그림이라, 글자를 잘라 크기를 맞춘 뒤
상관계수로 견주면 일반 OCR 보다 빠르고 정확하다. 자유로운 글(킬 로그, 챔피언 이름)은
~/ocr-local 로 읽는다(hud/text.py).

글자본은 data/digits.npz. 만드는 법은 tools/build_digits.py.
"""
from pathlib import Path

import cv2
import numpy as np

GW, GH = 12, 18
UP = 4
BANK = Path(__file__).resolve().parent.parent / "data" / "digits.npz"
_CACHE = {}


def _binary(crop, up=UP):
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    g = cv2.resize(g, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
    g = cv2.normalize(g, None, 0, 255, cv2.NORM_MINMAX)
    _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if b.mean() > 127:
        b = 255 - b
    return b


def _score(img):
    bank = _bank()
    if bank is None:
        return 0.0
    T, _ = bank
    v = cv2.resize(img, (GW, GH), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    v /= np.linalg.norm(v) + 1e-6
    return float((T @ v).max())


def _best_cut(g, parts):
    """넓은 덩어리를 어떻게 볼지 고른다: 통째로 / 쪼개기 / 옆에 붙은 군더더기 잘라내기.
    아이콘의 '초' 윗첨자나 테두리가 숫자에 붙어 나오는 일이 잦아 이 고르기가 필요하다.
    돌려주는 값은 [(그림, 왼쪽 x, 폭)] 이다."""
    h, w = g.shape[:2]
    cands = [([(g, 0.0, float(w))], _score(g))]
    step = w / parts
    sub = [(g[:, int(p * step):int((p + 1) * step)], p * step, step) for p in range(parts)]
    if all(s[0].shape[1] >= 2 for s in sub):
        cands.append((sub, float(np.mean([_score(s[0]) for s in sub]))))
    cut = int(round(0.66 * h))
    if 2 <= cut < w:
        cands.append(([(g[:, :cut], 0.0, float(cut))], _score(g[:, :cut])))
        cands.append(([(g[:, w - cut:], float(w - cut), float(cut))], _score(g[:, w - cut:])))
    return max(cands, key=lambda c: c[1])[0]


def glyphs_in(crop, up=UP, min_h=0.35, max_h=1.01, min_aspect=0.16):
    """[(글자그림, x, w, h)] — 왼쪽부터. 숫자처럼 생긴 덩어리만."""
    if crop.size == 0:
        return []
    b = _binary(crop, up)
    H = b.shape[0]
    n, lab, stats, _ = cv2.connectedComponentsWithStats(b, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if h < min_h * H or h > max_h * H or w < 2 or w > 0.5 * b.shape[1]:
            continue
        if area < 0.12 * w * h or w < min_aspect * h:
            continue
        g = (lab[y:y + h, x:x + w] == i).astype(np.uint8) * 255
        # 붙어 버린 두 숫자나 군더더기가 한 덩어리로 나온다. 글자본에 가장 잘 맞는 쪽을 고른다.
        if w >= 0.95 * h:
            pieces = _best_cut(g, max(2, int(round(w / (h * 0.62)))))
        else:
            pieces = [(g, 0.0, float(w))]
        for sl, ox, ow in pieces:
            if sl.shape[1] >= 2:
                out.append((cv2.resize(sl, (GW, GH), interpolation=cv2.INTER_AREA),
                            float(x) + ox, ow, float(h), float(y)))
    out.sort(key=lambda t: t[1])
    return out


def _bank():
    if "b" not in _CACHE:
        if not BANK.exists():
            _CACHE["b"] = None
        else:
            z = np.load(BANK)
            t = z["templates"].astype(np.float32).reshape(len(z["templates"]), -1)
            t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-6
            _CACHE["b"] = (t, [str(s) for s in z["labels"]])
    return _CACHE["b"]


def _decode(glyphs, min_score):
    bank = _bank()
    if bank is None:
        return None
    T, labels = bank
    s = ""
    for g, *_ in glyphs:
        v = g.astype(np.float32).ravel()
        v /= np.linalg.norm(v) + 1e-6
        sc = T @ v
        i = int(sc.argmax())
        if sc[i] < min_score:
            return None
        s += labels[i]
    return s or None


def read_number(crop, min_score=0.72, min_h=0.35):
    return _decode(glyphs_in(crop, min_h=min_h), min_score)


def read_int(crop, **kw):
    s = read_number(crop, **kw)
    return int(s) if s and s.isdigit() else None


def _to_seconds(s):
    if not s or len(s) not in (3, 4) or not s.isdigit():
        return None
    mm, ss = int(s[:-2]), int(s[-2:])
    return None if ss > 59 else mm * 60 + ss


def read_clock(crop, min_score=0.74):
    return _to_seconds(_decode(glyphs_in(crop, min_h=0.45), min_score))


def _groups(glyphs, crop_h):
    """가로 간격으로 묶는다. 한 숫자 안의 간격은 글자 폭 정도, 항목 사이는 그 서너 배다."""
    if not glyphs:
        return []
    thr = 1.8 * 0.55 * crop_h * UP
    out, cur, last = [], [], None
    for g in glyphs:
        if last is not None and g[1] - last > thr:
            out.append(cur)
            cur = []
        cur.append(g)
        last = g[1]
    out.append(cur)
    return out


def read_topbar(crop, min_score=0.74):
    """오른쪽 위 띠에서 시계와 CS.

    덩어리마다 앞에 아이콘(시계 모양, 미니언 머리)이 붙어 글자로 잡히므로, 뒤에서부터 센다.
    오른쪽부터 세기 때문에 띠가 조금 움직여도 버틴다.
    """
    out = {"clock": None, "cs": None}
    if crop.size == 0:
        return out
    gs = _groups(glyphs_in(crop, min_h=0.45), crop.shape[0])
    if not gs:
        return out
    for gi in (-1, -2):
        if len(gs) < -gi:
            break
        v = next((x for x in (_to_seconds(_decode(gs[gi][-k:], min_score)) for k in (4, 3))
                  if x is not None), None)
        if v is None:
            continue
        out["clock"] = v
        ci = gi - 1
        if len(gs) >= -ci and len(gs[ci]) > 1:
            s = _decode(gs[ci][1:], min_score)       # [0] 은 미니언 머리 아이콘
            if s and s.isdigit() and len(s) <= 3:
                out["cs"] = int(s)
        break
    return out


def same_line(glyphs, h_tol=0.22, y_tol=0.35):
    """한 숫자를 이루는 글자만 남긴다: 키가 비슷하고 윗선이 맞는 것들.

    아이콘에는 쿨다운 숫자 말고 구석에 작은 숫자(남은 개수)가 같이 찍히는 일이 있다.
    둘이 섞이면 '239' 와 '2' 를 번갈아 읽게 되므로, 키가 **가장 큰** 무리를 고른다.
    """
    if len(glyphs) < 2:
        return glyphs
    best = None
    for g in glyphs:
        h = g[3]
        grp = [o for o in glyphs if abs(o[3] - h) <= h_tol * h]
        ys = sorted(o[4] for o in grp)
        ymed = ys[len(ys) // 2]
        grp = [o for o in grp if abs(o[4] - ymed) <= y_tol * h]
        key = (round(sum(o[3] for o in grp) / len(grp), 1), len(grp))
        if best is None or key > best[0]:
            best = (key, grp)
    return best[1]
