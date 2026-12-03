"""실시간 길: 내 화면을 찍어 같은 읽기 코드에 먹인다. 윈도우 게임 PC 용.

영상에서 읽는 길과 코드가 같다. 다른 건 장을 어디서 가져오는지뿐이다.
게임 과정에 손대지 않는다 — 화면을 찍기만 하고, 메모리도 안 보고 키도 안 보낸다.

쓰기:
    from hud.live import ScreenSource, LiveReader
    r = LiveReader()            # 처음 몇 장으로 HUD 크기를 스스로 맞춘다
    for st in r.stream(fps=5):
        print(st.clock, st.abilities)
"""
import time

import numpy as np

from .calibrate import Calib, measure_frame
from .layout import REF_H
from .reader import HudReader


class ScreenSource:
    def __init__(self, monitor=1):
        import mss
        self._mss = mss.mss()
        self.mon = self._mss.monitors[monitor]

    def grab(self):
        return np.asarray(self._mss.grab(self.mon))[:, :, :3]


class LiveReader:
    def __init__(self, source=None, calib=None):
        self.src = source or ScreenSource()
        self.calib = calib
        self.reader = None

    def _ensure(self, frame):
        if self.reader is not None:
            return True
        if self.calib is None:
            m = measure_frame(frame)
            if m is None:
                return False
            scale, dy = m
            self.calib = Calib(scale=scale, dy=int(round(dy)),
                               hud_scale=scale / (frame.shape[0] / REF_H), frames_used=1)
        self.reader = HudReader(self.calib, frame.shape[1], frame.shape[0])
        return True

    def read_once(self):
        frame = self.src.grab()
        if not self._ensure(frame):
            return None
        return self.reader.read(frame, time.time())

    def stream(self, fps=5.0):
        period = 1.0 / fps
        while True:
            t0 = time.time()
            st = self.read_once()
            if st is not None:
                yield st
            time.sleep(max(0.0, period - (time.time() - t0)))
