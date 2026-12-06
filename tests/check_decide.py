"""'지금 할 일' 코치(decide.py) 시험. 서버·Windows CI 둘 다에서 돈다.

1) 순간 표: 5대5 연습 자료(tests/data/decide_base.json, 미리보기와 같은 판)를 조금씩 바꿔 순간마다 ★가 맞는지
2) 모든 카드: 갈래 2~3개, ★ 하나, 이유 한 줄, 이길 확률·'14분 포탑 방패' 같은 말 없음
3) 잡음 막기: 2번 확인, 최소 8초·최대 20초, 끝나고 2초 뒤 닫기, 다시 뜨기 대기, 우선순위·밀린 카드 버리기,
   ★ 바꾸기 제한, 싸움 중 새 카드 금지, 한 번만 뜨는 사건, 1:30 전, 게임 시각 멈춤
4) (PyQt5 가 있으면) 카드 그리기: 1080p·720p 에서 화면 안, 초상화·미니맵과 안 겹침, 글자가 판 안에 들어감
cv2 는 안 쓴다. 데이터 드래곤 대신 작은 가짜 아이템 표를 쓴다(CI 엔 cache/ 가 없다).
쓰기: python tests/check_decide.py
"""
import copy
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import decide  # noqa: E402

fails = []
count = {"pass": 0}


def check(name, ok, got=None):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or got is None else "  got=%r" % (got,)))
    if ok:
        count["pass"] += 1
    else:
        fails.append(name)


class FakeDD:
    """decide 가 묻는 것만. 값은 데이터 드래곤(cache) 의 실제 값을 옮겼다."""
    COST = {2055: 75, 2065: 2200, 3006: 1100, 3009: 1000, 3020: 1100, 3031: 3500, 3047: 1200, 3072: 3400,
            3076: 800, 3089: 3500, 3118: 2700, 3123: 800, 3133: 1050, 3190: 2200, 3340: 0, 3363: 0, 3364: 0,
            4645: 3200, 6333: 3300, 6631: 3300, 6692: 2900}
    NAME = {4645: "그림자불꽃", 3089: "라바돈의 죽음모자", 6333: "죽음의 무도", 3031: "무한의 대검"}

    def item_cost(self, iid):
        return self.COST.get(int(iid), 0)

    def item_name(self, iid):
        return self.NAME.get(int(iid), "아이템%d" % int(iid))

    def champion_id_from_player(self, p):
        return p.get("championName")


DD = FakeDD()
BASE = json.load(open(os.path.join(HERE, "tests", "data", "decide_base.json"), encoding="utf-8"))
NAMES = [p["riotIdGameName"] for p in BASE["allPlayers"]]


def game(t=600.0, me="초보아리", hp=1.0):
    """깨끗한 판: 모두 살아 있음, 사건 없음, 체력 hp."""
    d = copy.deepcopy(BASE)
    d["gameData"]["gameTime"] = t
    for p in d["allPlayers"]:
        p["isDead"], p["respawnTimer"] = False, 0.0
    # 같은 자리끼리 아이템을 똑같이(팀·라인 아이템 골드 차 0): 시험마다 차이를 직접 만든다
    order = {p["position"]: p for p in d["allPlayers"] if p["team"] == "ORDER"}
    for p in d["allPlayers"]:
        if p["team"] == "CHAOS":
            p["items"] = copy.deepcopy(order[p["position"]]["items"])
    d["events"] = {"Events": [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.03}]}
    p = P(d, me)
    d["activePlayer"].update(riotId=p["riotId"], summonerName=p["summonerName"], level=p["level"],
                             championStats={"currentHealth": 1000 * hp, "maxHealth": 1000.0})
    return d


def P(d, name):
    return next(p for p in d["allPlayers"] if p["riotIdGameName"] == name)


def dead(d, name, sec):
    p = P(d, name)
    p["isDead"], p["respawnTimer"] = True, float(sec)


def event(d, name, t, **kw):
    ev = d["events"]["Events"]
    ev.append(dict({"EventID": len(ev), "EventName": name, "EventTime": float(t)}, **kw))


def level(d, name, lv):
    P(d, name)["level"] = lv
    if d["activePlayer"]["riotId"] == P(d, name)["riotId"]:
        d["activePlayer"]["level"] = lv


def give(d, name, iid):
    P(d, name)["items"].append({"itemID": iid, "count": 1, "slot": 6})


def mm(d, where, visible=False):
    """미니맵 snap. where = {챔피언 id: (x, y, ago)}. 없는 챔피언은 '못 봄'."""
    out = []
    for p in d["allPlayers"]:
        if p["team"] == "CHAOS":
            c = p["championName"]
            if c in where:
                x, y, ago = where[c]
                out.append({"champ": c, "visible": visible or ago == 0, "ago": ago, "x": x, "y": y})
            else:
                out.append({"champ": c, "visible": False, "ago": None, "x": None, "y": None})
    return {"minimap_enemies": out, "age_s": 0.3}


BUY = {"next_item": {"id": 3089, "name": "라바돈의 죽음모자", "cost": 3500, "left": 1100, "short": 0, "part": None}}


def moment_card(d, moment, view=None, snap=None, prev=None):
    F = decide.facts(DD, d, view, snap)
    Pf = decide.facts(DD, prev, view, snap) if prev is not None else None
    for c in decide.evaluate(F, Pf):
        if c["moment"] == moment:
            return c
    return None


ALL_CARDS = []


def expect(name, d, moment, star, view=None, snap=None, prev=None, has=None):
    c = moment_card(d, moment, view, snap, prev)
    if star is None:
        check(name + " -> 안 뜸", c is None, c and (c["star"], c["reason"]))
        return c
    ok = c is not None and c["star"] == star and (has is None or has in c["reason"])
    check("%s -> %s ★%s%s" % (name, moment, star, "" if has is None else " '%s'" % has), ok,
          c and (c["star"], c["reason"], [(o["key"], decide.total(o)) for o in c["options"]]))
    if c:
        ALL_CARDS.append((name, c))
    return c


# ── 1) 순간 표 ───────────────────────────────────────────────────────────
def table():
    # M1 귀환
    expect("M1 체력 25%", game(600, hp=0.25), "M1", "A", has="25%")
    expect("M1 골드만 찼음", game(600, hp=0.9), "M1", "B", view=BUY, has="라바돈")
    d = game(620, hp=0.33)
    event(d, "DragonKill", 400, DragonType="Fire", KillerName="아군정글#KR1")   # 다음 용 700 = 80초 뒤
    expect("M1 용 80초 뒤", d, "M1", "A", has="80초")
    expect("M1 정글은 안 뜸", game(600, me="아군정글", hp=0.2), "M1", None)
    expect("M1 3분 전 안 뜸", game(170, hp=0.2), "M1", None)
    expect("M1 체력·골드 넉넉하면 안 뜸", game(600, hp=0.8), "M1", None)

    # M2 부활 직전
    d = game(1000)
    dead(d, "초보아리", 8)
    event(d, "DragonKill", 700, DragonType="Fire", KillerName="아군정글#KR1")   # 다음 용 1000 = 지금 나와 있음
    event(d, "BaronKill", 900, KillerName="아군정글#KR1")                       # 바론 1260
    expect("M2 용 나와 있고 숫자 같음", d, "M2", "B", has="합류")
    d = game(800)
    dead(d, "초보아리", 8)
    event(d, "DragonKill", 600, DragonType="Fire", KillerName="아군정글#KR1")   # 다음 용 900
    event(d, "HeraldKill", 790, KillerName="아군정글#KR1")
    event(d, "HordeKill", 700, KillerName="아군정글#KR1")
    event(d, "HordeKill", 700, KillerName="아군정글#KR1")
    event(d, "HordeKill", 700, KillerName="아군정글#KR1")
    expect("M2 급한 목표물 없음", d, "M2", "A")
    d2 = copy.deepcopy(d)
    event(d2, "InhibKilled", 780, InhibKilled="Barracks_T1_C1", KillerName="상대미드#KR1")
    expect("M2 우리 억제기 깨짐", d2, "M2", "C", has="슈퍼 미니언")
    expect("M2 부활 15초면 안 뜸", (lambda g: (dead(g, "초보아리", 15), g)[1])(game(800)), "M2", None)

    # M3 맞라이너 없음
    d = game(470)                      # 용은 400에 잡힘(다음 700), 유충 480
    event(d, "DragonKill", 400, DragonType="Fire", KillerName="아군정글#KR1")
    dead(d, "상대미드", 25)
    expect("M3 기본", d, "M3", "A", has="25초")
    d["activePlayer"]["championStats"]["currentHealth"] = 400
    expect("M3 체력 40%·골드 있음", d, "M3", "B", view=BUY)
    d["activePlayer"]["championStats"]["currentHealth"] = 1000
    dead(d, "아군정글", 30)
    expect("M3 우리 정글 죽으면 목표물 갈래 아님", d, "M3", "A")
    d = game(500)
    dead(d, "상대미드", 25)
    event(d, "DragonKill", 190, DragonType="Fire", KillerName="상대정글#KR1")   # 다음 용 490 = 나와 있음
    expect("M3 용 나와 있음(미드)", d, "M3", "C", has="드래곤")
    d = game(500)
    dead(d, "상대미드", 10)
    expect("M3 부활 10초면 안 뜸", d, "M3", None)

    # M4 상대 정글 안 보임
    d = game(400)
    expect("M4 미니맵 없으면 안 뜸", d, "M4", None)
    expect("M4 우리 정글 30초 전", d, "M4", "B", snap=mm(d, {"Graves": (0.26, 0.47, 30)}), has="30초 전")
    expect("M4 반대쪽 25초 전", d, "M4", "A", snap=mm(d, {"Graves": (0.85, 0.62, 25)}), has="반대쪽")
    expect("M4 못 봄·제어 와드 있음", d, "M4", "C", snap=mm(d, {}), has="와드")     # 아리는 제어 와드를 들고 있다
    dn = copy.deepcopy(d)
    P(dn, "초보아리")["items"] = [i for i in P(dn, "초보아리")["items"] if i["itemID"] != 2055]
    expect("M4 못 봄·와드 없음", dn, "M4", "B", snap=mm(dn, {}), has="모를 땐")
    expect("M4 지금 보이면 안 뜸", d, "M4", None, snap=mm(d, {"Graves": (0.5, 0.3, 0)}))
    expect("M4 14분 뒤 안 뜸", game(900), "M4", None, snap=mm(d, {}))
    dt = game(400, me="아군탑")
    expect("M4 탑: 위쪽 정글 35초 전", dt, "M4", "B", snap=mm(dt, {"Graves": (0.48, 0.27, 35)}))
    expect("M4 탑: 아래쪽 정글 20초 넘게 전", dt, "M4", "A", snap=mm(dt, {"Graves": (0.75, 0.54, 22)}))

    # M7 목표물 곧 나옴
    d = game(260)
    expect("M7 용 40초 뒤 숫자 같음", d, "M7", "A")
    d = game(260)
    dead(d, "아군탑", 60)
    dead(d, "아군원딜", 60)
    expect("M7 용 40초 뒤 3대5", d, "M7", "C", has="3대5")
    d = game(260)
    give(d, "상대미드", 3089)          # 팀 아이템 3,500G 뒤짐 -> 빠짐
    expect("M7 팀 아이템 3500G 뒤짐", d, "M7", "C")
    d = game(260)
    give(d, "상대미드", 3006)
    give(d, "상대탑", 3006)            # 2,200G 뒤짐 -> 사이
    expect("M7 팀 아이템 2200G 뒤짐", d, "M7", "B")
    d = game(1150)
    for i, t in enumerate((310, 610, 850)):
        event(d, "DragonKill", t, DragonType="Fire", KillerName="상대정글#KR1")
    expect("M7 상대 용 3마리", d, "M7", "A", has="상대 영혼")       # 다음 용 1150 = 지금
    d = game(260)
    dead(d, "상대정글", 70)
    dead(d, "상대탑", 70)
    expect("M7 상대 2명 죽음", d, "M7", "A", has="죽어 있어")
    d = game(470)                      # 유충 10초 뒤, 용은 이미 잡힘
    event(d, "DragonKill", 400, DragonType="Fire", KillerName="아군정글#KR1")
    c = expect("M7 유충 10초 뒤", d, "M7", "A")
    check("M7 유충 카드 제목", c is not None and "유충" in c["title"], c and c["title"])
    d = game(500)                      # 용 50초 뒤, 유충 나와 있음
    event(d, "DragonKill", 250, DragonType="Fire", KillerName="아군정글#KR1")
    c = moment_card(d, "M7")
    check("M7 용·유충 둘 다 + swing 없음 -> 용 먼저", c is not None and "드래곤" in c["title"], c and c["title"])
    view = {"objectives": [{"key": "dragon", "name": "드래곤", "swing_up": 0.01, "swing_down": -0.01},
                           {"key": "grubs", "name": "유충", "swing_up": 0.04, "swing_down": -0.03}]}
    c = moment_card(d, "M7", view)
    check("M7 swing 이 더 큰 유충이 먼저", c is not None and "유충" in c["title"], c and c["title"])
    d = game(700)                       # 유충이 220초째 나와 있음, 숫자 같음
    event(d, "DragonKill", 600, DragonType="Fire", KillerName="아군정글#KR1")
    expect("M7 오래 나와 있던 목표물은 숫자 같으면 안 뜸", d, "M7", None)

    # M8 숫자 우위
    d = game(1300)
    dead(d, "상대탑", 45)
    dead(d, "상대원딜", 45)
    event(d, "DragonKill", 1100, DragonType="Fire", KillerName="아군정글#KR1")
    expect("M8 바론 나옴·45초", d, "M8", "A", has="바론")
    d = game(900)
    dead(d, "상대탑", 30)
    dead(d, "상대원딜", 30)
    event(d, "DragonKill", 500, DragonType="Fire", KillerName="아군정글#KR1")   # 용 800 나와 있음
    event(d, "HeraldKill", 899, KillerName="아군정글#KR1")
    expect("M8 용 나옴", d, "M8", "A", has="드래곤")
    d = game(860)
    dead(d, "상대탑", 30)
    dead(d, "상대원딜", 30)
    event(d, "DragonKill", 700, DragonType="Fire", KillerName="아군정글#KR1")
    event(d, "HordeKill", 600, KillerName="아군정글#KR1")
    event(d, "HordeKill", 600, KillerName="아군정글#KR1")
    event(d, "HordeKill", 600, KillerName="아군정글#KR1")
    expect("M8 나온 것 없음", d, "M8", "B", has="포탑")
    d["activePlayer"]["championStats"]["currentHealth"] = 200
    expect("M8 나온 것 없음·체력 20%", d, "M8", "C")
    d = game(860)
    dead(d, "상대탑", 15)
    dead(d, "상대원딜", 30)
    expect("M8 부활 20초 안이면 안 셈", d, "M8", None)

    # M9 숫자 열세
    d = game(1000)
    dead(d, "아군탑", 30)
    dead(d, "아군원딜", 30)
    c = expect("M9 3대5", d, "M9", "A", has="3대5")
    check("M9 싸움 갈래는 ★ 아님", c is not None and c["star"] != "C")
    snap = mm(d, {"Darius": (0.1, 0.2, 2), "Graves": (0.3, 0.3, 3), "Orianna": (0.4, 0.45, 1),
                  "Caitlyn": (0.2, 0.1, 4), "Lux": (0.35, 0.2, 5)})
    expect("M9 상대 모두 위쪽", d, "M9", "B", snap=snap, has="위")

    # M10 내 힘 오름
    prev = game(400, hp=0.9)
    level(prev, "초보아리", 5)
    level(prev, "상대미드", 5)
    d = copy.deepcopy(prev)
    d["gameData"]["gameTime"] = 401
    level(d, "초보아리", 6)
    expect("M10 먼저 6", d, "M10", "A", prev=prev, has="궁극기")
    expect("M10 이전 판 없으면 안 뜸", d, "M10", None)
    d2 = copy.deepcopy(d)
    d2["activePlayer"]["championStats"]["currentHealth"] = 500
    expect("M10 먼저 6·체력 50%", d2, "M10", "C", prev=prev)
    d3 = copy.deepcopy(d)
    dead(d3, "상대미드", 20)
    expect("M10 먼저 6·맞라이너 죽음", d3, "M10", "B", prev=prev)
    d4 = copy.deepcopy(prev)
    d4["gameData"]["gameTime"] = 401
    give(d4, "초보아리", 3089)
    expect("M10 라바돈 완성·앞섬", d4, "M10", "A", prev=prev, has="라바돈")
    c = moment_card(d4, "M10", prev=prev)
    check("M10 큰 아이템 카드는 한 번만(once 키)", c is not None and c["once"] == "M10:item:3089", c and c["once"])

    # M11 상대 힘 오름
    d = copy.deepcopy(prev)
    d["gameData"]["gameTime"] = 401
    level(d, "상대미드", 6)
    expect("M11 상대 먼저 6", d, "M11", "A", prev=prev, has="궁극기")
    expect("M11 상대 먼저 6·골드 있음", d, "M11", "B", view=BUY, prev=prev, has="라바돈")
    d = copy.deepcopy(prev)
    d["gameData"]["gameTime"] = 401
    give(d, "상대미드", 6333)
    expect("M11 상대 큰 아이템", d, "M11", "A", prev=prev, has="죽음의 무도")

    # M13 우리 기지 위험
    d = game(1500)
    event(d, "InhibKilled", 1480, InhibKilled="Barracks_T1_R1", KillerName="상대원딜#KR1")
    expect("M13 억제기 깨짐·숫자 같음", d, "M13", "A", has="슈퍼 미니언")
    d2 = copy.deepcopy(d)
    dead(d2, "상대탑", 30)
    dead(d2, "상대정글", 30)
    expect("M13 억제기 깨짐·5대3", d2, "M13", "B")
    d3 = copy.deepcopy(d)
    dead(d3, "상대탑", 30)
    expect("M13 억제기 깨짐·5대4", d3, "M13", "C")
    d = game(1500)
    snap = mm(d, {"Darius": (0.15, 0.75, 0), "Graves": (0.2, 0.8, 0), "Orianna": (0.25, 0.85, 0)})
    c = expect("M13 적 3명 우리 기지 쪽", d, "M13", "A", snap=snap, has="기지 쪽")
    check("M13 미니맵만으로 켜지면 2번 확인", c is not None and c["confirm"] == 2, c and c["confirm"])
    d = game(1500)
    event(d, "InhibKilled", 1300, InhibKilled="Barracks_T1_R1", KillerName="상대원딜#KR1")
    expect("M13 억제기 깨진 지 200초면 안 뜸", d, "M13", None)

    # M14 바론
    d = game(1230)
    event(d, "DragonKill", 1100, DragonType="Fire", KillerName="아군정글#KR1")
    expect("M14 막 나옴·상대 다섯 살아 있음", d, "M14", "C", has="다섯")
    d2 = copy.deepcopy(d)
    dead(d2, "상대정글", 30)
    expect("M14 상대 정글 죽음", d2, "M14", "A", has="강타")
    d3 = copy.deepcopy(d)
    give(d3, "초보아리", 3089)
    expect("M14 팀 아이템 앞섬", d3, "M14", "B", has="앞서")
    d4 = game(1500)
    event(d4, "DragonKill", 1400, DragonType="Fire", KillerName="아군정글#KR1")
    expect("M14 오래 나와 있고 기회 없음 -> 안 뜸", d4, "M14", None)
    d5 = copy.deepcopy(d4)
    dead(d5, "상대정글", 45)
    expect("M14 오래 나와 있어도 상대 정글 죽으면", d5, "M14", "A")

    # M15 장로
    d = game(1880)
    for t in (310, 610, 910, 1550):
        event(d, "DragonKill", t, DragonType="Fire", KillerName="아군정글#KR1")    # 영혼 -> 장로 1910
    event(d, "BaronKill", 1500, KillerName="아군정글#KR1")                          # 바론 1860 나와 있음
    expect("M15 장로 30초 뒤 숫자 같음", d, "M15", "A", has="장로")
    check("M15 장로일 땐 M7 이 안 뜸", moment_card(d, "M7") is None)
    d2 = copy.deepcopy(d)
    for n in ("아군탑", "아군정글", "아군원딜"):
        dead(d2, n, 70)
    expect("M15 2대5", d2, "M15", "B")
    snap = mm(d2, {"Darius": (0.7, 0.75, 1), "Graves": (0.65, 0.7, 2), "Orianna": (0.8, 0.85, 1),
                   "Caitlyn": (0.75, 0.8, 1), "Lux": (0.6, 0.72, 3)})
    expect("M15 2대5·상대 모두 아래·바론 나옴", d2, "M15", "C", snap=snap, has="바론")

    # 1:30 전 / 내가 안 보임
    check("1:30 전엔 후보 없음", decide.evaluate(decide.facts(DD, game(80, hp=0.1)), None) == [])
    d = game(600)
    d["activePlayer"]["riotId"] = d["activePlayer"]["summonerName"] = "없는사람#KR1"
    check("내가 안 보이면 facts None", decide.facts(DD, d) is None)


# ── 2) 모든 카드 모양 ─────────────────────────────────────────────────────
def shapes():
    bad = []
    for name, c in ALL_CARDS:
        keys = [o["key"] for o in c["options"]]
        problems = []
        if not 2 <= len(keys) <= 3:
            problems.append("갈래 %d개" % len(keys))
        if keys.count(c["star"]) != 1:
            problems.append("★ 없음")
        if not c["reason"] or len(c["reason"]) > 40:
            problems.append("이유 길이 %d" % len(c["reason"] or ""))
        for w in ("확률", "%p", "14분", "방패", "아타칸"):
            if w in c["reason"] or w in c["title"]:
                problems.append("금지어 " + w)
        if any(len(o["label"]) > 14 for o in c["options"]):
            problems.append("갈래 글 김")
        if len(c["title"]) > 16:
            problems.append("제목 김")
        if any(o.get("target_pos") is None for o in c["options"] if o["key"] == c["star"]):
            problems.append("★ 목표 자리 없음")
        if problems:
            bad.append((name, problems, c["title"], c["reason"]))
    check("모든 카드(%d장): 갈래 2~3·★ 하나·이유 40자 안·금지어 없음·★ 목표 자리" % len(ALL_CARDS), not bad, bad)


# ── 3) 잡음 막기 ─────────────────────────────────────────────────────────
def F(t, hp=1.0, events=0, fight=False):
    return decide.Facts(t=float(t), hp=hp, events=[{}] * events, fight=fight, me_dead=False)


def C(moment, star=None, scores=None, once=None, confirm=None):
    scores = scores or {"A": 3, "B": 0, "C": 0}
    opts = [decide.opt(k, "갈래 " + k, "safe", s={"rule": v}, why={"rule": "이유 " + k}) for k, v in scores.items()]
    c = decide.card(moment, "제목 " + moment, opts, once=once, confirm=confirm)
    c["star"] = star if star in scores else c["star"]
    return c


def run(coach, t, cands, **kw):
    out = coach.step(F(t, **kw), cands)
    return out


def noise():
    # 2번 확인(M1 은 상태 순간)
    co = decide.Coach()
    a = run(co, 600, [C("M1")])
    b = run(co, 601, [C("M1")])
    check("2번 확인: M1 첫 주기엔 안 뜸, 둘째에 뜸", a is None and b is not None and b["moment"] == "M1", (a, b))
    co = decide.Coach()
    check("사건 순간(M3)은 바로 뜸", run(co, 600, [C("M3")]) is not None)

    # 최소 8초: 3초 만에 조건이 끝나도 8초까지 남음, 끝나고 2초 지나고 8초 넘으면 닫힘
    co = decide.Coach()
    run(co, 600, [C("M3")])
    run(co, 603, [])
    s7 = run(co, 607, [])
    s8 = run(co, 608, [])
    check("최소 8초: 7초엔 남고 8초에 닫힘", s7 is not None and s8 is None, (s7 and s7["moment"], s8))
    # 끝나고 2초: 10초 동안 맞다가 끝나면 2초 뒤 닫힘
    co = decide.Coach()
    for t in range(600, 611):
        run(co, t, [C("M3")])
    s1 = run(co, 611, [])
    s2 = run(co, 612, [])
    s3 = run(co, 613, [])
    check("조건 끝나고 2초 뒤 닫힘", s1 is not None and s2 is not None and s3 is None, (s1, s2, s3))
    # 최대 20초
    co = decide.Coach()
    outs = [run(co, t, [C("M3")]) for t in range(600, 622)]
    check("최대 20초: 19초엔 있고 20초에 닫힘", outs[19] is not None and outs[20] is None)
    # 다시 뜨기 대기 60초, M1 은 90초
    later = [run(co, t, [C("M3")]) for t in range(622, 682)]
    check("다시 뜨기 대기: 닫힌 뒤 60초 안엔 안 뜸, 60초에 뜸",
          all(x is None for x in later[:58]) and later[-1] is not None, [t for t, x in zip(range(622, 682), later) if x])
    co = decide.Coach()
    for t in range(600, 621):
        run(co, t, [C("M1")])
    back = [t for t in range(621, 720) if run(co, t, [C("M1")]) is not None]
    check("M1 다시 뜨기 대기 90초", back and back[0] >= 620 + 90, back[:1])

    # 우선순위: M9 가 M1 을 밀어냄. 밀린 M1 은 10초 넘게 기다리면 버림
    co = decide.Coach()
    run(co, 600, [C("M1")])
    run(co, 601, [C("M1")])
    x = run(co, 602, [C("M1"), C("M9")])
    check("우선순위: M9 이 M1 을 바로 밀어냄", x is not None and x["moment"] == "M9", x and x["moment"])
    co = decide.Coach()
    run(co, 600, [C("M9")])
    seen_m1 = []
    for t in range(601, 616):
        o = run(co, t, [C("M9"), C("M3")] if t < 605 else [C("M3")] if t >= 612 else [C("M9"), C("M3")])
        seen_m1.append(o and o["moment"])
    # M9 는 605~611 에 계속 맞아 610 이후 닫히고, M3 은 601 부터 밀려 611 넘어 버려진다
    check("밀린 카드 10초 넘으면 버림(M3 이 안 뜸)", "M3" not in seen_m1, seen_m1)
    co = decide.Coach()
    run(co, 600, [C("M9")])
    run(co, 601, [C("M9"), C("M3")])
    got = [run(co, t, [C("M3")]) for t in range(602, 612)]
    check("밀린 카드 10초 안이면 앞 카드가 닫힌 뒤 뜸", any(g and g["moment"] == "M3" for g in got),
          [g and g["moment"] for g in got])

    # ★ 바꾸기: 2점 넘게 앞서야, 한 번만. 사건이면 바로
    co = decide.Coach()
    run(co, 600, [C("M3", scores={"A": 3, "B": 2, "C": 0})])
    o = run(co, 601, [C("M3", scores={"A": 2, "B": 3, "C": 0})])
    check("★ 1점 차로는 안 바뀜", o["star"] == "A", o["star"])
    o = run(co, 602, [C("M3", scores={"A": 0, "B": 3, "C": 0})])
    check("★ 3점 앞서면 바뀜", o["star"] == "B", o["star"])
    o = run(co, 603, [C("M3", scores={"A": 0, "B": 0, "C": 3})])
    check("★ 두 번째 바꾸기는 안 됨", o["star"] == "B", o["star"])
    o = run(co, 604, [C("M3", scores={"A": 0, "B": 0, "C": 3})], events=1)
    check("킬·목표물 사건이 오면 다시 계산(바뀜)", o["star"] == "C", o["star"])
    check("★ 바꾸면 이유도 그 갈래 것", o["reason"] == "이유 C", o["reason"])

    # 싸움 중: 새 카드 금지, 있던 카드는 흐리게
    co = decide.Coach()
    check("싸움 중(적 체력바) 새 카드 안 뜸", run(co, 600, [C("M3")], fight=True) is None)
    co = decide.Coach()
    run(co, 600, [C("M3")])
    o = run(co, 601, [C("M3")], fight=True)
    check("싸움 중 있던 카드는 흐리게", o is not None and o["dim"], o)
    co = decide.Coach()
    run(co, 600, [], hp=0.9)
    run(co, 601, [], hp=0.8)
    o = run(co, 602, [C("M3")], hp=0.7)
    check("2초에 체력 20% 줄면 싸움 중(새 카드 안 뜸)", o is None, o)

    # 한 번만 뜨는 사건 카드
    co = decide.Coach()
    for t in range(600, 621):
        run(co, t, [C("M10", once="M10:lv6")])
    again = [run(co, t, [C("M10", once="M10:lv6")]) for t in range(621, 700)]
    check("한 번만 뜨는 카드(6레벨)는 대기 뒤에도 다시 안 뜸", all(a is None for a in again))

    # 진짜 자료로 tick: 1:30 전·멈춤·새 판
    co = decide.Coach()
    d = game(80, hp=0.2)
    check("tick 1:30 전 None", decide.tick(DD, d, coach=co, mono=0.0) is None)
    d = game(410)
    event(d, "DragonKill", 400, DragonType="Fire", KillerName="아군정글#KR1")
    dead(d, "상대미드", 25)
    a = decide.tick(DD, d, coach=co, mono=10.0)
    check("tick: 맞라이너 죽음 카드", a is not None and a["moment"] == "M3" and a["star"] == "A", a)
    check("tick 결과에 점수 같은 안쪽 값 없음", a is not None and "s" not in a["options"][0]
          and set(a) == {"moment", "title", "star", "reason", "dim", "options"}, a and list(a))
    b = decide.tick(DD, d, coach=co, mono=14.5)
    check("tick: 게임 시각이 3초 넘게 멈추면 None", b is None, b)
    d1 = game(600, hp=0.2)
    d2 = game(601, hp=0.2)
    co = decide.Coach()
    o1 = decide.tick(DD, d1, coach=co, mono=0.0)
    o2 = decide.tick(DD, d2, coach=co, mono=1.0)
    check("tick: 귀환(M1)은 두 번째 주기에", o1 is None and o2 is not None and o2["moment"] == "M1", (o1, o2))
    dr = game(600, hp=0.2)
    dead(dr, "초보아리", 5)
    co = decide.Coach()
    decide.tick(DD, dr, coach=co, mono=0.0)
    after = game(606, hp=0.2)
    o3 = decide.tick(DD, after, coach=co, mono=6.0)
    o4 = decide.tick(DD, game(607, hp=0.2), coach=co, mono=7.0)
    check("tick: 막 부활했을 때(기지 안)는 귀환 카드 안 뜸",
          not (o3 and o3["moment"] == "M1") and not (o4 and o4["moment"] == "M1"), (o3, o4))
    co = decide.Coach()
    decide.tick(DD, game(1500), coach=co, mono=0.0)
    decide.tick(DD, game(100), coach=co, mono=1.0)
    check("tick: 게임 시각이 거꾸로 가면 새 판으로 초기화", co.last_t == 100.0 and co.prev.t == 100.0)


# ── 4) 그리기 ────────────────────────────────────────────────────────────
def paint():
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt5.QtGui import QImage, QPainter
        from PyQt5.QtWidgets import QApplication
    except ImportError:
        print("SKIP 그리기(PyQt5 없음)")
        return
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from widgets import decide_paint
    from hud.layout import Layout, anchors
    long_card = {"moment": "M4", "title": "상대 정글 안 보임", "star": "B", "dim": False,
                 "reason": "상대 정글 위치 모름(마지막: 1분 반 전 상대 정글). 모를 땐 안전하게",
                 "options": [{"key": "A", "label": "계속 밀기", "target_pos": (0.6, 0.43)},
                             {"key": "B", "label": "포탑 쪽에서 CS만", "target_pos": (0.39, 0.57)},
                             {"key": "C", "label": "와드 놓고 밀기", "target_pos": (0.5, 0.5)}]}
    for (w, h, ratio) in ((1920, 1080, 1.0), (1280, 720, 1.0), (1920, 1080, 1.25), (2560, 1440, 1.0)):
        img = QImage(w, h, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        view = {"decide": long_card, "hud": {"anchors": anchors(Layout.for_frame(w, h)), "frame_size": [w, h]}}
        res = decide_paint.paint_decide(p, (w / ratio, h / ratio), ratio, view)
        p.end()
        tag = "%dx%d@%.2f" % (w, h, ratio)
        if res is None:
            check("그리기 " + tag, False, None)
            continue
        card, ring, info = res["card"], res["ring"], res
        W, H = w / ratio, h / ratio
        lay = Layout.for_frame(w, h)
        port = [v / ratio for v in lay.box("portraits")]
        mmb = [v / ratio for v in lay.box("minimap")]
        inside = card.left() >= 0 and card.top() >= 0 and card.right() <= W and card.bottom() <= H
        no_port = card.bottom() <= port[1]
        no_mm = card.bottom() <= mmb[1]
        check("그리기 %s: 화면 안·초상화 위·미니맵과 안 겹침" % tag, inside and no_port and no_mm,
              (card.getRect(), port, mmb))
        check("그리기 %s: 글자가 판 안에 들어감(잘림 없음)" % tag, not info["clipped"], info["clipped"])
        check("그리기 %s: ★ 목표 고리가 미니맵 안" % tag,
              ring is not None and mmb[0] <= ring.center().x() <= mmb[0] + mmb[2]
              and mmb[1] <= ring.center().y() <= mmb[1] + mmb[3], ring and ring.getRect())
    img = QImage(1920, 1080, QImage.Format_ARGB32)
    p = QPainter(img)
    check("카드 없으면 안 그림", decide_paint.paint_decide(p, (1920, 1080), 1.0, {"decide": None}) is None)
    p.end()


if __name__ == "__main__":
    table()
    shapes()
    noise()
    paint()
    print("%d passed, %d failed" % (count["pass"], len(fails)))
    if fails:
        print("FAILED:", fails)
        sys.exit(1)
    print("ALL OK")
