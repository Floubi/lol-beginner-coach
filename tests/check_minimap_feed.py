"""오버레이 전체 흐름 시험(Qt 없이): 공식 API 명단 -> ScreenFeed 미니맵 -> viewmodel 상대 줄 '마지막으로 본 곳'.

화면 대신 녹화 영상(720p, 게임 A 0~45초)을 실제 시간 빠르기로 흘려 넣는다. API 자료는 fixture 에
게임 A 10명(점수판에서 확인한 명단)을 넣어 만든다. 아이콘은 CommunityDragon 에서 실제로 받는다.

통과 조건(12-03 lol-hud tests/check_minimap_live.py 의 t=45 요약과 같은 판단):
- 상대 5명 중 4명 이상에 '마지막으로 본 곳' 글이 붙는다
- 야스오·시비르·유미는 끝에서 '미니맵에 보임' 또는 3초 안에 봄(실제 시간으로 흘려 1초쯤 어긋날 수 있음)
- 오버레이가 HUD 를 못 읽어도(방송 화면이라 HUD 맞추기가 실패할 수 있음) 미니맵은 돈다
쓰기: python tests/check_minimap_feed.py [영상] [초]
"""
import copy
import json
import os
import sys
import tempfile
import time

import cv2

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import buildlogic  # noqa: E402
import ddragon  # noqa: E402
import screenfeed  # noqa: E402
import viewmodel  # noqa: E402

VIDEO = sys.argv[1] if len(sys.argv) > 1 else "/home/ubuntu/lol-hud-20261128/clips/1RB2cfxwURM_200.mkv"
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 45.0
ORDER = ["Akali", "Hecarim", "Lissandra", "Zeri", "Camille"]       # 헤카림이 본인
CHAOS = ["Sett", "Sylas", "Yasuo", "Sivir", "Yuumi"]


class VideoSource:
    """mss 화면 대신: 시작 뒤 흐른 실제 시간에 해당하는 영상 장면을 준다."""

    def __init__(self, monitor=1):
        self.cap = cv2.VideoCapture(VIDEO)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.t0 = time.monotonic()
        self.idx = -1
        self.frame = None

    def grab(self):
        want = int((time.monotonic() - self.t0) * self.fps)
        while self.idx < want:
            ok, fr = self.cap.read()
            if not ok:
                break
            self.idx += 1
            self.frame = fr
        return self.frame


def fake_api(dd):
    base = json.load(open(os.path.join(HERE, "fixtures", "ingame_allgamedata.json"), encoding="utf-8"))
    tmpl = base["allPlayers"][0]
    players = []
    for team, names in (("ORDER", ORDER), ("CHAOS", CHAOS)):
        for n in names:
            p = copy.deepcopy(tmpl)
            p.update({"championName": dd.champion_name(n), "rawChampionName": "game_character_displayname_" + n,
                      "team": team, "skinID": 0, "riotId": "%s#KR1" % n, "summonerName": "%s#KR1" % n})
            players.append(p)
    base["allPlayers"] = players
    base["activePlayer"]["riotId"] = base["activePlayer"]["summonerName"] = "Hecarim#KR1"
    return base


class Live:
    def __init__(self, data):
        self.data = data

    def fetch(self):
        return self.data


def main():
    import hud.live
    hud.live.ScreenSource = VideoSource          # 화면 찍기만 영상으로 바꾼다
    dd = ddragon.DataDragon(os.path.join(HERE, "cache"), offline=True)
    builds = buildlogic.load_builds(os.path.join(HERE, "builds"))
    threats = buildlogic.load_threats(os.path.join(HERE, "champion_threats.json"))
    data = fake_api(dd)
    cache = tempfile.mkdtemp(prefix="mmicons-")
    feed = screenfeed.ScreenFeed(icon_cache=cache).start()
    t0 = time.monotonic()
    view = None
    while time.monotonic() - t0 < SECONDS:
        kind, view = viewmodel.resolve_view(dd, builds, threats, Live(data), cs=None, feed=feed)
        assert kind == "ingame"
        time.sleep(1.0)
    feed.stop()
    feed._thread.join(2)           # 배경 스레드가 C 호출 중에 끝나면 FATAL 경고가 난다
    print("HUD:", feed.available, feed.last_error, "| 미니맵 오류:", feed.minimap_error,
          "| 미니맵 상자:", feed._mm.box if feed._mm else None)
    for e in view["enemies"]:
        print("  %-8s %s" % (e["champion_id"], e.get("where")))
    got = {e["champion_id"]: e for e in view["enemies"]}
    n_where = sum(1 for e in view["enemies"] if e.get("where") and "못 봄" not in e["where"])
    now = [c for c in ("Yasuo", "Sivir", "Yuumi") if got[c].get("where_now") or
           any(got[c].get("where", "").startswith("%d초 전" % k) for k in (0, 1, 2, 3))]
    ok = n_where >= 4 and len(now) == 3 and feed.minimap_error is None
    print("위치 붙은 상대 %d/5, 끝에 보이는 %s" % (n_where, now))
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
