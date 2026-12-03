"""영상(또는 화면)마다 HUD 크기·위치를 맞춘다.

같은 1280x720이라도 사람마다 HUD 크기 설정이 달라 아이콘 위치가 달라진다. 그래서 고정 좌표만으로는
안 되고, 한 번 재서 배율·치우침을 구해 두고 쓴다.

기준점은 체력바다. 체력바는 항상 왼쪽 끝부터 차므로 왼쪽 모서리가 흔들리지 않고,
화면 가운데에서 기준 125px 왼쪽에 있어 배율을 재기에 충분히 길다.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from .layout import Layout, REF_H, REF_W, REGIONS

HP_REF_X, HP_REF_Y = REGIONS["hp_bar"][0], REGIONS["hp_bar"][1]
BASE = REF_W / 2 - HP_REF_X          # 125


@dataclass
class Calib:
    scale: float          # player 무리의 실제 배율(화면 픽셀 기준)
    dy: int               # player 무리의 세로 치우침
    hud_scale: float      # 해상도를 뺀 HUD 크기 설정값
    frames_used: int
    top_scale: float = 1.0
    top_dx: int = 0
    dx: int = 0           # player 무리의 가로 치우침 (refine_player 가 채움)

    def layout(self, w, h):
        lay = Layout.for_frame(w, h, player=self.hud_scale, top=self.top_scale)
        s, _, _ = lay.groups["player"]
        lay.groups["player"] = (s, self.dx, self.dy)
        s2, _, _ = lay.groups["top"]
        lay.groups["top"] = (s2, self.top_dx, 0)
        return lay


def _bar_rows(frame):
    h, w = frame.shape[:2]
    y0 = int(h * 0.85)
    b = frame[y0:, :int(w * 0.75)].astype(np.int16)
    B, G, R = b[:, :, 0], b[:, :, 1], b[:, :, 2]
    green = (G > 80) & (G - R > 35) & (G - B > 35)
    blue = (B > 80) & (B - R > 35) & (B - G > 20)
    out = {}
    for name, m in (("hp", green), ("mp", blue)):
        rows = m.sum(1)
        if rows.max() < w * 0.05:
            return None
        top = int(rows.argmax())
        xs = np.where(m[top])[0]
        # 가장 긴 연속 구간만 (미니맵·화면 효과 때문에 떨어진 점이 섞인다)
        if len(xs) < 20:
            return None
        cuts = np.where(np.diff(xs) > 3)[0]
        segs = np.split(xs, cuts + 1)
        seg = max(segs, key=len)
        if len(seg) < 20:
            return None
        out[name] = (y0 + top, int(seg[0]), int(seg[-1]))
    return out


def measure_frame(frame):
    r = _bar_rows(frame)
    if r is None:
        return None
    h, w = frame.shape[:2]
    hp_y, hp_x0, _ = r["hp"]
    mp_y, mp_x0, _ = r["mp"]
    if not (0 < mp_y - hp_y < 40) or abs(mp_x0 - hp_x0) > 4:
        return None
    scale = (w / 2 - hp_x0) / BASE
    if not 0.4 < scale < 4.0:
        return None
    # 세로 치우침: 기준 좌표가 예측하는 체력바 y 와 실제 y 의 차
    dy = hp_y - (h + (HP_REF_Y - REF_H) * scale)
    return scale, float(dy)


def refine_player(frame, calib, span=7):
    """체력바로 잡은 뒤 남는 몇 픽셀을 스킬 칸 테두리로 마저 맞춘다.

    체력바는 배율을 잘 주지만 세로 기준점이 1~2px 흔들린다. 스킬 아이콘은 넷이 같은 간격으로
    놓여 테두리가 또렷하므로, 예측한 테두리 자리에 실제 경계가 얼마나 몰렸는지로 (dx, dy) 를 고른다.
    이게 어긋나면 쿨다운 숫자가 상자 밖으로 잘려 Q 칸처럼 거의 못 읽게 된다(11-28 실측).
    """
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))
    lay = calib.layout(frame.shape[1], frame.shape[0])
    boxes = [lay.box(n) for n in ("ability_q", "ability_w", "ability_e", "ability_r")]
    H, W = g.shape
    best, arg = -1.0, (0, 0)
    for dy in range(-span, span + 1):
        for dx in range(-span, span + 1):
            s = 0.0
            for x, y, w, h in boxes:
                x, y = x + dx, y + dy
                if x < 1 or y < 1 or x + w + 1 >= W or y + h + 1 >= H:
                    s = -1.0
                    break
                s += float(gx[y:y + h, x].mean() + gx[y:y + h, x + w].mean())
                s += float(gy[y, x:x + w].mean() + gy[y + h, x:x + w].mean())
            if s > best:
                best, arg = s, (dx, dy)
    return arg


def calibrate(path, max_frames=40, step=None, refine=True):
    """영상에서 여러 장을 재서 중앙값을 쓴다. 그다음 스킬 칸으로 몇 픽셀을 더 맞춘다."""
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
    step = step or max(1, int(round(fps)))
    got, keep, n, w, h = [], [], -1, 0, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        n += 1
        if n % step:
            continue
        h, w = frame.shape[:2]
        m = measure_frame(frame)
        if m:
            got.append(m)
            if len(keep) < 9:
                keep.append(frame)
        if len(got) >= max_frames:
            break
    cap.release()
    if len(got) < 3:
        return None
    a = np.array(got)
    scale = float(np.median(a[:, 0]))
    dy = float(np.median(a[:, 1]))
    cal = Calib(scale=round(scale, 4), dy=int(round(dy)),
                hud_scale=round(scale / (h / REF_H), 4), frames_used=len(got))
    if refine and keep:
        offs = np.array([refine_player(f, cal) for f in keep])
        cal.dx = int(np.median(offs[:, 0]))
        cal.dy += int(np.median(offs[:, 1]))
    return cal
