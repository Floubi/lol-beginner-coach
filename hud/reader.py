"""한 장을 읽어 HudState 를 낸다. 실시간(윈도우 화면)과 영상(서버) 둘 다 같은 길을 쓴다."""
from dataclasses import dataclass, field, asdict

import cv2
import numpy as np

from . import bars, cooldown, digits
from .layout import ABILITIES, SPELLS


@dataclass
class HudState:
    t: float                              # 출처의 시각(영상 초, 또는 실시간 timestamp)
    clock: int | None = None              # 게임 시계(초)
    hp_ratio: float | None = None
    mp_ratio: float | None = None
    level: int | None = None
    gold: int | None = None
    cs: int | None = None
    abilities: dict = field(default_factory=dict)   # {'q': {'ready':bool,'cd':float|None,'v':float}}
    spells: dict = field(default_factory=dict)      # {'d': ...}
    items: list = field(default_factory=list)       # 칸마다 True/False(차 있나)
    ok: bool = False                      # HUD 가 보이는 장인가

    def as_dict(self):
        return asdict(self)


def _slot_dict(s):
    return {"ready": s.ready, "cd": s.cd, "v": s.value, "learned": s.learned}


def item_filled(crop, thresh=0.10):
    """빈 칸은 거의 검다. 아이콘이 있으면 색과 밝기가 올라간다."""
    if crop.size == 0:
        return False
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    h, w = crop.shape[:2]
    m = max(1, int(round(min(h, w) * 0.15)))
    v = hsv[m:h - m, m:w - m, 2].astype(float) / 255.0
    return bool(v.mean() > thresh and v.std() > 0.05)


class HudReader:
    def __init__(self, calib, w, h):
        self.lay = calib.layout(w, h)
        self.calib = calib

    def read(self, frame, t=0.0):
        lay = self.lay
        st = HudState(t=t)
        tb = digits.read_topbar(lay.crop(frame, "topbar"))
        st.clock = tb["clock"]
        st.ok = st.clock is not None
        b = bars.read_bars(frame, lay)
        st.hp_ratio, st.mp_ratio = b["hp_ratio"], b["mp_ratio"]
        st.level = digits.read_int(lay.crop(frame, "level"))
        st.gold = digits.read_int(lay.crop(frame, "gold_hud"))
        st.cs = tb["cs"]
        st.abilities = {n[-1]: _slot_dict(cooldown.read_slot(lay.crop(frame, n))) for n in ABILITIES}
        st.spells = {n[-1]: _slot_dict(cooldown.read_slot(lay.crop(frame, n), spell=True)) for n in SPELLS}
        st.items = [item_filled(frame[y:y + bh, x:x + bw]) for x, y, bw, bh in lay.item_boxes()]
        return st
