"""본 화면(미니맵 말고)에서 **적 챔피언이 어디 있는지**를 체력바로 찾는다.

왜 체력바인가: 체력바는 챔피언 그림이 아니라 게임이 그리는 UI다. 가로로 긴 네모, 정해진 두께,
팀에 따라 정해진 색. 그래서 '동작 알아보기'가 아니라 이 프로젝트가 잘하는 UI 읽기에 속한다.
챔피언 몸통을 알아보려 들면 스킨·각도·이펙트에 무너지지만 체력바는 안 그렇다.

적 = 빨강이 기본이다. 다만 색맹 모드 등 설정이 있으니 색은 한 군데(RED)에 모아 두고
출처마다 바꿀 수 있게 했다.

미니언·정글 몬스터도 체력바가 있으므로 **폭**으로 가른다. 챔피언 바가 훨씬 길다.
"""
from dataclasses import dataclass

import cv2
import numpy as np

# (H 아래, H 위, S 아래, V 아래) — OpenCV HSV (H 0~179)
RED = [(0, 8, 100, 50), (168, 179, 100, 50)]
GREEN = [(40, 85, 90, 80)]


@dataclass
class Bar:
    x: float          # 바 왼쪽 끝
    y: float          # 바 가운데 줄
    w: float
    h: float
    team: str

    @property
    def cx(self):
        return self.x + self.w / 2


def _mask(hsv, ranges):
    m = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi, s, v in ranges:
        m |= cv2.inRange(hsv, (lo, s, v), (hi, 255, 255))
    return m


def find_bars(frame, team="red", min_w=25, max_w=220, min_h=2, max_h=18, exclude=None):
    """[Bar] — 본 화면의 체력바. exclude 는 (x, y, w, h) 목록(HUD·미니맵 등 빼고 볼 곳)."""
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    m = _mask(hsv, RED if team == "red" else GREEN)
    if exclude:
        for ex, ey, ew, eh in exclude:
            m[max(0, ey):ey + eh, max(0, ex):ex + ew] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))
    n, lab, stats, cent = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if not (min_w <= bw <= max_w and min_h <= bh <= max_h):
            continue
        if bw < 3.2 * bh or area < 0.40 * bw * bh:
            continue
        out.append(Bar(float(x), float(y + bh / 2), float(bw), float(bh), team))
    return out


def has_level_box(frame, bar, min_bright=0.06, min_std=26.0):
    """챔피언 체력바 왼쪽에는 **레벨 상자**(어두운 네모 + 밝은 숫자)가 붙어 있다.
    미니언·정글 몬스터 바에는 없다. 미니언은 수가 많고 다 비슷해서, 안 걸러 내면
    바끼리 잘못 이어져 가짜 깜빡임이 쏟아진다(11-28 실측: 그래서 후보 16건이 전부 미니언이었다).
    """
    h = max(2.0, bar.h)
    bw = int(round(2.8 * h))
    x1 = int(round(bar.x)) - 1
    x0 = max(0, x1 - bw)
    y0 = max(0, int(round(bar.y - 1.9 * h)))
    y1 = min(frame.shape[0], int(round(bar.y + 1.9 * h)))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return False
    g = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    return float(g.std()) >= min_std and float((g > 150).mean()) >= min_bright


def champion_bars(frame, team="red", **kw):
    return [b for b in find_bars(frame, team, **kw) if has_level_box(frame, b)]


def default_exclude(lay, frame_shape):
    """HUD·미니맵·아군 초상처럼 체력바가 아닌 빨강이 있는 곳."""
    h, w = frame_shape[:2]
    boxes = [lay.box(n) for n in ("minimap", "portraits", "items", "topbar")]
    boxes.append((0, int(h * 0.90), w, int(h * 0.10)))     # 아래 HUD 띠 전체
    return boxes
