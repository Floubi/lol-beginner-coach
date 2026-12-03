"""미니맵 정답 기록기(minimaprec) + 채점기(mmgrade) 전체 흐름 시험.

check_minimap_feed.py 와 같은 녹화 영상(게임 A 0~45초)을 화면 대신 흘리고, 공식 API 게임 시계를 6배로 돌려
영상 5·15·25·35초가 게임 1·2·3·4분 정각이 되게 한다. 그 네 장면에는 12-03 손 라벨(truth_game_a.json)이 있다.
손 라벨 위치를 알려진 식으로 '맵 단위'로 바꿔 가짜 타임라인을 만들고, 채점기가
1) 그 식을 되찾는지 2) 아군을 찾는지 3) 상대를 엉뚱한 데서 봤다고 하지 않는지 본다.
쓰기: python tests/check_minimap_record.py   (CommunityDragon 아이콘을 받으므로 인터넷 필요)
"""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))

import buildlogic  # noqa: E402
import check_minimap_feed as feedtest  # noqa: E402
import ddragon  # noqa: E402
import minimaprec  # noqa: E402
import mmgrade  # noqa: E402
import screenfeed  # noqa: E402
import viewmodel  # noqa: E402

TRUTH = os.environ.get("MM_TRUTH", "/home/ubuntu/projects/lol-coach/minimap-20261203/truth_game_a.json")
SPEED, START = 6.0, 30.0          # 게임 시계 = 30 + 6 * 영상 초 -> 영상 5·15·25·35초 = 1·2·3·4분
AX, BX, AY, BY = 1 / 14000, 0.02, -1 / 14200, 0.99     # 가짜 타임라인 좌표 -> 미니맵 비율 (채점기가 되찾아야 함)


class ClockLive:
    def __init__(self, data):
        self.data = data
        self.t0 = time.monotonic()

    def fetch(self):
        gt = START + SPEED * (time.monotonic() - self.t0)
        self.data["gameData"]["gameTime"] = gt
        return self.data


def fake_timeline(truth, players):
    order = [p["rawChampionName"].split("_")[-1] for p in players]
    frames = [{"timestamp": 50, "participantFrames": {}, "events": []}]
    for k, sec in enumerate(("5.0", "15.0", "25.0", "35.0"), start=1):
        lab = truth[sec]
        pf = {}
        for pid, c in enumerate(order, start=1):
            if c in lab.get("ignore", []):
                continue
            if c in lab:
                u, v = lab[c]
            elif players[pid - 1]["team"] == "CHAOS":
                u, v = 0.5, 0.5          # 안개 속 상대: 미니맵 가운데에 있다고 둔다. 본다고 하면 엉뚱(유령)
            else:
                continue                  # 이 방송 화면에서 안 보인 아군은 채점에서 뺀다
            pf[str(pid)] = {"position": {"x": (u - BX) / AX, "y": (v - BY) / AY}}
        ev = [{"type": "CHAMPION_KILL", "timestamp": 100000 + 2000, "victimId": 99}] if k == 2 else []
        frames.append({"timestamp": k * 60000 + 50, "participantFrames": pf, "events": ev})
    return {"info": {"frames": frames}}, {pid: c for pid, c in enumerate(order, start=1)}


def main():
    import hud.live
    hud.live.ScreenSource = feedtest.VideoSource
    dd = ddragon.DataDragon(os.path.join(HERE, "cache"), offline=True)
    builds = buildlogic.load_builds(os.path.join(HERE, "builds"))
    threats = buildlogic.load_threats(os.path.join(HERE, "champion_threats.json"))
    data = feedtest.fake_api(dd)
    data["events"] = {"Events": [{"EventName": "ChampionKill", "EventTime": 100.0, "VictimName": "x"}]}
    rec_root = tempfile.mkdtemp(prefix="mmrec-")
    cache = tempfile.mkdtemp(prefix="mmicons-")
    feed = screenfeed.ScreenFeed(icon_cache=cache)
    feed.recorder = minimaprec.MinimapRecorder(rec_root)
    feed.start()
    live = ClockLive(data)
    while time.monotonic() - live.t0 < 37.0:
        viewmodel.resolve_view(dd, builds, threats, live, cs=None, feed=feed)
        time.sleep(0.1)
    feed.stop()
    feed._thread.join(2)
    rec = feed.recorder
    print("저장", rec.saved, "장, 오류", rec.last_error, "| 미니맵 오류", feed.minimap_error)
    meta, frames, events = mmgrade.load_record(rec.dir)
    print("meta my_team", meta["my_team"], "| 분", [f["minute"] for f in frames],
          "| 시각", [f["game_time"] for f in frames])
    truth = json.load(open(TRUTH, encoding="utf-8"))
    tl, champ_of = fake_timeline(truth, data["allPlayers"])
    team_of = {c: p["team"] for c, p in zip(champ_of.values(), data["allPlayers"])}
    res = mmgrade.grade(meta, frames, events, {"timeline": tl, "champ_of": champ_of, "team_of": team_of},
                        mapping=(AX, BX, AY, BY))
    print(mmgrade.summary(res))
    for r in res["prior"]["detail"]:
        if r["dist"] is None or r["dist"] >= mmgrade.HIT:
            print("   %d분 %-9s %s 정답(%.2f,%.2f) 읽음 %s" % (r["minute"], r["champ"], r["team"], r["u"], r["v"], r["read"]))
    shutil.rmtree(rec_root, ignore_errors=True)
    shutil.rmtree(cache, ignore_errors=True)

    fails = []
    if [f["minute"] for f in frames] != [1, 2, 3, 4]:
        fails.append("1~4분 네 장을 저장하지 못함")
    if res["offset_s"] != 2.0:
        fails.append("시계 차이 %.2f (2.0 이어야)" % res["offset_s"])
    f = res["mapping"]
    # 맞춘 식과 참 식이 미니맵 안쪽(0.1~0.9)에서 얼마나 어긋나나. 손 라벨이 소수 둘째 자리라 0.03 까지 허용.
    worst = None
    if f:
        xs = [(u - BX) / AX for u in (0.1, 0.9)]
        ys = [(v - BY) / AY for v in (0.1, 0.9)]
        worst = max([abs(f[0] * x + f[1] - (AX * x + BX)) for x in xs] + [abs(f[2] * y + f[3] - (AY * y + BY)) for y in ys])
        print("맞춘 좌표식 최대 어긋남 %.3f" % worst)
    if worst is None or worst > 0.03:
        fails.append("좌표식을 못 되찾음 %s" % (f,))
    a, e = res["prior"]["ally"], res["prior"]["enemy"]
    if a["found"] < 0.8 * a["n"] or a["wrong"] > 1:
        fails.append("아군 찾음 %d/%d 엉뚱 %d" % (a["found"], a["n"], a["wrong"]))
    if e["said"] == 0 or e["right"] < e["said"] - 1:
        fails.append("상대 맞음 %d/%d" % (e["right"], e["said"]))
    for x in fails:
        print("FAIL", x)
    print("PASS" if not fails else "FAIL %d" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
