"""정글 캠프 리젠 타이머(hud/camps.py) 시험. CI 에서 돈다.

1) 실제 영상(26.23 관전 화면 720p, 플레이어 화면 1080p)에서 자른 캠프 자리 조각을 한 장씩 판정한다.
   시야가 밝힌 크림색 땅·빨간 원을 게임 숫자로 읽으면 안 된다(12-07 전엔 이 둘이 처치 시각을 10~20초 앞당겼다).
2) 미니맵 두 장으로 캠프 자리 맞추기(HUD 마다 미니맵 테두리가 달라 배율·밀기를 찾는다).
3) 관측 순서(4장/초)를 넣어 처치 시각·취소·모름 규칙을 본다. 하나는 실제 영상에서 뽑은 순서다.
4) 첫 생성 카운트다운과 m:ss 올림.
쓰기: python tests/check_camps.py
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import cv2  # noqa: E402

from hud import camps  # noqa: E402

DATA = os.path.join(HERE, "tests", "data", "camps")
fails = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(info)) if info else ""))
    if not ok:
        fails.append(name)


# 1) 조각 판정 ---------------------------------------------------------------
# 조각은 41x41, 캠프 자리가 가운데(20, 20). 파일 이름: <무엇>_<캠프>_<spec=관전|pov=플레이어>
CROPS = {
    "alive_wolves_spec": "alive", "alive_gromp_spec": "alive", "alive_wolves_pov": "alive",
    "text2m_wolves_spec": "text",          # 처치 직후 게임이 쓰는 '2m+'
    "textcount_krugs_spec": "text",        # 흰 m:ss
    "yellow4_krugs_spec": "text",          # 리젠 10초 전 노란 숫자
    "text_gromp_pov": "text", "text_red_pov": "text",
    "empty_red_pov": "empty",
    "busy_raptors_pov": "busy",            # 내 챔피언 초상이 덮음
    "litground_wolves_spec": "busy",       # 시야가 밝힌 크림색 땅 가장자리: 숫자 아님
    "litground2_wolves_spec": "busy",
    "reddisk_gromp_spec": "busy",          # 빨간 원(와드·핑): 노란 숫자 아님
}
for name, want in CROPS.items():
    img = cv2.imread(os.path.join(DATA, name + ".png"))
    got = None if img is None else camps.observe(camps.maps(img), 20, 20)
    check("observe %s" % name, got == want, "got %s want %s" % (got, want))


# 2) 자리 맞추기 -------------------------------------------------------------
def max_dist(fit, ref):
    tr, rt = camps.CampTracker(), camps.CampTracker()
    tr.fit, rt.fit = fit, ref
    return max(((tr.where(k)[0] - rt.where(k)[0]) ** 2 + (tr.where(k)[1] - rt.where(k)[1]) ** 2) ** 0.5
               for k in tr.camps)


base = camps.CampTracker().base
for kind, ref in (("pov", (1.005, 0.0, 0.5, 0)), ("spec", (1.06, 2.5, 2.5, 0))):
    # ref: 영상 전체(분 단위)로 맞춘 값. 두 장만으로도 1.5px 안에 와야 한다.
    cons = [camps.maps(cv2.imread(os.path.join(DATA, "full_%s_%d.png" % (kind, g))))[0] for g in (60, 64)]
    fit = camps.fit_offset(cons, base)
    d = max_dist(fit, ref)
    check("fit %s within 1.5px" % kind, d <= 1.5 and fit[3] >= 240, "fit %s, max %.2fpx" % (fit[:3], d))


# 미니맵 상자를 다시 찾다 354 -> 366px 로 잡혀도(12-07 실측) 화면 위 캠프 자리는 같아야 한다
tr = camps.CampTracker()
tr.fit = (1.005, 0.0, 0.5, 600.0)
old, new = (1556, 716, 354, 354), (1544, 704, 366, 366)
before = {k: (old[0] + (tr.where(k)[0] + 0.5) / camps.REF * old[2], old[1] + (tr.where(k)[1] + 0.5) / camps.REF * old[3])
          for k in tr.camps}
tr.rebox(old, new)
after = {k: (new[0] + (tr.where(k)[0] + 0.5) / camps.REF * new[2], new[1] + (tr.where(k)[1] + 0.5) / camps.REF * new[3])
         for k in tr.camps}
d = max(abs(before[k][0] - after[k][0]) + abs(before[k][1] - after[k][1]) for k in tr.camps)
check("rebox keeps camp spots on screen", d < 0.01, "%.4f px" % d)


# 3) 관측 순서 -----------------------------------------------------------------
OBS = {"A": "alive", ".": "empty", "T": "text", "b": "busy"}


def run(key, seq, t0, camp=None):
    cfg = camps.load()
    info = cfg["camps"][key]
    c = camp or camps.Camp(key, info, camps.respawn_s(cfg, info["kind"]))
    for i, ch in enumerate(seq):
        c.step(OBS[ch], t0 + i * 0.25)
    return c


R_SMALL, R_BUFF = 135, 300
c = run("b_wolves", "A" * 20 + "T" * 60, 200.0)
check("visible clear then '2m+': clear = text onset", c.down_at == 205.0, c.down_at)
check("left = respawn - elapsed", abs(c.left(215.0) - (R_SMALL - 10.0)) < 1e-6, c.left(215.0))

c = run("b_wolves", "A" * 20 + "b" * 40 + "." * 60, 200.0)
la, fe = 204.75, 215.0          # 마지막 산 모습, 처음 빈 모습
check("covered clear: between last alive and first empty",
      abs(c.down_at - (la + camps.GAP_WEIGHT * (fe - la))) < 1e-6, c.down_at)

c = run("b_wolves", "A" * 20 + "." * 8 + "A" * 20, 200.0)
check("2 s blip is not a clear", c.down_at is None and not c.unknown)

c = run("b_red", "A" * 20 + "b" * 20 + "." * 60, 200.0)
check("buff respawn 300", c.down_at is not None and abs(c.left(c.down_at) - R_BUFF) < 1e-6, c.down_at)

c = run("b_wolves", "A" * 20 + "T" * 60, 200.0)
c = run("b_wolves", "T" * 20 + "A" + "T" * 20, 220.0, c)
check("one alive frame does not cancel", c.down_at == 205.0)
c = run("b_wolves", "T" * 4 + "A" * 4 + "T" * 4, 240.0, c)
check("alive right after game text needs 2 s", c.down_at == 205.0)
c = run("b_wolves", "A" * 12, 250.0, c)
check("alive for 3 s cancels the timer", c.down_at is None)

c = run("b_wolves", "A" * 40 + "." * 60, 200.0)
check("icon gone with nobody there (fog) -> unknown", c.down_at is None and c.unknown)

c = run("b_wolves", "A" * 20 + "b" * 200 + "." * 60, 200.0)
check("covered for 50 s -> unknown", c.down_at is None and c.unknown)

c = run("b_wolves", "A" * 20 + "T" * 60, 200.0)
c = run("b_wolves", "b" * 8, 205.0 + R_SMALL + 11, c)
check("timer drops 10 s after respawn even if unseen", c.down_at is None and c.last_alive == 205.0 + R_SMALL)

# 실제 영상(kTjeaOE8Tu8 관전, 2:40~3:25): 늑대를 챔피언이 덮고 잡았다. 게임 자체 타이머로 본 처치 = 188.25초.
REAL = ("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAbbbbbbbAAAAAAAAAAAAbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        "bbbbbTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTbTTTTTTbTTbbTTTTTTT")
c = run("b_wolves", REAL, 160.0)
check("real covered clear within 4 s of the game's own timer", c.down_at is not None and abs(c.down_at - 188.25) <= 4.0,
      c.down_at)

# 4) 첫 생성·글자 -------------------------------------------------------------
tr = camps.CampTracker()
m = {x["key"]: x for x in tr.marks(30.0)}
check("before 0:55 every camp counts down", len(m) == 14 and m["b_blue"]["text"] == "0:25" and m["b_gromp"]["text"] == "0:37"
      and m["s_top"]["text"] == "2:25", sorted((k, v["text"]) for k, v in m.items())[:3])
m = {x["key"]: x for x in tr.marks(120.0)}
check("after first spawn only scuttles count down", sorted(m) == ["s_bot", "s_top"], sorted(m))
check("mmss rounds up like the game", (camps.mmss(0.2), camps.mmss(120), camps.mmss(59.01)) == ("0:01", "2:00", "1:00"))
check("respawn values", camps.respawn_s(tr.cfg, "small") == 135 and camps.respawn_s(tr.cfg, "buff") == 300)

# 5) 연결: 화면 읽기 -> 곳곳 표시 층 ------------------------------------------------
import time  # noqa: E402

import hudlayer  # noqa: E402
import screenfeed  # noqa: E402


class FakeMinimap:
    last_mm = cv2.imread(os.path.join(DATA, "full_spec_60.png"))
    box = (1103, 543, 167, 167)


feed = screenfeed.ScreenFeed()
data = {}
feed._push_camps(data, FakeMinimap, time.monotonic(), True)
check("no game clock -> no camp marks", "camps" not in data)
feed.set_clock(40.0)
feed._push_camps(data, FakeMinimap, time.monotonic(), True)
marks = hudlayer.camp_marks(data)
check("feed -> hudlayer camp marks", len(marks) == 14 and all(0 < m["pos"][0] < 1 and 0 < m["pos"][1] < 1 for m in marks)
      and {m["key"]: m["text"] for m in marks}["b_red"] == "0:15", marks[:2])
feed.set_clock(10.0)                    # 시각이 거꾸로 감 = 새 판
feed._push_camps(data, FakeMinimap, time.monotonic(), False)
check("new game resets the tracker", {m["key"]: m["text"] for m in data["camps"]}["b_red"] == "0:45")

print("\n%d failed" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
