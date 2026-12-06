"""이길 확률(winprob) 시험. CI 에서 돈다.

1) 같은 순간을 라이브 API(2999) 모양으로 바꿔 넣었을 때 학습용 타임라인과 특징이 똑같아야 한다.
   (협곡 건물 이름은 'Turret_TChaos_…'·'Inhib_TOrder_…' 다. 칼바람식 T1/T2 만 보던 판은 포탑을 하나도 못 셌다.)
2) 한쪽 팀이 다 안 보이면(연습 자료 2:5) 확률을 내지 않는다.
3) 모델: 우리 팀이 더 잡으면 확률이 오르고, 두 팀 확률 합은 1, 바론은 잡으면 +·뺏기면 −.
쓰기: python tests/check_winprob.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import winprob  # noqa: E402

fails = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


# 아이템 값은 두 쪽에 같은 함수를 쓰는지만 보면 된다(cache/ 는 저장소에 없어 CI 에서 못 읽음). 가짜 값으로 충분하다.
VIRT = {}


def cost(i):
    return VIRT.get(i, (int(i or 0) * 7) % 3001)


LANE = {"TOP_LANE": "L2", "MID_LANE": "L1", "BOT_LANE": "L0"}
DRAG = {"ELDER_DRAGON": "Elder", "FIRE_DRAGON": "Fire"}
MON = {"BARON_NASHOR": "BaronKill", "RIFTHERALD": "HeraldKill", "HORDE": "HordeKill", "ATAKHAN": "AtakhanKill"}


def as_live(g, tg, t):
    """타임라인 경기 g 의 t 초 순간을 라이브 API allgamedata 모양으로 만든다."""
    name = lambda pid: "P%d#KR1" % pid
    fr = tg._frame(t)
    val = {}
    for te, pid, v in tg.inv_steps:
        if te <= t:
            val[pid] = v
    k = {p: 0 for p in range(1, 11)}
    d = {p: 0 for p in range(1, 11)}
    dead = set()
    lv = {int(p): x[0] for p, x in fr["p"].items()}
    for te, victim, killer in tg.deaths:
        if te <= t:
            d[victim] += 1
            if killer:
                k[killer] += 1
            dead.discard(victim)
            if t - te < winprob._respawn(lv.get(victim, 1), te):
                dead.add(victim)
    players = []
    for pid in range(1, 11):
        level, cs, _ = fr["p"][str(pid)]
        players.append({"riotId": name(pid), "team": "ORDER" if pid <= 5 else "CHAOS", "level": level,
                        "isDead": pid in dead,
                        "scores": {"kills": k[pid], "deaths": d[pid], "creepScore": cs // 10 * 10},
                        "items": [{"itemID": 900000 + pid, "count": 1}]})
        VIRT[900000 + pid] = val.get(pid, 0)
    ev = []
    for e in g["events"]:
        if e["t"] > t:
            continue
        if e["ty"] == "BUILDING_KILL":
            own = "TOrder" if e["teamId"] == 100 else "TChaos"
            if e["buildingType"] == "TOWER_BUILDING":
                ev.append({"EventName": "TurretKilled", "EventTime": e["t"], "KillerName": "Minion_T100",
                           "TurretKilled": "Turret_%s_%s_P3_123" % (own, LANE.get(e.get("laneType"), "L1"))})
            else:
                ev.append({"EventName": "InhibKilled", "EventTime": e["t"], "KillerName": "Minion_T200",
                           "InhibKilled": "Inhib_%s_L1_P1_456" % own})
        elif e["ty"] == "ELITE_MONSTER_KILL":
            killer = name(1 if e["killerTeamId"] == 100 else 6)
            if e["monsterType"] == "DRAGON":
                ev.append({"EventName": "DragonKill", "EventTime": e["t"], "KillerName": killer,
                           "DragonType": DRAG.get(e.get("monsterSubType"), "Earth")})
            elif e["monsterType"] in MON:
                ev.append({"EventName": MON[e["monsterType"]], "EventTime": e["t"], "KillerName": killer})
    return {"gameData": {"gameTime": t}, "allPlayers": players, "events": {"Events": ev}}


g = json.loads(open(os.path.join(HERE, "tests", "data", "winprob_game.jsonl")).readline())
tg = winprob.TimelineGame(g, cost)
bad = []
for t in range(120, int(g["dur"]) - 5, 60):
    a, b = tg.at(float(t)), winprob.features_from_live(as_live(g, tg, float(t)), cost)
    diff = {k: (a[k], b[k]) for k in a if abs(a[k] - b[k]) > 1e-9}
    if diff:
        bad.append((t, diff))
print("   비교한 순간 %d, 어긋남 %d %s" % (len(range(120, int(g["dur"]) - 5, 60)), len(bad), bad[:2]))
check("라이브 특징 = 타임라인 특징", not bad)
last = tg.at(g["dur"] - 6)
check("이 경기에서 포탑을 셈", sum(1 for e in g["events"] if e["ty"] == "BUILDING_KILL") == 0 or last["towers"] != 0)

# --record 기록기는 매 분(정각+3초 안) 한 줄씩, 라이브 특징 그대로 남긴다(나중에 실제 경기 타임라인과 대조)
import tempfile  # noqa: E402
import minimaprec  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    rec = minimaprec.MinimapRecorder(tmp, item_cost=cost)
    for t in (100.0, 120.5, 121.0, 150.0, 180.2):
        rec.note_api(as_live(g, tg, t), t)
    lines = [json.loads(x) for x in open(os.path.join(rec.dir, "wp.jsonl"))] if rec.dir else []
    check("기록기: 2·3분 두 줄", [round(x["t"]) for x in lines] == [120, 180] and rec.last_error is None)
    check("기록기 특징 = 타임라인", bool(lines) and all(
        abs(x["f"][k] - tg.at(x["t"])[k]) < 1e-9 for x in lines for k in x["f"]))

fx = json.load(open(os.path.join(HERE, "fixtures", "ingame_allgamedata.json"), encoding="utf-8"))
check("한 팀이 덜 보이면 확률 없음", winprob.features_from_live(fx, cost) is None)

try:
    m = winprob.WinProb()
except (OSError, ValueError) as exc:
    m = None
    check("모델 파일 읽기: %s" % exc, False)
if m:
    f = tg.at(25 * 60.0)
    po, pc = m.p(f, "ORDER"), m.p(f, "CHAOS")
    check("두 팀 확률 합 1", abs(po + pc - 1) < 1e-9)
    more = dict(f, dragons=f["dragons"] + 2, towers=f["towers"] + 2, kills=f["kills"] + 5)
    check("ORDER 가 더 잡으면 ORDER 확률 오름", m.p(more, "ORDER") > po)
    sw = dict((k, (u, d)) for k, u, d in m.what_if(f, "CHAOS", ["baron", "dragon", "nope"]))
    print("   25분 CHAOS 기준 바론·드래곤:", {k: (round(u, 3), round(d, 3)) for k, (u, d) in sw.items()})
    check("바론: 잡으면 + 뺏기면 −", sw["baron"][0] > 0 > sw["baron"][1])
    check("모르는 목표물은 뺌", "nope" not in sw)

print("PASS" if not fails else "FAIL %d" % len(fails))
sys.exit(1 if fails else 0)
