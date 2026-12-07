"""정글 캠프 리젠 타이머: 미니맵에서 캠프 아이콘이 사라진 때를 처치 시각으로 보고 정해진 리젠 시간을 더한다.

왜 화면인가: 라이엇 공식 Live Client API 는 용·바론·전령·유충 처치만 알려 주고 일반 캠프 처치는 안 준다.
그래서 미니맵 그림만 본다(게임 메모리·입력 없음).

미니맵(LiveMinimap 과 같이 한 변 REF 로 줄인 그림)에서 캠프 자리마다 본 것(12-07, 26.23 영상 3판):
- 살아 있음: 지름 2~3px 밝은 점(작은 캠프 노랑, 버프 주황·붉은색). 바탕(어두운 빈터)보다 밝기 +50 이상.
- 처치됨: 점이 없다. 관전 화면·고급 보기면 그 자리에 흰 숫자('2m+', '1:57')가 뜬다(첫 생성 전 10초는 노란 숫자).
- 가림: 챔피언 아이콘(파랑·빨강 테)·시야 네모·핑이 덮으면 알 수 없다. 정글러가 캠프를 잡는 동안 늘 덮인다.
- 시야가 밝힌 땅은 크림색이라 가장자리가 글자처럼 보이고, 빨간 와드·핑은 노랗게 보일 수 있다 -> 노랑은 R-B·G-B 둘 다 본다.
판단 규칙
- 처치 = '살아 있음' 다음에 '없음'(빈 자리·게임 숫자)이 CONFIRM_S 이상, 본 장의 EMPTY_SHARE 이상일 때.
  처치 시각: 작은 캠프가 산 점 바로 다음 장에 '2m+'로 바뀌면 그 순간(게임이 쓰는 순간이 처치 순간).
  아니면 마지막으로 산 걸 본 때와 처음 없는 걸 본 때 사이 GAP_WEIGHT 지점(정글러가 덮고 잡는 동안은 안 보임).
  그 사이가 MAX_GAP_S 를 넘으면 모른다 -> 아무것도 안 띄움.
- 첫 생성 순간(0:55·1:07)과 리젠 시각엔 캠프가 반드시 살아 있으므로 그때를 '마지막으로 산 때'로 둔다.
- 안개 속 캠프는 게임이 마지막으로 본 아이콘을 그대로 둔다(12-07 플레이어 화면에서 확인: 1:18 에 죽은 적 블루가 5:13 까지 보임).
  시야가 닿는 순간 아이콘이 꺼지면 그때 죽은 것처럼 보인다. 그래서 꺼지기 직전 PRESENCE_S 안에 그 자리에 무언가(잡는 사람)가
  덮고 있었거나 게임 숫자가 뜬 경우만 믿는다. 내 챔피언이 시야를 가져가며 덮는 경우는 못 거른다(남은 오탐).
- 타이머가 도는 중에 산 점이 ALIVE_CONFIRM 장 이어지면(게임 숫자 직후면 ALIVE_HOLD_TEXT_S 동안) 잘못 본 처치로 보고 지운다.
- 게임이 그 자리에 자기 숫자를 쓰고 있으면(고급 보기·관전) 우리 글자는 숨긴다(두 줄로 겹쳐 보임).
"""
from __future__ import annotations

import json
import os

import cv2
import numpy as np

REF = 167                    # hud.minimap2.REF_SIDE 와 같은 값(LiveMinimap 이 줄인 미니맵 한 변)
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "camps.json")

# 판정 문턱(720p 관전 영상 2판에서 고르고 1080p 플레이어 화면 1판으로 확인, 12-07. 미니맵 읽기 4장/초 기준)
DOT_MIN = 40                 # 산 캠프 점: 주변 중앙값보다 이만큼 밝음
EMPTY_MAX = 22               # 빈 자리: 가운데가 이보다 덜 밝음
WARM_MIN = 15                # 캠프 점은 노랑·주황·빨강(R-B >= 15). 흰 모래시계는 산 캠프로 안 봄
YELLOW_MIN = 45              # 노란 숫자 픽셀은 R-B, G-B 둘 다 50~100(실측). 크림색 밝은 땅은 R-B 30쯤, 빨간 와드·핑은 G-B 0 아래
YELLOW_TEXT = 13             # 11x9 창의 따뜻한 밝은 픽셀: 산 캠프 점 2~8개, 노란 숫자 21~30개(12-07 실측)
BUSY_COLOR = 12             # 15x15 창에 색 진한 무늬가 이만큼이면 무언가 덮고 있음
CONFIRM_S = 8.0              # '없음'이 이만큼 이어져야 처치로 봄. 2.5초면 잡는 동안 챔피언 밑이 빈 것처럼 보여 오탐 33건, 8초면 8건(12-07)
ALIVE_CONFIRM = 2            # '살아 있음'을 이만큼 연달아 봐야 믿음(한 장짜리 반짝임 거르기)
ALIVE_HOLD_TEXT_S = 2.0      # 3초 안에 게임 숫자를 본 자리는 산 점이 이만큼 이어져야 믿음(숫자 = 확실히 죽음)
EMPTY_SHARE = 0.5            # '없음' 줄 동안 본 장 가운데 '없음'이 이 비율 이상이어야 처치로 봄
MAX_GAP_S = 40.0             # 마지막 산 모습 ~ 처음 빈 모습 사이가 이보다 길면 처치 시각을 모른다
GAP_WEIGHT = 0.8             # 가려진 사이 어디쯤 죽었다고 볼지(0 = 마지막 산 모습, 1 = 처음 빈 모습)
PRESENCE_S = 8.0             # 꺼지기 직전 이 안에 누가 캠프에 있었어야 믿음
CAL_START_S = 57.0           # 자리 맞추기 시작(첫 생성 0:55 + 2초)
GAME_TEXT_HOLD_S = 5.0       # 게임 숫자를 본 뒤 이만큼은 우리 글자를 안 씀(챔피언이 잠깐 가려도 깜빡이지 않게)


def load(path=DATA):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def respawn_s(cfg, kind):
    return float(cfg["respawn"][kind])


# ── 한 장 특징 ─────────────────────────────────────────────────────────────
def maps(mm):
    """미니맵(REF×REF BGR) -> (대비, 흰 글자, 연한 것, 색 진한 무늬, 붉은기 R-B, 노란 글자). 장마다 한 번만 셈한다."""
    f = mm.astype(np.int16)
    lum = f.mean(axis=2).astype(np.float32)
    bg = cv2.medianBlur(lum.astype(np.uint8), 9).astype(np.float32)   # 2~3px 점은 지워지고 바탕만 남음
    con = lum - bg
    chroma = f.max(axis=2) - f.min(axis=2)
    pale = (con > 35) & (lum > 110) & (chroma < 50)           # 흰·연한 것: 게임 숫자, 시야 네모 선, 밝은 길
    white = pale & (chroma < 18)                              # 게임 숫자는 거의 무채색(실측 채도 9~10)
    # 챔피언 초상·와드·핑: 바탕과 크게 다르고 색이 진함. (720p 관전 화면 챔피언 테는 파랑이 옅어 테 색만으론 못 잡음)
    colorful = (np.abs(con) > 35) & (chroma > 45)
    warm = f[..., 2] - f[..., 0]
    # 노란 숫자: 진한 노랑(R-B, G-B 둘 다 큼). 크림색 밝은 땅(R-B 30쯤)과 빨간 와드·핑(G 낮음)을 빼려고 둘 다 본다.
    yellow = (con > 30) & (warm >= YELLOW_MIN) & (f[..., 1] - f[..., 0] >= YELLOW_MIN)
    return con, white, pale, colorful, warm, yellow


def _window(a, xi, yi, rx, ry):
    return a[yi - ry:yi + ry + 1, xi - rx:xi + rx + 1]


def observe(fm, x, y):
    """캠프 자리 (x, y)(REF 픽셀) 한 곳 -> 'alive' | 'empty' | 'text' | 'busy'.

    text = 게임이 그린 흰 숫자('2m+', '1:57'): 게임도 처치를 안다는 뜻이라 '처치됨'으로 쓴다.
    busy = 가림(챔피언·와드·시야 네모 선 등)이라 이번 장은 모름."""
    con, white, pale, colorful, warm, yellow = fm
    xi, yi = int(round(x)), int(round(y))
    if not (9 <= xi < REF - 9 and 9 <= yi < REF - 9):
        return "busy"
    # 리젠 10초 전부터 게임이 그 자리에 노란 숫자를 쓴다. 노란 점(산 캠프, 따뜻한 밝은 픽셀 2~8개)보다 훨씬 크다(21~30개).
    yel = _window(yellow, xi, yi, 5, 4)
    n_col = int(_window(colorful, xi, yi, 5, 4).sum())
    if int(yel.sum()) >= YELLOW_TEXT and yel.sum() >= 0.7 * n_col:
        return "text"
    col = _window(colorful, xi, yi, 7, 7).copy()
    col[6:9, 6:9] = False                       # 가운데 3x3 = 캠프 점 자리(노란 점도 색이 진함)
    if int(col.sum()) >= BUSY_COLOR:
        return "busy"
    wt = _window(white, xi, yi, 8, 4).copy()
    pw = _window(pale, xi, yi, 8, 4)
    # 시야 네모 선은 창을 가로(17칸)·세로(9칸)로 거의 다 지난다. 숫자는 14칸 안. 선 줄·칸을 지우고 센다.
    wt[pw.sum(axis=1) >= 14, :] = False
    wt[:, pw.sum(axis=0) >= 8] = False
    rows = int((wt.sum(axis=1) >= 3).sum())     # 숫자는 여러 줄에 걸쳐 굵다
    cols = int((wt.sum(axis=0) >= 2).sum())
    if rows >= 3 and cols >= 5:
        return "text"
    ring = _window(pale, xi, yi, 8, 4).copy()
    ring[2:7, 6:11] = False
    if int(ring.sum()) >= 4:
        return "busy"                           # 선이 지나감
    c3 = _window(con, xi, yi, 1, 1)
    j = np.unravel_index(int(np.argmax(c3)), c3.shape)
    peak = float(c3[j])
    if peak >= DOT_MIN and _window(warm, xi, yi, 1, 1)[j] >= WARM_MIN:
        return "alive"
    if peak < EMPTY_MAX:
        return "empty"
    return "busy"


# ── 자리 맞추기 ────────────────────────────────────────────────────────────
def fit_offset(cons, base, scales=None, shifts=None):
    """캠프 점이 잘 보이도록 (배율 s, 밀기 dx, dy)를 고른다. 미니맵 테두리 두께가 HUD 마다 달라서다.

    cons: 대비 지도 여러 장. base: {캠프: (x, y)} REF 픽셀. 점수 = 장마다 밝은 캠프 8곳 대비 합의 평균.
    -> (s, dx, dy, 점수)"""
    scales = scales if scales is not None else np.arange(0.94, 1.081, 0.005)
    shifts = shifts if shifts is not None else np.arange(-4.0, 4.01, 0.5)
    pts = np.array(list(base.values()), np.float32)
    c = (REF - 1) / 2.0
    stack = np.clip(np.stack(cons), 0, 80)
    best = (1.0, 0.0, 0.0, -1.0)
    for s in scales:
        q = c + (pts - c) * s
        for dx in shifts:
            xi = np.rint(q[:, 0] + dx).astype(int)
            if xi.min() < 0 or xi.max() >= REF:
                continue
            for dy in shifts:
                yi = np.rint(q[:, 1] + dy).astype(int)
                if yi.min() < 0 or yi.max() >= REF:
                    continue
                v = np.sort(stack[:, yi, xi], axis=1)[:, -8:].sum(1).mean()
                if v > best[3]:
                    best = (float(s), float(dx), float(dy), float(v))
    return best


# ── 시간 따라가기 ───────────────────────────────────────────────────────────
class Camp:
    """캠프 하나의 상태. down_at = 처치 추정 시각(게임 초), None 이면 타이머 없음."""

    def __init__(self, key, info, respawn):
        self.key, self.info, self.respawn = key, info, respawn
        self.last_alive = None       # 산 모습을 마지막으로 본 게임 시각
        self.alive_run = 0
        self.alive_since = None      # 이번 '살아 있음' 줄의 처음
        self.last_text = None        # 게임 숫자를 마지막으로 본 때
        self.empty_since = None      # 이번 '없음' 줄의 처음
        self.empty_n = 0             # 그 줄에서 '없음'으로 본 장 수
        self.seen_n = 0              # 그 줄에서 본 장 수(가림 포함)
        self.empty_text = False      # 그 줄에 게임 숫자가 있었나(게임이 처치를 안다는 뜻)
        self.last_busy = None        # 누가 덮고 있던 마지막 시각
        self.down_at = None
        self.last_gap = None
        self.unknown = False         # 처치는 봤지만 시각을 모름 -> 띄우지 않음
        self.watch_since = None      # 이 캠프를 보기 시작한 때
        self.prev_t, self.prev_obs = None, None
        self.text_onset = None       # 이번 '없음' 줄이 게임 숫자로 시작했으면 그 시각

    def step(self, obs, t):
        prev_t, prev_obs = self.prev_t, self.prev_obs
        self.prev_t, self.prev_obs = t, obs
        if self.watch_since is None or (prev_t is not None and t - prev_t > 5.0):
            self.watch_since = t             # 처음 보거나 한참 끊겼다 다시 봄
        if self.down_at is not None and self.left(t) < -10:
            # 리젠 시각이 지났다. 못 봤어도 캠프는 섰다 -> 그 순간 살아 있던 것으로 두고 새로 지켜본다.
            self.last_alive = self.down_at + self.respawn
            self.down_at, self.empty_since, self.empty_text = None, None, False
        if obs == "alive":
            self._alive(t)
            return
        self.alive_run, self.alive_since = 0, None
        if obs == "text":
            self.last_text = t
        if self.empty_since is not None:
            self.seen_n += 1
        if obs == "busy":
            self.last_busy = t
            return
        # empty / text = 점이 없다
        if self.empty_since is None:
            self.empty_since, self.empty_n, self.seen_n = t, 0, 1
            # 작은 캠프는 죽는 순간 게임이 '2m+'를 쓴다. 바로 전 장까지 (가려졌든 살았든) 숫자 없이 계속 봤다면
            # 숫자가 처음 뜬 때가 곧 처치 시각이다(가려진 동안 어림하는 것보다 정확).
            fresh = prev_t is not None and t - prev_t <= 1.5 and t - self.watch_since >= 5.0
            # 바로 전 장이 '가림'이면 숫자가 챔피언 밑에 숨어 있었을 수 있어 늦다 -> 그땐 아래 어림 규칙을 쓴다.
            self.text_onset = t if (obs == "text" and fresh and prev_obs == "alive"
                                    and self.info["kind"] == "small") else None
        self.empty_n += 1
        self.empty_text = self.empty_text or obs == "text"
        if self.down_at is not None or self.unknown or t - self.empty_since < CONFIRM_S:
            return
        # 가림 사이로 한두 장 빈 게 보인 것만으론 안 믿는다(챔피언이 계속 서 있으면 대부분 busy)
        if self.empty_n >= EMPTY_SHARE * self.seen_n:
            self._decide_clear()

    def _alive(self, t):
        """산 점을 봤다. 한 장짜리(선 모서리·챔피언 테)는 무시하고, 숫자가 막 보이던 자리면 더 오래 봐야 믿는다."""
        self.alive_run += 1
        if self.alive_since is None:
            self.alive_since = t
        hold = ALIVE_HOLD_TEXT_S if (self.last_text is not None and t - self.last_text < 3.0) else 0.0
        if self.alive_run < ALIVE_CONFIRM or t - self.alive_since < hold:
            return
        self.down_at = None
        self.unknown = False
        self.last_alive = t
        self.empty_since, self.empty_text = None, False

    def _decide_clear(self):
        """'없음'이 이어졌다: 언제 죽었는지 정한다. 못 정하면 unknown(아무것도 안 띄움)."""
        first_empty = self.empty_since
        if self.text_onset is not None:
            self.down_at, self.last_gap, self.last_alive = self.text_onset, None, None
            self.text_onset = None
            return
        if self.last_alive is None:
            self.unknown = True          # 산 걸 본 적이 없다(중간에 켬, 안개)
            return
        gap = first_empty - self.last_alive
        seen = self.empty_text or (self.last_busy is not None and
                                   self.last_busy >= self.last_alive - 1.0 and
                                   self.last_busy >= first_empty - PRESENCE_S)
        if gap > MAX_GAP_S or not seen:
            self.unknown = True
            return
        self.down_at = self.last_alive + GAP_WEIGHT * gap
        self.last_gap = gap
        self.last_alive = None

    def game_shows(self, t):
        """게임이 방금(GAME_TEXT_HOLD_S 안) 이 자리에 자기 타이머 숫자를 그렸나."""
        return self.last_text is not None and t - self.last_text < GAME_TEXT_HOLD_S

    def left(self, t):
        if self.down_at is None:
            return None
        return self.down_at + self.respawn - t


class CampTracker:
    """장마다 update(미니맵, 게임 시각). marks(게임 시각) 가 띄울 글자 목록을 준다."""

    def __init__(self, cfg=None):
        self.cfg = cfg if cfg is not None else load()
        self.camps = {k: Camp(k, v, respawn_s(self.cfg, v["kind"]))
                      for k, v in self.cfg["camps"].items() if v.get("track", True)}
        self.base = {k: (v["pos"][0] * REF - 0.5, v["pos"][1] * REF - 0.5)
                     for k, v in self.cfg["camps"].items() if v.get("track", True)}
        self.fit = None              # (s, dx, dy, 점수)
        self._cal = []               # 자리 맞추기용 대비 지도 모음
        self._cal_t = -1e9

    def reset(self):
        self.__init__(self.cfg)

    def where(self, key):
        """캠프 자리(REF 픽셀). 아직 못 맞췄으면 data 값 그대로."""
        x, y = self.base[key]
        if not self.fit:
            return x, y
        s, dx, dy, _ = self.fit
        c = (REF - 1) / 2.0
        return c + (x - c) * s + dx, c + (y - c) * s + dy

    def rebox(self, old, new):
        """미니맵 상자(x, y, w, h 화면 픽셀)가 바뀌었다(테두리를 다시 찾다 몇 px 다르게 잡는 일이 있다, 12-07 실측 354 -> 366).
        화면 위 캠프 자리는 그대로이므로 맞춘 값을 새 상자 기준으로 옮긴다. 안 옮기면 엉뚱한 픽셀을 보고 처치로 오인한다."""
        if not self.fit or not old or not new or tuple(old) == tuple(new):
            return
        s, dx, dy, score = self.fit
        c = (REF - 1) / 2.0
        kx, ky = old[2] / float(new[2]), old[3] / float(new[3])
        ndx = (c + dx + 0.5) * kx - 0.5 - c + (old[0] - new[0]) * REF / float(new[2])
        ndy = (c + dy + 0.5) * ky - 0.5 - c + (old[1] - new[1]) * REF / float(new[3])
        self.fit = (s * kx, ndx, ndy, score)

    def _calibrate(self, con, t):
        """첫 생성 뒤 몇 장을 모아 캠프 점 자리를 맞춘다. 점이 안 보이면(점수 낮음) 다음 묶음에서 다시."""
        # 0:55 에 버프·늑대·칼날부리 8곳이 선다. 첫 처치(빠르면 1:05)보다 먼저 맞춰야 첫 캠프를 놓치지 않는다.
        if self.fit or t < CAL_START_S or t - self._cal_t < 0.5:
            return
        self._cal_t = t
        self._cal.append(con)
        if len(self._cal) >= 8:
            f = fit_offset(self._cal, self.base)
            self._cal = []
            if f[3] >= 8 * 30:       # 밝은 점 8곳이 평균 대비 30 이상 = 점을 제대로 찾음
                self.fit = f

    def update(self, mm, t):
        """mm: REF×REF 미니맵(BGR), t: 게임 시각(초)."""
        if mm is None or t is None or mm.shape[:2] != (REF, REF):
            return
        fm = maps(mm)
        self._calibrate(fm[0], t)
        if not self.fit:
            return                   # 자리를 못 맞춘 채 읽으면 엉뚱한 픽셀을 본다
        for k, camp in self.camps.items():
            if t < camp.info["first"] + 1:
                continue             # 첫 생성 전 자리엔 게임의 노란 숫자가 있다
            if camp.last_alive is None and camp.prev_t is None and t - camp.info["first"] < 15:
                camp.last_alive = float(camp.info["first"])   # 첫 생성 순간엔 반드시 살아 있다(정글러가 덮고 서 있어도)
            camp.step(observe(fm, *self.where(k)), t)

    def marks(self, t):
        """[{key, pos(미니맵 상자 비율), text, left}] 남은 시간이 있는 것만."""
        out = []
        if t is None:
            return out
        for k, v in self.cfg["camps"].items():
            left = None
            if t < v["first"]:
                left = v["first"] - t          # 첫 생성 전: 정해진 시각까지
            elif k in self.camps:
                left = self.camps[k].left(t)
            if left is None or left <= 0:
                continue
            if k in self.camps and self.camps[k].game_shows(t):
                continue                       # 게임이 그 자리에 이미 숫자를 쓰고 있다(고급 보기·관전): 겹쳐 쓰면 두 줄로 번진다
            out.append({"key": k, "pos": tuple(v["pos"]) if k not in self.camps else self.pos(k),
                        "left": round(left, 1), "text": mmss(left)})
        return out

    def pos(self, key):
        """캠프 자리를 미니맵 상자 비율로(맞춘 값 반영)."""
        x, y = self.where(key)
        return ((x + 0.5) / REF, (y + 0.5) / REF)

    def states(self, t):
        """시험·기록용: {캠프: 'pre'|'alive'|'down'|'unknown'}"""
        out = {}
        for k, c in self.camps.items():
            out[k] = ("pre" if t < c.info["first"] else "down" if c.down_at is not None and c.left(t) > 0
                      else "unknown" if c.unknown else "alive")
        return out


def mmss(sec):
    """남은 초 -> 'm:ss'. 게임처럼 올림한다(0.2초 남았으면 0:01)."""
    s = int(-(-float(sec) // 1))
    return "%d:%02d" % (s // 60, s % 60)
