"""Tab 점수판 읽기: 점수판이 떠 있나, 10칸의 초상화·이름 칸 자르기.

좌표는 1280x720 에서 잰 값이고 화면 가운데 기준으로 높이 비율만큼 키운다(점수판은 화면 가운데에 뜬다).
1080p 등 다른 해상도에서 맞는지는 아직 안 재 봤다.

칸 순서: 0~4 = 왼쪽 열(파랑 팀) 위에서 아래, 5~9 = 오른쪽 열(빨강 팀).
본인 팀이 늘 왼쪽은 아니다(12-03 실측: 같은 사람이 판에 따라 왼쪽·오른쪽).

실측(12-03, 720p 9개 영상): 점수판 있음 0.83~1.0, 없음 0.28 이하 → 기준 0.6.
Tab 은 0.1~0.3초만 누르는 일이 많아 10Hz 정도로 봐야 놓치지 않는다(2Hz 는 놓침).
"""
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
ORN_BOX = (440, 110, 400, 55)          # 위 장식(마름모) x, y, w, h
ROWS_Y = (232, 282, 333, 384, 434)
PORTRAIT_X = (345, 705)
PORTRAIT_R = 17                         # 초상화 자를 반지름(px, 720p). 실제 원 지름 약 30px
NAME_X = ((468, 640), (828, 1000))
NAME_DY = (-27, -9)                     # 칸 가운데 y 기준 이름 글자 띠
THRESH = 0.6


class Scoreboard:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.s = h / 720.0
        self.cx = w / 2.0
        ref = cv2.imread(str(DATA / "tab_ornament_720.png"), cv2.IMREAD_GRAYSCALE)
        if abs(self.s - 1) > 1e-3:
            ref = cv2.resize(ref, None, fx=self.s, fy=self.s, interpolation=cv2.INTER_AREA)
        self.orn = ref

    def X(self, x):
        return int(round(self.cx + (x - 640) * self.s))

    def Y(self, y):
        return int(round(y * self.s))

    def score(self, frame):
        x, y, w, h = ORN_BOX
        pad = int(4 * self.s) + 1
        x0, y0 = self.X(x) - pad, self.Y(y) - pad
        x1, y1 = x0 + self.orn.shape[1] + 2 * pad, y0 + self.orn.shape[0] + 2 * pad
        if x0 < 0 or y0 < 0 or x1 > self.w or y1 > self.h:
            return 0.0
        g = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        return float(cv2.matchTemplate(g, self.orn, cv2.TM_CCOEFF_NORMED).max())

    def is_open(self, frame):
        return self.score(frame) >= THRESH

    def slots(self):
        """[(열 0|1, 줄 0~4)] 칸 순서"""
        return [(c, r) for c in (0, 1) for r in range(5)]

    def portrait(self, frame, i, size=34):
        """i번 칸 초상화(가운데 기준 정사각, 720p 기준 34px 로 맞춤)"""
        c, r = self.slots()[i]
        cx, cy = self.X(PORTRAIT_X[c]), self.Y(ROWS_Y[r])
        rr = int(round(PORTRAIT_R * self.s))
        crop = frame[cy - rr:cy + rr, cx - rr:cx + rr]
        if crop.shape[0] != size:
            crop = cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA)
        return crop

    def name_strip(self, frame, i):
        c, r = self.slots()[i]
        x0, x1 = NAME_X[c]
        y = ROWS_Y[r]
        return frame[self.Y(y + NAME_DY[0]):self.Y(y + NAME_DY[1]), self.X(x0):self.X(x1)]

    def read_names(self, frame, ocr_engine):
        """10칸 이름 글자 [(글자, 확신)]. OCR 은 ~/ocr-local 의 rapidocr 엔진(글자 찾기 없이 읽기만)."""
        out = []
        for i in range(10):
            strip = self.name_strip(frame, i)
            k = 36.0 / max(1, strip.shape[0])          # 글자 띠 높이 36px 로(720p 18px 의 2배)
            strip = cv2.resize(strip, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
            r = ocr_engine(strip, use_det=False, use_cls=False, use_rec=True)
            txt = r.txts[0] if r.txts else ""
            sc = float(r.scores[0]) if r.scores else 0.0
            out.append((txt.strip(), round(sc, 3)))
        return out
