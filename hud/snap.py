"""HUD 칸 자동 맞춤: 배치표(layout)가 짐작한 상자 둘레에서 실제 스킬 아이콘 테두리를 찾아 앵커를 고친다.

왜 필요한가: 배치표는 기준 해상도 좌표 x 배율 하나다. 그런데 패치마다 HUD 모양이 조금씩 다르고,
영상·화면에 따라 가로세로 비가 달라(1080p 배경은 가로로 늘어남) 칸마다 몇 px 씩 어긋난다
(12-07 실측: W·E 칸이 4~6px 왼쪽, 체력바 기준 세로가 21px 틀린 영상도 있음).

어떻게 찾나:
  - 스킬 아이콘 바깥 테두리는 "바깥 2px 어두운 틈 | 밝은 테두리" 가 칸 높이 내내 이어진다. 방향마다
    I[x] - max(I[x-1], I[x-2]) 를 칸 높이(너비)로 평균 내면 그림 속 짧은 모서리는 묻히고 테두리만 남는다.
  - 네 칸은 너비가 같고 서로 안 겹친다. 너비 하나 x 칸마다 왼쪽 자리를 한꺼번에(DP) 고른다.
  - 세로는 위·아래 테두리 + 그 높이 내내 이어진 왼·오른 테두리 기둥으로 고른다. 칸 사이 틈까지 이어진 위 선
    (툴팁 창 아래 끝)은 깎고, 너무 높으면(레벨 업 단추가 위에 붙음) 아래 테두리에서 너비만큼 올린다.
  - 주문(D/F)·아이템 칸은 테두리가 쿨타임·빈 칸에서 거의 안 보여 직접 찾지 않고, 찾은 스킬 줄에 대한
    비율(ROW)로 놓는다. 이 비율은 실제 화면 4종에서 잰 값이다.
  - 스킬 칸 셋 이상을 확신 있게 못 찾으면 아무것도 옮기지 않는다. 더 나빠지게 하지 않는 게 먼저다.

1080p 한 장 약 9ms(서버 실측). 게임에 아무것도 보내지 않는다. 찍은 화면만 본다.
"""
import cv2
import numpy as np


ABIL = ("ability_q", "ability_w", "ability_e", "ability_r")
SPELL = ("spell_d", "spell_f")
CLIP = 60.0          # 한 픽셀 차이를 이 값에서 자른다(그림 속 아주 센 모서리 하나가 이기지 않게)
MIN_EDGE = 6.0       # 테두리 평균 차이가 이보다 작으면 못 찾은 것으로 본다(밝기 단위 0~255)
ACCEPT = 0.5         # 이 확신 이상만 고친다
GAPK = 0.5           # 칸 사이 틈에 같은 줄 테두리가 있을 때 깎는 비율(툴팁 아래 끝 같은 긴 선 거르기)

# 주문·아이템 칸은 스킬 줄에 대한 비율로 놓는다. 단위 u = 스킬 칸 간격(칸 가운데 점들의 직선 기울기),
# 원점 = R 칸 가운데(가로)·스킬 칸 세로 가운데(세로). 가운데는 테두리가 번져 상자가 1px 씩 줄어도 그대로다.
# 값은 (왼, 오른쪽 다음 픽셀) 또는 (왼, 위, 오른, 아래 다음 픽셀).
# 12-07 눈으로 붙인 실제 화면 4개(1080p 배경, KFx 1080p, P6B 1080p, 5lf 울트라와이드) + 배경 720p 의 평균.
# 장면 하나를 빼고 잡은 평균으로 그 장면을 재도 주문은 1.1px 이하, 아이템은 2.5px 이하(4열째 오른쪽 끝·P6B).
# 너비 대신 간격을 단위로 쓰는 건 간격은 같은 종류 테두리끼리의 차이라 테두리 두께 반올림에 덜 흔들리기 때문(720p 에서 너비 단위는 1.8px 틀림).
# 주문 칸은 쿨타임에 테두리가 거의 안 보이고, 빈 아이템 칸은 테두리가 희미해서 직접 찾으면 자주 틀린다(1차 시도 실측).
ROW = {
    "spell_d": (0.685, 1.343),
    "spell_f": (1.425, 2.097),
    "spell_tb": (-0.442, 0.229),
    "items": (2.571, -0.441, 5.364, 0.865),    # 3열 x 2행 + 4열째 자리까지(배치표 items 앵커와 같은 뜻)
    "item_pitch": 0.726,
    "item_row_pitch": 0.686,
    "item_slot": 0.617,
}


class _Edges:
    """ROI 안의 방향별 테두리 증거(밝은 쪽이 상자 안)."""

    def __init__(self, frame, x0, y0, x1, y1):
        H, W = frame.shape[:2]
        self.ox, self.oy = max(0, x0), max(0, y0)
        x1, y1 = min(W, x1), min(H, y1)
        roi = frame[self.oy:y1, self.ox:x1]
        g = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
        g = g.astype(np.float32)
        # 바깥 테두리는 바깥쪽 2px 가 모두 어두운 틈이다. 안쪽 그림 경계는 바로 바깥이 1px 어두운 선이고 그 너머가
        # 밝은 테두리다. 그래서 I[x] - max(I[x-1], I[x-2]) 로 재면 바깥 테두리만 크게 나온다(그림이 밝은 R·쿨타임 칸).
        pad = np.pad(g, 2, mode="edge")
        c = pad[2:-2, 2:-2]

        def ring(sx, sy):
            n1 = pad[2 + sy:pad.shape[0] - 2 + sy, 2 + sx:pad.shape[1] - 2 + sx]
            n2 = pad[2 + 2 * sy:pad.shape[0] - 2 + 2 * sy, 2 + 2 * sx:pad.shape[1] - 2 + 2 * sx]
            return np.clip(c - np.maximum(n1, n2), -CLIP, CLIP)

        self.L = ring(-1, 0)     # 왼쪽 테두리: 바깥(왼쪽)이 어두움
        self.R = ring(1, 0)
        self.T = ring(0, -1)
        self.B = ring(0, 1)
        self.h, self.w = g.shape

    # 화면 좌표 범위 -> ROI 열/행 평균
    def colprof(self, arr, ya, yb):
        ya, yb = max(0, ya - self.oy), min(self.h, yb - self.oy + 1)
        if yb - ya < 2:
            return np.zeros(self.w, np.float32)
        return arr[ya:yb].mean(0)

    def rowprof(self, arr, spans):
        acc, n = np.zeros(self.h, np.float32), 0
        for xa, xb in spans:
            xa, xb = max(0, xa - self.ox), min(self.w, xb - self.ox + 1)
            if xb - xa >= 2:
                acc += arr[:, xa:xb].sum(1)
                n += xb - xa
        return acc / n if n else acc


def _noise(prof, lo, hi, pos, guard=2):
    """창 안에서 고른 자리 둘레를 뺀 값들의 크기(잡음 수준)."""
    lo, hi = max(lo, 0), min(hi, len(prof) - 1)
    seg = np.abs(prof[lo:hi + 1]).copy()
    if pos is not None:
        a, b = max(0, pos - guard - lo), max(0, pos + guard + 1 - lo)
        seg[a:b] = np.nan
    seg = seg[~np.isnan(seg)]
    return float(np.median(seg)) if seg.size else 0.0


def _conf(peak, noise):
    """테두리 하나의 확신 0~1: 절대 세기와 잡음 대비 둘 다 봐야 한다."""
    if peak < MIN_EDGE:
        return 0.0
    ratio = peak / (noise + 2.0)
    return float(np.clip((ratio - 1.2) / 2.0, 0.0, 1.0))


def _row_x(E, boxes, ya, yb, hwin, wr, gap=2):
    """한 줄 칸들의 가로 테두리. 칸 너비는 모두 같다고 보고(아이콘은 같은 크기) 너비 하나를 고른 뒤,
    칸마다 왼쪽 자리를 고른다. 이웃 칸과 겹치지 않게(앞 칸 오른쪽 + gap 뒤) 순서대로 맞춘다.
    테두리 선은 양쪽이 어두워 이웃 칸 테두리도 같은 모양이라, 겹침 금지와 같은 너비가 그걸 걸러 준다.
    결과: [(x0, x1, 확신)] 화면 좌표."""
    lp, rp = E.colprof(E.L, ya, yb), E.colprof(E.R, ya, yb)
    W = len(lp)
    NEG = -1e9
    best = None
    wins = []
    for x, y, w, h in boxes:
        lo, hi = max(0, x - hwin - E.ox), min(W - 1, x + hwin - E.ox)
        wins.append((lo, hi))
    for w in range(wr[0], wr[1] + 1):
        if w < 4:
            continue
        sc = np.full(W, NEG, np.float32)
        sc[:W - w + 1] = lp[:W - w + 1] + rp[w - 1:]
        prev = None
        back = []
        for i, (lo, hi) in enumerate(wins):
            f = np.full(W, NEG, np.float32)
            f[lo:hi + 1] = sc[lo:hi + 1]
            if prev is not None:
                # 앞 칸 왼쪽 a' 가 a - w - gap 이하인 것 중 최고
                pm = np.maximum.accumulate(prev)
                idx = np.arange(W)
                am = np.where(prev == pm, idx, 0)
                am = np.maximum.accumulate(am)
                sh = w + gap
                add = np.full(W, NEG, np.float32)
                src = np.full(W, -1, np.int64)
                if sh < W:
                    add[sh:] = pm[:W - sh]
                    src[sh:] = am[:W - sh]
                f = f + add
                back.append(src)
            prev = f
        a = int(prev.argmax())
        tot = float(prev[a])
        if tot <= NEG / 2:
            continue
        if best is None or tot > best[0]:
            pos = [a]
            for src in reversed(back):
                a = int(src[a])
                pos.append(a)
            best = (tot, w, pos[::-1])
    if best is None:
        return None
    _, w, pos = best
    out = []
    for i, a in enumerate(pos):
        lo, hi = wins[i]
        # 칸마다 두 테두리를 따로 +-2 다듬기(칸 너비가 1px 씩 다른 경우). 이웃 칸과는 안 겹치게.
        prev_b = out[-1][1] - E.ox if out else -10 ** 6
        nxt_a = pos[i + 1] if i + 1 < len(pos) else 10 ** 6
        r0, r1 = max(a - 2, prev_b + gap + 1, 0), min(a + 2, W - 1)
        a = r0 + int(lp[r0:r1 + 1].argmax()) if r1 >= r0 else a
        b0 = pos[i] + w - 1
        r0, r1 = max(b0 - 2, a + 3), min(b0 + 2, nxt_a - gap - 1, W - 1)
        bb = r0 + int(rp[r0:r1 + 1].argmax()) if r1 >= r0 else b0
        c = min(_conf(lp[a], _noise(lp, lo, hi, a)), _conf(rp[bb], _noise(rp, lo + w - 1, hi + w - 1, bb)))
        out.append((a + E.ox, bb + E.ox, c))
    return out


def _row_y(E, xs, y_lo, y_hi, hr):
    """가로를 안 칸들 xs=[(x0,x1)] 로 세로(위·아래)를 같이 찾는다.
    점수 = 위 테두리 + 아래 테두리(칸 안쪽 가로 평균) + 그 높이 내내 왼·오른 테두리 기둥의 평균 세기.
    기둥 항이 있어야 '아이콘 아래 테두리 선 ~ 그 밑 다른 선' 같은 가짜 상자가 진다(테두리 선은 위아래 다 어두워서
    위·아래 항만으로는 구분이 안 됨). 결과 (y0, y1, judge) 화면 좌표, judge(y0, y1) 는 확신 재는 함수."""
    spans = []
    for a, b in xs:
        d = int(round((b - a) * 0.2))
        spans.append((a + d, b - d))
    tp, bp = E.rowprof(E.T, spans), E.rowprof(E.B, spans)
    # 칸 사이 틈에서도 같은 줄에 테두리가 있으면 칸 테두리가 아니라 길게 가로지르는 선이다(툴팁 창 아래 끝, 체력바 등).
    # 아이콘 위·아래 테두리는 칸 안에만 있고 틈은 위아래 모두 어둡다. 틈에 있는 만큼 뺀다.
    gaps = [(b0 + 1, a1 - 1) for (a0, b0), (a1, b1) in zip(xs, xs[1:]) if a1 - 1 >= b0 + 1]
    # 위 테두리에만 적용한다: 아래쪽은 HUD 스킨에 따라 아이콘 아래 테두리와 같은 줄에 긴 선이 실제로 있고(5lf),
    # 720p 는 틈이 2px 라 번진 아래 테두리가 틈에도 나온다.
    if gaps:
        tp = tp - GAPK * np.maximum(E.rowprof(E.T, gaps), 0)
    Hh = len(tp)
    lc = np.zeros(Hh, np.float32)
    rc = np.zeros(Hh, np.float32)
    k = 0
    for a, b in xs:
        ca, cb = a - E.ox, b - E.ox
        if 0 <= ca < E.w and 0 <= cb < E.w:
            lc += E.L[:, ca]
            rc += E.R[:, cb]
            k += 1
    if not k:
        return None
    col = (lc + rc) / (2 * k)
    cs = np.concatenate([[0.0], np.cumsum(col)])
    lo, hi = max(0, y_lo - E.oy), min(Hh - 1, y_hi - E.oy)
    best = None
    for h in range(hr[0], hr[1] + 1):
        a = np.arange(lo, hi + 1)
        b = a + h - 1
        ok = b < Hh
        a, b = a[ok], b[ok]
        if a.size == 0:
            continue
        cm = (cs[b + 1] - cs[a]) / h
        sc = tp[a] + bp[b] + 2.0 * cm
        i = int(sc.argmax())
        if best is None or sc[i] > best[0]:
            best = (float(sc[i]), int(a[i]), int(b[i]), float(cm[i]))
    if best is None:
        return None
    _, a, b, cm = best

    def judge(ya, yb):
        """상자 (ya, yb)(화면 좌표)의 세로 확신: (위 테두리, 아래 테두리, 기둥)."""
        a, b = ya - E.oy, yb - E.oy
        n = b - a + 1
        cm = float(col[a:b + 1].mean())
        outside = np.concatenate([col[max(0, a - n):a], col[b + 1:b + 1 + n]])
        cn = float(np.median(np.abs(outside))) if outside.size else 0.0
        return (_conf(tp[a], _noise(tp, lo, hi, a)),
                _conf(bp[b], _noise(bp, lo + hr[0] - 1, hi + hr[1] - 1, b)),
                _conf(cm, cn))

    return a + E.oy, b + E.oy, judge


def _fit_row(E, boxes, vwin, hwin):
    """한 줄 상자들(같은 y·h). boxes: [(x,y,w,h)] 짐작.
    결과: (y0, y1, vconf, [(x0, x1, hconf)])."""
    ph = int(np.median([b[3] for b in boxes]))
    pw = int(np.median([b[2] for b in boxes]))
    py = int(np.median([b[1] for b in boxes]))
    # 아이콘은 거의 정사각형이다(배치표 높이는 덜 맞음). 크기 짐작은 큰 쪽.
    size = max(ph, pw)
    wr = (int(size * 0.8), int(np.ceil(size * 1.25)))
    # 1) 가로: 짐작 상자 가운데 띠에서(세로가 반 칸 틀려도 겹치는 줄이 남게 좁게)
    # 짐작이 반 칸쯤 틀리면 띠가 아이콘 아래쪽 글자·쿨타임 숫자에만 걸려 못 찾을 수 있어, 위아래로 1/3 칸 옮긴 띠도 보고
    # 칸 확신 평균이 가장 높은 것을 쓴다.
    xs, best = None, -1.0
    for k in (0, -1, 1):
        cy = py + ph // 2 + k * (size // 3)
        r = _row_x(E, boxes, cy - max(2, size // 4), cy + max(2, size // 4), hwin, wr)
        if r is not None and np.mean([c for a, b, c in r]) > best + 1e-6:
            xs, best = r, float(np.mean([c for a, b, c in r]))
    if xs is None:
        return None
    w = int(np.median([b - a + 1 for a, b, c in xs]))
    hr = (int(w * 0.94), int(np.ceil(w * 1.12)))
    # 2) 세로: 찾은 가로 테두리 기둥으로
    wide = float(np.mean([b - a + 1 for a, b, c in xs]))
    v = _row_y(E, [(a, b) for a, b, c in xs], py - vwin, py + vwin, hr)
    if v is None:
        return None
    y0, y1, judge = v
    # 아이콘은 높이 = 너비 +-1 (실측 4개 영상). 2px 넘게 높으면 위에 붙은 다른 것(스킬 레벨 업 단추가 아이콘 위
    # 테두리에 틈 없이 붙어 위 테두리가 안 보임)을 잡은 것이라, 늘 또렷한 아래 테두리에서 너비만큼 올린다.
    if (y1 - y0 + 1) > wide + 2:
        y0 = y1 - int(round(wide))
    ct, cb, cc = judge(y0, y1)
    if ct < ACCEPT and cb >= ACCEPT and abs((y1 - y0 + 1) - wide) <= 1.5:
        vc = 0.9 * min(cb, cc)      # 위 테두리가 안 보여도 아래 테두리·기둥·정사각형으로 정함(레벨 업 단추)
    else:
        vc = min(ct, cb, cc)
    # 3) 찾은 세로 범위 안쪽 띠로 가로를 다시
    d = int((y1 - y0) * 0.2)
    xs2 = _row_x(E, boxes, y0 + d, y1 - d, hwin, (w - 2, w + 2))
    if xs2 is not None:
        xs = xs2
    return y0, y1, vc, xs


def _w_pred(boxes):
    return float(np.median([b[2] for b in boxes]))


def snap(frame, anchors):
    """frame: BGR 화면 한 장, anchors: {이름: [x,y,w,h]} 배치표 앵커(화면 픽셀).
    돌려줌: (앵커 dict, {조각: 확신 0~1}, 덤 dict{"item_slots": [...] 아이템을 놓았을 때만}).
    앵커 dict 는 받은 것 전부(미니맵 등 안 다루는 것은 그대로). 옮긴 조각만 확신에 들어가고, 못 찾은 조각은 그대로다."""
    out = {k: list(v) for k, v in anchors.items()}
    conf, extra = {}, {}
    need = [n for n in ABIL + SPELL + ("items",) if n in anchors]
    if not need or frame is None or frame.size == 0:
        return out, conf, extra
    bx = [anchors[n] for n in need]
    m = max(max(b[2], b[3]) for b in bx)
    x0 = min(b[0] for b in bx) - m
    x1 = max(b[0] + b[2] for b in bx) + m
    y0 = min(b[1] for b in bx) - m
    y1 = max(b[1] + b[3] for b in bx) + m
    E = _Edges(frame, x0, y0, x1, y1)
    row = None

    if all(n in anchors for n in ABIL):
        boxes = [anchors[n] for n in ABIL]
        s = max(boxes[0][2], boxes[0][3])
        r = _fit_row(E, boxes, vwin=int(round(s * 0.6)), hwin=int(round(s * 0.35)))
        if r is not None:
            ya, yb, vc, xs = r
            # 세로를 찾고 가로까지 찾은 칸이 셋 이상일 때만 스킬 줄을 고친다. 그 칸들의 가운데 점으로 직선(간격 u)을 잡고,
            # 가로를 못 찾은 한 칸(그림이 테두리와 비슷하게 밝은 칸 등)은 그 직선 위에 다른 칸 너비로 놓는다.
            # 가운데 점은 테두리가 양쪽으로 1px 번져도 그대로라 왼쪽 테두리보다 덜 흔들린다.
            ok = [(i, (a + bb + 1) / 2.0, hc) for i, (a, bb, hc) in enumerate(xs) if hc >= ACCEPT]
            if vc >= ACCEPT and len(ok) >= 3:
                u, c0 = np.polyfit([o[0] for o in ok], [o[1] for o in ok], 1)
                if 0.9 * _w_pred(boxes) < u < 1.6 * _w_pred(boxes):
                    c = min(vc, min(o[2] for o in ok))
                    wm = float(np.median([xs[o[0]][1] - xs[o[0]][0] + 1 for o in ok]))
                    for i, (n, (a, bb, hc)) in enumerate(zip(ABIL, xs)):
                        if hc < ACCEPT:
                            a = int(round(c0 + i * u - wm / 2.0))
                            bb = a + int(round(wm)) - 1
                        out[n] = [a, ya, bb - a + 1, yb - ya + 1]
                        conf[n] = round(c if hc >= ACCEPT else 0.9 * c, 2)
                    row = ((ya + yb + 1) / 2.0, float(u), float(c0 + 3 * u), c)

    # 주문·아이템: 스킬 줄에서 잰 비율로 놓는다(ROW 설명). 스킬 줄을 확신 있게 못 찾았으면 그대로 둔다.
    if row is not None:
        mid, u, rc, c = row

        def put(l, t, r, b):
            x0, y0 = int(round(rc + l * u)), int(round(mid + t * u))
            return [x0, y0, int(round(rc + r * u)) - x0, int(round(mid + b * u)) - y0]

        st, sb = ROW["spell_tb"]
        for n in SPELL:
            if n in anchors:
                l, r = ROW[n]
                out[n] = put(l, st, r, sb)
                conf[n] = round(c, 2)
        if "items" in anchors:
            l, t, r, b = ROW["items"]
            out["items"] = put(l, t, r, b)
            conf["items"] = round(c, 2)
            p, q, rp = ROW["item_pitch"], ROW["item_slot"], ROW["item_row_pitch"]
            extra["item_slots"] = [put(l + k * p, t + j * rp, l + k * p + q, t + j * rp + q)
                                   for j in range(2) for k in range(4)]
    return out, conf, extra
