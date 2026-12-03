"""스킬·소환사 주문 쿨다운 읽기.

핵심은 남은 초가 아니라 **상태가 바뀌는 순간**이다. 준비됨 -> 쿨다운으로 넘어가는 테두리만
잡으면 연계기(플래시+Q 등)를 알 수 있고, 이건 숫자를 못 읽어도 된다.
남은 초는 덤으로 글자본 맞추기로 읽는다.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from . import digits


@dataclass
class SlotState:
    ready: bool
    value: float          # 0(완전히 어두움) ~ 1(밝음)
    cd: float | None      # 남은 초, 못 읽으면 None
    learned: bool


def _inner(crop, top=0.18, side=None):
    """아이콘 테두리를 뺀 안쪽.

    위를 더 많이 잘라 낸다: 스킬 아이콘 오른쪽 위에는 **마나 소모량**(28, 50, 100 …)이 늘 찍혀 있다.
    스킬이 준비돼 쿨다운 숫자가 없을 때 이게 대신 읽혀 '언제나 같은 값'이 나온다
    (11-28 실측: W 칸이 내내 4.0, D 칸이 내내 1.0). 쿨다운 숫자는 한가운데라 위 30% 를 버려도 안 잘린다.
    """
    h, w = crop.shape[:2]
    m = max(1, int(round(min(h, w) * 0.12)))
    sm = m if side is None else max(1, int(round(w * side)))
    t = max(1, int(round(h * top)))
    return crop[t:h - m, sm:w - sm]


def read_slot(crop, ready_v=0.33, learn_v=0.16, spell=False):
    """spell=True 면 소환사 주문 칸. 300초짜리는 세 자리라 글자가 작고 아래쪽에 찍힌다."""
    if crop.size == 0:
        return SlotState(False, 0.0, None, False)
    a = _inner(crop)
    hsv = cv2.cvtColor(a, cv2.COLOR_BGR2HSV)
    v = float(hsv[:, :, 2].mean()) / 255.0
    # 소환사 주문의 세 자리(153 등)는 칸 너비를 거의 다 쓴다. 옆을 12% 깎으면 앞의 '1'이 잘려
    # 가늘어진 채 버려져 53 으로 읽힌다(12-03 실측, 플래시 153·139·133·123 이 전부 두 자리로). 숫자만 옆을 덜 깎는다.
    cd = read_cd(_inner(crop, side=0.04) if spell else a, min_h=0.26 if spell else 0.42)
    if cd is None and not spell:
        # 쿨다운 숫자가 위쪽 마나 소모량 조각이나 밝은 쿨다운 부채꼴 그림과 한 덩어리로 붙으면 글자로 안 잡혀
        # 밝은 칸이 '됨'으로 읽힌다(12-03 실측: 108·11·7 이 보이는데 됨). 위를 25% 더 깎아 한 번 더 읽는다.
        # 4영상: 확실히 돌던 순간 227개 중 134개를 새로 읽음(틀림 23), 진짜 준비된 칸 4663개 중 헛숫자 7개.
        cd = read_cd(a[int(round(a.shape[0] * 0.25)):], min_h=0.42)
    # 쿨다운 숫자가 밝아서 평균을 올리므로, 숫자가 보이면 준비됨이 아니다
    ready = cd is None and v >= ready_v
    learned = v >= learn_v or cd is not None
    return SlotState(ready, round(v, 4), cd, learned)


def read_cd(inner, min_score=0.76, min_h=0.42, center_tol=0.22):
    """아이콘 **한가운데** 큰 숫자. '12' 또는 '0.6' 꼴.

    아이콘에는 쿨다운 말고도 숫자가 찍힌다: 스킬은 오른쪽 위에 마나 소모량, 소환사 주문은
    오른쪽 아래에 남은 개수. 둘 다 구석이고 쿨다운만 한가운데다. 그래서 가로 한가운데에서
    많이 벗어난 무리는 버린다 — 높이·점수만으로 거르면 준비된 칸에서 구석 숫자를 쿨다운으로 읽는다.
    """
    gs = digits.same_line(digits.glyphs_in(inner, min_h=min_h, max_h=0.88))
    if not gs or len(gs) > 3:
        return None
    W = inner.shape[1] * digits.UP
    mid = (min(g[1] for g in gs) + max(g[1] + g[2] for g in gs)) / 2
    if abs(mid - W / 2) > center_tol * W:
        return None
    s = digits._decode(gs, min_score)
    if not s or not s.isdigit():
        return None
    # 소수점은 글자본에 없다. '0'으로 시작하는 두 자리는 '0.x' 꼴이다.
    if s[0] == "0" and len(s) == 2:
        return int(s[1]) / 10.0
    n = int(s)
    return None if n > 600 or (s[0] == "0" and len(s) != 1) else float(n)


def read_all(frame, lay, names):
    return {n: read_slot(lay.crop(frame, n)) for n in names}
