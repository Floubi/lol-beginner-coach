"""미니맵에서 이번 판 10명의 위치를 찾고 시간에 따라 따라간다 (12-03 실측판).

방식: 챔피언마다 '그 판에서 쓰는 그림'(점수판 초상화 또는 스킨별 원형 아이콘)을 템플릿으로,
원형 마스크 정규 상관(TM_CCOEFF_NORMED 와 같은 값)을 FFT 로 미니맵 전체에 한 번에 계산한다.
- 템플릿을 Data Dragon 기본 그림으로 쓰면 안 된다: 스킨이 미니맵 아이콘을 바꾼다(시비르·카밀 실측).
- 크기 12·13·14(720p 미니맵 167px 기준)를 미니맵 크기에 비례해 쓴다.
- 시간 추적: 점수 >= hi 면 '확실히 봄'. 아니면 최근 W초 안에 확실히 본 자리 반경 R 안에서 >= lo 면 받는다.
  시간은 '확실히 본' 때만 갱신한다. 추적으로 받은 걸로 갱신하면 가짜 하나가 끝없이 이어진다(실측 30초 유령).
실측(12-03, 720p): 게임 A 27/30·엉뚱 1·유령 0/10, 따로 둔 게임 C 22/24·엉뚱 0, 한 장 25.6ms(1스레드).
"""
from dataclasses import dataclass, field

import cv2
import numpy as np

REF_SIDE = 167                 # 이 값들을 고른 720p 미니맵 한 변(px)
REF_SIZES = (12, 13, 14)       # 그때의 아이콘 지름 후보(px)
HI, LO, R, W = 0.78, 0.55, 0.04, 2.0   # 점수판 초상화 템플릿: 게임 A 로 고르고 게임 C 로 확인한 값
# 스킨별 원형 아이콘(CommunityDragon) 템플릿: 가운데를 1.35배 확대해 쓰고 lo 0.50.
# 12-03 실측: 게임 A 29/30·엉뚱 0·유령 0, 따로 둔 게임 C 22/24·엉뚱 0 (점수판 초상화보다 낫다)
CIRCLE_FILL, CIRCLE_LO = 1.35, 0.50


def circle_template(img, fill=CIRCLE_FILL):
    """원형 아이콘에서 미니맵 템플릿: 가장자리를 잘라 가운데를 키운다(미니맵 아이콘은 고리가 바깥을 덮는다)."""
    n = img.shape[0]
    c = int(round(n * (1 - 1 / fill) / 2))
    return img[c:n - c, c:n - c] if c > 0 else img


def circle_mask(s, r=0.40):
    yy, xx = np.mgrid[0:s, 0:s]
    c = (s - 1) / 2
    return (((yy - c) ** 2 + (xx - c) ** 2) <= (r * s) ** 2).astype(np.float32)


class ScoreMaps:
    """미니맵 한 장 -> {이름: 점수 지도(미니맵과 같은 크기, 아이콘 중심 좌표 기준)}"""

    def __init__(self, side=REF_SIDE):
        k = side / REF_SIDE
        self.sizes = tuple(sorted({max(8, int(round(s * k))) for s in REF_SIZES}))
        self._prep = {}

    def _tmpl(self, name, img, s, P, m, N):
        key = (name, id(img), s, P)
        if key not in self._prep:
            t = cv2.resize(img, (s, s), interpolation=cv2.INTER_AREA).astype(np.float32)
            tc = np.stack([(c - (c * m).sum() / N) * m for c in cv2.split(t)])
            self._prep[key] = (np.conj(np.fft.rfft2(tc, s=P)), float(np.sqrt((tc * tc).sum())))
        return self._prep[key]

    def __call__(self, mm, templates):
        H, Wd = mm.shape[:2]
        I = mm.astype(np.float32)
        out = {n: np.full((H, Wd), -1.0, np.float32) for n in templates}
        for s in self.sizes:
            # 소수 크기(179, 181 등)의 FFT 는 3배 느리다
            P = (cv2.getOptimalDFTSize(H + s), cv2.getOptimalDFTSize(Wd + s))
            F = np.fft.rfft2(np.moveaxis(I, 2, 0), s=P)
            F2 = np.fft.rfft2((I * I).sum(2), s=P)
            m = circle_mask(s)
            N = m.sum()
            Fm = np.conj(np.fft.rfft2(m, s=P))
            vh, vw = H - s + 1, Wd - s + 1
            S1 = np.fft.irfft2(F * Fm, s=P)[:, :vh, :vw]
            S2 = np.fft.irfft2(F2 * Fm, s=P)[:vh, :vw]
            den = np.sqrt(np.maximum(S2 - (S1 * S1).sum(0) / N, 1e-3))
            for n, img in templates.items():
                K, nt = self._tmpl(n, img, s, P, m, N)
                sc = np.fft.irfft2((K * F).sum(0), s=P)[:vh, :vw] / (den * nt + 1e-6)
                o = s // 2
                sub = out[n][o:o + vh, o:o + vw]
                np.maximum(sub, sc, out=sub)
        return out


@dataclass
class Seen:
    x: float                   # 미니맵 한 변을 1로 둔 좌표
    y: float
    score: float
    how: str                   # 'strong'(확실히 봄) | 'tracked'(최근 자리 근처에서 이어 봄)


@dataclass
class Tracker:
    hi: float = HI
    lo: float = LO
    radius: float = R
    window: float = W
    _last: dict = field(default_factory=dict)   # 이름 -> (확실히 본 시각, x px, y px)

    def reset(self):
        self._last.clear()

    def step(self, t, maps):
        """maps: ScoreMaps 결과. 반환 {이름: Seen 또는 None(못 봄)}"""
        res = {}
        for n, sm in maps.items():
            H = sm.shape[0]
            j = int(np.argmax(sm))
            y, x = divmod(j, sm.shape[1])
            g = float(sm[y, x])
            if g >= self.hi:
                self._last[n] = (t, x, y)
                res[n] = Seen(x / H, y / H, g, 'strong')
                continue
            res[n] = None
            if n in self._last and t - self._last[n][0] <= self.window:
                t0, px, py = self._last[n]
                r = max(1, int(self.radius * H))
                y0, x0 = max(0, py - r), max(0, px - r)
                win = sm[y0:py + r + 1, x0:px + r + 1]
                jj = int(np.argmax(win))
                yy, xx = divmod(jj, win.shape[1])
                v = float(win[yy, xx])
                if v >= self.lo:
                    self._last[n] = (t0, x0 + xx, y0 + yy)
                    res[n] = Seen((x0 + xx) / H, (y0 + yy) / H, v, 'tracked')
        return res


class MinimapReader:
    """한 판 동안 쓰는 묶음: 템플릿 + 점수 지도 + 추적"""

    def __init__(self, templates, side=REF_SIDE, kind="portrait"):
        """kind: 'portrait'(점수판 초상화 그대로) | 'circle'(원형 아이콘 원본, 여기서 잘라 씀)"""
        self.kind = kind
        self.templates = {}
        self.maps = ScoreMaps(side)
        self.tracker = Tracker(lo=CIRCLE_LO if kind == "circle" else LO)
        for n, img in templates.items():
            self.set_template(n, img)

    def set_template(self, name, img):
        self.templates[name] = circle_template(img) if self.kind == "circle" else img

    def read(self, mm, t):
        if not self.templates:
            return {}
        return self.tracker.step(t, self.maps(mm, self.templates))
