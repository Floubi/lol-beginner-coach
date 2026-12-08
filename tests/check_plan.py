"""'이번 판 구도' 카드(plan.py, widgets/plan_paint.py) 시험. 서버·Windows CI 둘 다에서 돈다.

1) 뜨는 때: 0:00~1:30, 죽은 동안(부활 10초 넘게 남음), 첫 포탑 뒤 15초. 지금 할 일 카드가 있으면 숨음. 그 밖엔 없음
2) 내용: 맞라이너·잡은 챔피언·포탑/미니언 죽음, 정글·서폿 말투, 조합별 ★, 갈래 3개 중 ★ 하나, 이길 확률 같은 말 없음
3) 자료 파일(data/plan_*.json) 모양, viewmodel 고리가 예외를 삼키는지
4) 채널 팁 줄(data/channel_tips.json, tools/build_channel_tips.py): 고르는 규칙·돌려 보이기·자료 모양·다시 만들면 같은 파일
5) (PyQt5 가 있으면) 그리기: 1080p·720p·1440p·배율 1.25 에서 화면 안, 왼쪽 판(골드·회복) 아래, 채팅창 위,
   지금 할 일 카드와 안 겹침, 글자 잘림 없음
데이터 드래곤(cache/)은 안 쓴다(CI 엔 없다). 챔피언 이름은 data/plan_champs.json 에서 온다.
쓰기: python tests/check_plan.py
"""
import copy
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import plan  # noqa: E402

# 앞의 시험은 채널 팁 줄이 없는 카드를 본다(줄 개수·순서를 정확히 재므로). 팁은 channel() 이 따로 시험한다.
REAL_TIPS = plan.channel_tips()
REAL_TIPS_ALL = [t for k in ("mine", "vs", "pair") for v in REAL_TIPS.get(k, {}).values() for t in v] + list(REAL_TIPS.get("macro", []))
plan._DATA["channel_tips.json"] = {}

fails = []
count = {"pass": 0}


def check(name, ok, got=None):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or got is None else "  got=%r" % (got,)))
    if ok:
        count["pass"] += 1
    else:
        fails.append(name)


class FakeDD:
    def champion_id_from_player(self, p):
        return p.get("championName")


class BrokenDD:
    def champion_id_from_player(self, p):
        raise RuntimeError("부서진 자료")


DD = FakeDD()
BASE = json.load(open(os.path.join(HERE, "tests", "data", "decide_base.json"), encoding="utf-8"))
ROLES = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
TIPS = {"Orianna": "구슬을 아군이나 바닥에 두고 R로 그쪽으로 끌어당김. 구슬 근처에 뭉치지 말 것",
        "Darius": "가까이 붙으면 아픔. 출혈 5개 쌓이면 R이 아주 아픔", "Graves": "산탄이 가까이서 더 아픔",
        "Caitlyn": "덫과 긴 사거리", "Lux": "속박 Q를 맞으면 콤보가 들어옴"}


def P(d, name):
    return next(p for p in d["allPlayers"] if p["riotIdGameName"] == name)


def game(t=40.0, me="초보아리", ours=None, theirs=None):
    d = copy.deepcopy(BASE)
    d["gameData"]["gameTime"] = float(t)
    for p in d["allPlayers"]:
        p["isDead"], p["respawnTimer"] = False, 0.0
    for team, champs in (("ORDER", ours), ("CHAOS", theirs)):
        for p in d["allPlayers"]:
            if champs and p["team"] == team:
                p["championName"] = champs[ROLES.index(p["position"])]
    d["events"] = {"Events": [{"EventID": 0, "EventName": "GameStart", "EventTime": 0.03}]}
    p = P(d, me)
    d["activePlayer"].update(riotId=p["riotId"], summonerName=p["summonerName"])
    return d


def dead(d, name, sec):
    p = P(d, name)
    p["isDead"], p["respawnTimer"] = True, float(sec)


def event(d, name, t, **kw):
    e = d["events"]["Events"]
    e.append(dict({"EventID": len(e), "EventName": name, "EventTime": float(t)}, **kw))


def view_for(d, decide=None, tips=TIPS):
    me = P(d, d["activePlayer"]["riotId"].split("#")[0])
    ens = [p for p in d["allPlayers"] if p["team"] != me["team"]]
    return {"decide": decide,
            "enemies": [{"champion_id": p["championName"], "tip": tips.get(p["championName"])} for p in ens]}


def card(d, view=None, snap=None):
    return plan.build(DD, d, view if view is not None else view_for(d), snap)


def tags(c):
    return [r.get("tag") for r in (c or {}).get("rows") or []]


def texts(c):
    out = [c.get("title") or "", c.get("sub") or ""]
    for r in c.get("rows") or []:
        out.append(r.get("text") or "")
        out += [o.get("label") or "" for o in r.get("options") or []]
    return out


def chips(c):
    return next((r for r in c["rows"] if r.get("kind") == "chips"), None)


# ── 1) 뜨는 때 ───────────────────────────────────────────────────────────
def timing():
    c = card(game(40))
    check("0:40 구도 카드", c is not None and c["mode"] == "start" and c["title"] == "이번 판 구도", c)
    check("0:40 부제 = 아리 vs 오리아나", c and c["sub"] == "아리 vs 오리아나", c and c["sub"])
    check("0:40 줄 순서 = 라인, 이기는 길, (이유), 조심", tags(c) == ["라인", "이기는 길", None, "조심"], tags(c))
    check("1:29 아직 뜸", card(game(89)) is not None)
    check("1:30 부터 안 뜸(지금 할 일 차례)", card(game(90)) is None)
    check("10:00 아무 일 없으면 안 뜸", card(game(600)) is None)
    d = game(40)
    check("지금 할 일 카드가 있으면 숨음", card(d, view_for(d, decide={"moment": "M1"})) is None)

    d = game(400)
    dead(d, "초보아리", 25)
    check("죽음(부활 25초) -> dead 카드", (card(d) or {}).get("mode") == "dead", card(d))
    dead(d, "초보아리", 10.0)
    check("부활 10초 남음 -> 안 뜸(지금 할 일 M2 차례)", card(d) is None)
    dead(d, "초보아리", 10.5)
    check("부활 10.5초 남음 -> 뜸", card(d) is not None)
    d = game(30)
    dead(d, "초보아리", 12)
    check("1:30 전이라도 죽어 있으면 dead 카드", (card(d) or {}).get("mode") == "dead")
    d = game(400)
    dead(d, "초보아리", 25)
    check("죽어 있어도 지금 할 일 카드가 있으면 숨음", card(d, view_for(d, decide={"moment": "M2"})) is None)

    d = game(700)
    event(d, "TurretKilled", 690, TurretKilled="Turret_T2_R_03_A", KillerName="아군탑")
    c = card(d)
    check("첫 포탑 10초 뒤 -> turret 카드(이기는 길만)", c and c["mode"] == "turret" and tags(c) == ["이기는 길", None], c)
    d["gameData"]["gameTime"] = 706.0
    check("첫 포탑 16초 뒤 -> 안 뜸", card(d) is None)
    d["gameData"]["gameTime"] = 700.0
    check("첫 포탑 뒤라도 싸우는 중(적 체력바 보임)이면 안 뜸",
          card(d, snap={"enemy_bars": [{"x": 1, "y": 1}], "age_s": 0.5}) is None)
    event(d, "TurretKilled", 698, TurretKilled="Turret_T1_L_03_A", KillerName="상대탑")
    check("두 번째 포탑은 다시 안 띄움(첫 포탑 시각 기준)", card(d) is not None)
    d["gameData"]["gameTime"] = 712.0
    check("두 번째 포탑 14초 뒤 = 첫 포탑 22초 뒤 -> 안 뜸", card(d) is None)

    d = game(40)
    d.pop("allPlayers")
    check("선수 목록 없음 -> None(안 터짐)", card(d, {}) is None)
    d = game(40)
    d["activePlayer"]["riotId"] = "없는사람#KR1"
    check("나를 못 찾음 -> None", card(d, {}) is None)


# ── 2) 내용 ──────────────────────────────────────────────────────────────
def content():
    d = game(400)
    dead(d, "초보아리", 25)
    event(d, "ChampionKill", 395, KillerName="상대미드", VictimName="초보아리", Assisters=["상대정글"])
    c = card(d)
    check("맞라이너에게 죽음: 부제 = 오리아나가 잡음(+그레이브즈)", c and c["sub"] == "오리아나가 잡음(+그레이브즈)",
          c and c["sub"])
    check("맞라이너에게 죽음: 조심(잡은 챔피언 스킬) + 라인 + 이기는 길", tags(c) == ["조심", "라인", "이기는 길", None], tags(c))
    check("조심 줄 = 오리아나 스킬 한 줄", c and c["rows"][0]["text"].startswith("오리아나: 구슬"), c and c["rows"][0])
    check("죽었을 때 라인 줄은 자리가 모자라면 뺄 수 있음", c and c["rows"][1].get("optional") is True)

    d = game(400)
    dead(d, "초보아리", 25)
    event(d, "ChampionKill", 395, KillerName="상대탑#KR1", VictimName="초보아리#KR1", Assisters=[])
    c = card(d)
    check("맞라이너 아닌 챔피언(다리우스)에게 죽음: 라인 줄 없음, riotId #태그 붙어도 찾음",
          c and c["sub"] == "다리우스가 잡음" and tags(c) == ["조심", "이기는 길", None], (c and c["sub"], tags(c)))

    d = game(400)
    dead(d, "초보아리", 25)
    event(d, "ChampionKill", 395, KillerName="Turret_T200_L_03_A", VictimName="초보아리")
    c = card(d)
    check("포탑에 죽음", c and c["rows"][0]["text"].startswith("포탑에 죽음") and c["sub"] == "부활 25초", c)
    d = game(400)
    dead(d, "초보아리", 25)
    event(d, "ChampionKill", 395, KillerName="SRU_ChaosMinionMelee", VictimName="초보아리")
    c = card(d)
    check("미니언에 죽음", c and c["rows"][0]["text"].startswith("미니언에 죽음"), c)
    d = game(400)
    dead(d, "초보아리", 25)
    c = card(d)
    check("잡은 기록 없음: 이기는 길만", c and tags(c) == ["이기는 길", None] and c["sub"] == "부활 25초", c)
    d = game(400)
    dead(d, "초보아리", 25)
    event(d, "ChampionKill", 300, KillerName="상대미드", VictimName="초보아리")
    event(d, "ChampionKill", 395, KillerName="상대원딜", VictimName="초보아리")
    check("여러 번 죽었으면 마지막 것", (card(d) or {}).get("sub") == "케이틀린이 잡음", card(d))

    d = game(40)
    c = card(d, view_for(d, tips={"Orianna": "모르는 챔피언임. 처음엔 멀리서 스킬 범위만 보고"}))
    check("기본 문장('모르는 챔피언임')은 조심 줄로 안 띄움", "조심" not in tags(c), tags(c))

    c = card(game(40, me="아군정글"))
    lane = c and c["rows"][0]
    check("정글: 꼬리표 '정글', 부제 리 신 vs 그레이브즈",
          lane and lane["tag"] == "정글" and c["sub"] == "리 신 vs 그레이브즈", c)
    check("정글: CS·'정글 올 때' 말 없음", lane and "CS" not in lane["text"] and "정글 올 때" not in lane["text"], lane)
    c = card(game(40, me="아군서폿"))
    lane = c and c["rows"][0]
    check("서폿: CS 말 없음", lane and lane["tag"] == "라인" and "CS" not in lane["text"], lane)

    # 같은 판, 다른 사람(캐시가 나를 구분하는지; 예전에 모두 가렌 카드가 나왔다)
    a, g = card(game(40)), card(game(40, me="아군탑"))
    check("같은 판에서 나만 바뀌면 다른 카드", a["sub"] == "아리 vs 오리아나" and g["sub"] == "가렌 vs 다리우스",
          (a["sub"], g["sub"]))

    # 포지션 없음(사용자 지정 게임 등): 맞라이너 짐작 안 함
    d = game(40)
    for p in d["allPlayers"]:
        p["position"] = ""
    c = card(d)
    check("포지션 없음: 라인 줄 없이 이기는 길만, 부제 = 내 챔피언",
          c and tags(c) == ["이기는 길", None] and c["sub"] == "아리", c)
    d = game(40)
    d["allPlayers"] = [p for p in d["allPlayers"] if p["team"] == "ORDER" or p["position"] in ("MIDDLE", "TOP")]
    c = card(d)
    check("상대가 2명뿐: 조합 줄 없이 라인만", c and "이기는 길" not in tags(c) and tags(c)[0] == "라인", c)

    # 조합별 ★ (조합은 미리보기와 같음)
    comps = [
        ("싸움 여는 조합 대 견제 조합", ["Malphite", "Sejuani", "Yasuo", "Kaisa", "Leona"],
         ["Jayce", "Nidalee", "Xerath", "Ezreal", "Karma"], "뭉쳐서 한타"),
        ("1대1 조합", ["Fiora", "Khazix", "Zed", "Vayne", "Pyke"], ["Ornn", "Zac", "Orianna", "Jinx", "Lulu"],
         "옆 라인 밀기"),
        ("후반 조합 대 초반 조합", ["Kayle", "Karthus", "Kassadin", "Jinx", "Soraka"],
         ["Renekton", "LeeSin", "Syndra", "Draven", "Leona"], "버티고 후반"),
        ("초반 조합 대 후반 조합", ["Renekton", "LeeSin", "Syndra", "Draven", "Leona"],
         ["Kayle", "Karthus", "Kassadin", "Jinx", "Soraka"], "초반에 굴리기"),
        ("견제 조합 대 근접 조합", ["Jayce", "Nidalee", "Xerath", "Ezreal", "Karma"],
         ["Gragas", "Graves", "Zed", "Lucian", "Nami"], "멀리서 깎기"),
    ]
    bad = []
    for name, ours, theirs, want in comps:
        c = card(game(40, ours=ours, theirs=theirs), {"decide": None, "enemies": []})
        ch = chips(c)
        star = next(o["label"] for o in ch["options"] if o["key"] == ch["star"])
        check("조합 %s: ★ %s" % (name, want), star == want, star)
        for who in ("아군탑", "아군정글", "초보아리", "아군원딜", "아군서폿"):
            for t in (40, ):
                c = card(game(t, me=who, ours=ours, theirs=theirs))
                ch = chips(c)
                keys = [o["key"] for o in ch["options"]]
                labels = [o["label"] for o in ch["options"]]
                if not (len(keys) == 3 and len(set(labels)) == 3 and ch["star"] in keys):
                    bad.append((name, who, "갈래", labels, ch["star"]))
                for x in texts(c):
                    if any(w in x for w in ("%", "확률", "14분", "포탑 방패", "None")):
                        bad.append((name, who, "금지 말", x))
                for r in c["rows"]:
                    if r.get("kind") != "chips" and len(r.get("text") or "") > 60:
                        bad.append((name, who, "너무 김", r["text"]))
    check("모든 조합·자리: 갈래 3개(서로 다름) 중 ★ 하나, 금지 말 없음, 한 줄 60자 이하", not bad, bad[:4])

    # 모든 상성 쌍: 불리한 상대에게 '먼저 때리고 눌러' 안 함, 문장 빈 것 없음, 60자 이하
    bad = []
    pairs = plan.matchups().get("pairs") or {}
    for a, row in pairs.items():
        for b in row:
            for pos in ROLES:
                r = plan.lane_matchup(a, b, pos)
                tx = r["text"]
                if r["verdict"] == "bad" and "먼저 때리고 눌러" in tx:
                    bad.append((a, b, pos, tx))
                if len(tx) > 60 or "None" in tx or ".." in tx:
                    bad.append((a, b, pos, tx))
                if pos == "UTILITY" and "CS" in tx or pos == "JUNGLE" and ("CS" in tx or "정글 올 때" in tx):
                    bad.append((a, b, pos, tx))
    check("상성 %d쌍 × 5자리: 불리할 때 '먼저 눌러' 없음, 자리 말투, 60자 이하" % sum(len(x) for x in pairs.values()),
          not bad, bad[:4])

    check("조사: 오리아나가 / 그레이브즈가 / 리 신이 / 아리는", (plan.josa("오리아나", ("이", "가")),
          plan.josa("그레이브즈", ("이", "가")), plan.josa("리 신", ("이", "가")), plan.josa("아리", ("은", "는")))
          == ("오리아나가", "그레이브즈가", "리 신이", "아리는"))


# ── 3) 자료·고리 ─────────────────────────────────────────────────────────
# ── 3b) 채널 팁 줄 ───────────────────────────────────────────────────────
def tip_fixture(d):
    """시험용 팁 자료. 아리 대 오리아나(미드)·오리아나·아리·그레이브즈를 쓴다."""
    def t(text, s, **kw):
        return dict({"t": text, "s": s, "id": text}, **kw)
    return {"pair": {"Ahri|Orianna": [t("조합 팁 하나", "씨맥"), t("조합 팁 둘", "씨맥")]},
            "vs": {"Orianna": [t("오리아나 상대법", "상대법")], "Graves": [t("그레이브즈 상대법", "상대법")]},
            "mine": {"Ahri": [t("아리 공략 하나", "공략"), t("아리 공략 둘", "공략")]},
            "macro": [t("죽었을 때 팁 A", "도파", ctx=["dead"]), t("미드만 팁 B", "도파", ctx=["dead"], pos=["MIDDLE"]),
                      t("탑만 팁 C", "씨맥", ctx=["dead"], pos=["TOP"]), t("포탑 팁 D", "도파", ctx=["dead", "turret"])]}


def tip_of(c):
    rows = [r for r in (c or {}).get("rows") or [] if r.get("tone") == "purple"]
    return rows[0] if rows else None


def channel():
    d0 = game(0)
    plan._DATA["channel_tips.json"] = tip_fixture(d0)
    try:
        c = card(game(0))
        r = tip_of(c)
        check("팁: 시작 0초 = 조합 팁 첫 줄, 꼬리표 = 출처, 맨 아래, 빼도 되는 줄",
              r and r["text"] == "조합 팁 하나" and r["tag"] == "씨맥" and c["rows"][-1] is r and r.get("optional"), r)
        check("팁: 한 번에 한 줄만", sum(1 for x in c["rows"] if x.get("tone") == "purple") == 1)
        order = [tip_of(card(game(t)))["text"] for t in (0, 11.9, 12, 24, 36, 48, 60, 72, 84)]
        check("팁: 12초마다 다음 줄(조합 > 상대법 > 내 공략), 끝에서 처음으로",
              order == ["조합 팁 하나", "조합 팁 하나", "조합 팁 둘", "오리아나 상대법", "아리 공략 하나", "아리 공략 둘",
                        "조합 팁 하나", "조합 팁 둘", "오리아나 상대법"], order)
        check("팁: 같은 시각엔 같은 줄", tip_of(card(game(30)))["text"] == tip_of(card(game(30)))["text"])
        d = game(40)
        check("팁: 지금 할 일 카드가 있으면 카드째 숨음", card(d, view_for(d, decide={"moment": "M1"})) is None)
        check("팁: 1:30 부터 안 뜸", card(game(90)) is None)

        # 맞라이너가 아닌 상대(정글 그레이브즈)와의 조합 자료도 쓰되 맞라이너 조합이 먼저
        plan._DATA["channel_tips.json"]["pair"]["Ahri|Graves"] = [{"t": "그레이브즈 조합 팁", "s": "씨맥", "id": "g"}]
        pool = [tip_of(card(game(t)))["text"] for t in range(0, 12 * 8, 12)]
        check("팁: 맞라이너 아닌 상대와의 조합 팁도 뜨되 맞라이너 조합 뒤", pool[:3] == ["조합 팁 하나", "조합 팁 둘", "그레이브즈 조합 팁"], pool)
        del plan._DATA["channel_tips.json"]["pair"]["Ahri|Graves"]

        # 맞라이너 자료가 없으면 상대법 > 공략
        d = game(0, ours=["Garen", "Sejuani", "Ahri", "Kaisa", "Leona"], theirs=["Darius", "Graves", "Lux", "Caitlyn", "Thresh"])
        check("팁: 조합 자료 없으면 내 공략부터(상대 미드 Lux 는 상대법 없음)", tip_of(card(d))["text"] == "아리 공략 하나", tip_of(card(d)))

        # 죽은 동안
        d = game(400)
        dead(d, "초보아리", 25)
        event(d, "ChampionKill", 395, KillerName="상대미드", VictimName="초보아리", Assisters=["상대정글"])
        c = card(d)
        pool = ["오리아나 상대법", "죽었을 때 팁 A", "미드만 팁 B", "포탑 팁 D"]
        seen = []
        for t in range(400, 400 + 12 * 8, 12):
            d["gameData"]["gameTime"] = float(t)
            dead(d, "초보아리", 25)
            seen.append(tip_of(card(d))["text"])
        check("팁: 죽음 = 나를 잡은 챔피언 상대법 + 판 읽기 팁을 돌림, 탑 전용 팁은 안 나옴",
              set(seen) == set(pool) and "탑만 팁 C" not in seen, seen)
        check("팁: 죽음 카드에도 맨 아래 optional 한 줄", c["rows"][-1].get("tone") == "purple" and c["rows"][-1].get("optional"))
        d = game(400)
        dead(d, "초보아리", 25)
        event(d, "ChampionKill", 395, KillerName="Turret_T200_L_03_A", VictimName="초보아리")
        seen = {tip_of(card(dict(d, gameData=dict(d["gameData"], gameTime=float(t)))))["text"] for t in range(400, 520, 12)}
        check("팁: 포탑에 죽으면 상대법 없이 판 읽기 팁만(포지션에 맞는 것)", seen == {"죽었을 때 팁 A", "미드만 팁 B", "포탑 팁 D"}, seen)
        d["activePlayer"]["riotId"] = P(d, "초보아리")["riotId"]
        # 포지션이 탑이면 탑 팁
        d2 = game(400, me="아군탑")
        dead(d2, "아군탑", 25)
        seen = {tip_of(card(dict(d2, gameData=dict(d2["gameData"], gameTime=float(t)))))["text"] for t in range(400, 520, 12)}
        check("팁: 탑 플레이어는 탑 팁만(미드 팁 안 나옴)", "탑만 팁 C" in seen and "미드만 팁 B" not in seen, seen)

        # 첫 포탑
        d = game(700)
        event(d, "TurretKilled", 690, TurretKilled="Turret_T2_R_03_A", KillerName="아군탑")
        c = card(d)
        check("팁: 첫 포탑 카드 = 포탑 팁만", tip_of(c) and tip_of(c)["text"] == "포탑 팁 D" and c["rows"][-1] is tip_of(c), c)

        # 자료가 비었거나 망가져도 카드는 그대로
        for bad in ({}, {"pair": None, "vs": None, "mine": None, "macro": None}):
            plan._DATA["channel_tips.json"] = bad
            c = card(game(0))
            check("팁: 자료 %r 면 팁 줄만 빠진 원래 카드" % (list(bad)[:1],), c and tip_of(c) is None and tags(c) == ["라인", "이기는 길", None, "조심"], tags(c))
    finally:
        plan._DATA["channel_tips.json"] = {}

    # 진짜 자료 파일
    ct = REAL_TIPS
    ch = plan.champs()
    sec = {k: ct.get(k) for k in ("mine", "vs", "pair", "macro")}
    check("channel_tips.json: mine·vs·pair·macro 가 다 있음", all(v for v in sec.values()), {k: bool(v) for k, v in sec.items()})
    bad_keys = [k for k in list(ct["mine"]) + list(ct["vs"]) if k not in ch]
    bad_keys += [x for k in ct["pair"] for x in k.split("|") if x not in ch or k.count("|") != 1]
    check("channel_tips.json: 챔피언 키가 전부 plan_champs.json id(오버레이가 쓰는 이름)", not bad_keys, bad_keys)
    tips = [t for k in ("mine", "vs", "pair") for v in ct[k].values() for t in v] + list(ct["macro"])
    check("channel_tips.json: 팁 100개 이상", len(tips) >= 100, len(tips))
    covered = set(ct["mine"]) | set(ct["vs"]) | {x for k in ct["pair"] for x in k.split("|")}
    check("channel_tips.json: 팁이 하나라도 있는 챔피언 40명 이상", len(covered) >= 40, len(covered))
    check("channel_tips.json: 글 10~40자, 출처 꼬리표는 정해진 것만",
          all(10 <= len(t["t"]) <= 40 and t["s"] in ("도파", "씨맥", "강의", "공략", "상대법") for t in tips),
          [t for t in tips if not (10 <= len(t["t"]) <= 40 and t["s"] in ("도파", "씨맥", "강의", "공략", "상대법"))][:3])
    formal = [t["t"] for t in tips if t["t"].endswith(("니다", "세요"))]
    check("channel_tips.json: ~합니다·~하세요 투가 안 남음(카드 말투 ~해/~야)", not formal, formal[:3])
    vacuous = [t["t"] for t in tips if any(w in t["t"] for w in ("방심하지", "자기 할 일", "믿지 말"))]
    check("channel_tips.json: 빈말 없음", not vacuous, vacuous)
    odds = [t["t"] for t in tips if any(w in t["t"] for w in ("승률", "이길 확률", "승리 확률"))]
    check("channel_tips.json: 이길 확률 같은 말 없음", not odds, odds)
    check("channel_tips.json: macro 는 ctx(start·dead·turret)·pos(포지션)가 올바름",
          all(set(t.get("ctx") or []) <= {"start", "dead", "turret"} and t.get("ctx")
              and set(t.get("pos") or []) <= set(plan.ROLES) for t in ct["macro"]))
    check("channel_tips.json: macro 중 죽은 동안 보일 것 10개 이상", sum(1 for t in ct["macro"] if "dead" in t["ctx"]) >= 10)
    dup = []
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import build_channel_tips as bct
    buckets = [v for k in ("mine", "vs", "pair") for v in ct[k].values()] + [ct["macro"]]
    for b in buckets:
        for i, a in enumerate(b):
            for c2 in b[i + 1:]:
                if bct.similar(a["t"], c2["t"]):
                    dup.append((a["t"], c2["t"]))
    check("channel_tips.json: 같은 묶음 안에 같은 말 없음", not dup, dup[:2])
    # 진짜 자료로 카드를 만들어 본다(아리 대 오리아나는 자료가 없으니 자료 있는 조합으로)
    plan._DATA["channel_tips.json"] = ct
    try:
        d = game(0, me="아군탑", ours=["Jayce", "Sejuani", "Ahri", "Kaisa", "Leona"],
                 theirs=["Mordekaiser", "Graves", "Lux", "Caitlyn", "Thresh"])
        r = tip_of(card(d))
        check("진짜 자료: 제이스(탑) 대 모데카이저 시작 카드에 팁 한 줄(조합 자료 없으니 상대법·공략 중)",
              r and r["text"] in [x["t"] for k in ("vs", "mine") for v in ct[k].values() for x in v if v is not None], r)
        d = game(0, me="아군탑", ours=["Jayce", "Sejuani", "Ahri", "Kaisa", "Leona"],
                 theirs=["Renekton", "LeeSin", "Lux", "Caitlyn", "Thresh"])
        r = tip_of(card(d))
        check("진짜 자료: 맞라이너가 아닌 상대 정글(리 신)과의 조합 팁이 맞라이너 상대법보다 먼저",
              r and r["text"] in [x["t"] for x in ct["pair"]["Jayce|LeeSin"]] and r["tag"] == "씨맥", r)
    finally:
        plan._DATA["channel_tips.json"] = {}

    # 만드는 스크립트: 다시 돌리면 같은 파일(지식 베이스가 있는 서버에서만)
    kb_dir, kinds = bct.DEFAULT_KB, bct.DEFAULT_KINDS
    if os.path.isdir(kb_dir) and os.path.exists(kinds):
        out, _ = bct.build(kb_dir, kinds, ch)
        want = json.load(open(os.path.join(HERE, "data", "channel_tips.json"), encoding="utf-8"))
        check("build_channel_tips: 다시 만들면 data/channel_tips.json 과 같음", out == want)
    else:
        print("SKIP build_channel_tips 재현(지식 베이스 없음)")


def data_and_hook():
    ch = plan.champs()
    check("plan_champs.json: 챔피언 160개 넘음, 모두 한국어 이름", len(ch) > 160 and all(v.get("ko") for v in ch.values()),
          len(ch))
    m = plan.matchups()
    n_reason = len(m.get("reasons") or [])
    bad = [(a, b, r) for a, row in (m.get("pairs") or {}).items() for b, r in row.items()
           if r[0] not in (-1, 0, 1) or not (-1 <= r[1] < n_reason) or a not in ch or b not in ch]
    check("plan_matchups.json: 부호·까닭 번호·챔피언 id 가 맞음", not bad and n_reason > 100, bad[:3])
    check("까닭 문장은 짧은 것만(30자 이하)", all(len(x) <= 30 for x in m.get("reasons") or []))

    import viewmodel
    d = game(40)
    check("viewmodel._plan: 자료가 터져도 None(나머지 화면은 그대로)", viewmodel._plan(BrokenDD(), d, {}, None) is None)
    c = viewmodel._plan(DD, d, view_for(d), None)
    check("viewmodel._plan: 보통은 카드", c is not None and c["mode"] == "start", c)


# ── 4) 그리기 ────────────────────────────────────────────────────────────
def paint():
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt5.QtCore import QRectF
        from PyQt5.QtGui import QImage, QPainter
        from PyQt5.QtWidgets import QApplication
    except ImportError:
        print("SKIP 그리기(PyQt5 없음)")
        return
    app = QApplication.instance() or QApplication(sys.argv[:1])   # noqa: F841
    from widgets import decide_paint, plan_paint
    from hud.layout import Layout, anchors

    # 가장 긴 카드 두 개: 시작(야스오 대 제라스, 조심 줄 포함), 맞라이너에게 죽음(4줄)
    d1 = game(40, me="초보아리", ours=["Malphite", "Sejuani", "Yasuo", "Kaisa", "Leona"],
              theirs=["Jayce", "Nidalee", "Xerath", "Ezreal", "Karma"])
    v1 = view_for(d1, tips={"Xerath": "아주 멀리서 계속 쏘고 E 맞으면 기절. 바닥에 보라색 표시 생기면 바로 비킬 것"})
    c1 = plan.build(DD, d1, v1)
    d2 = game(400)
    dead(d2, "초보아리", 25)
    event(d2, "ChampionKill", 395, KillerName="상대미드", VictimName="초보아리", Assisters=["상대정글"])
    c2 = plan.build(DD, d2, view_for(d2))
    check("그리기 준비: 카드 두 개(4줄)", c1 and c2 and len(c1["rows"]) == 4 and len(c2["rows"]) == 4, (c1, c2))
    decide_card = {"moment": "M4", "title": "상대 정글 안 보임", "star": "B", "dim": False,
                   "reason": "상대 정글 위치 모름(마지막: 1분 반 전 상대 정글). 모를 땐 안전하게",
                   "options": [{"key": "A", "label": "계속 밀기", "target_pos": (0.6, 0.43)},
                               {"key": "B", "label": "포탑 쪽에서 CS만", "target_pos": (0.39, 0.57)},
                               {"key": "C", "label": "와드 놓고 밀기", "target_pos": (0.5, 0.5)}]}
    for (w, h, ratio) in ((1920, 1080, 1.0), (1280, 720, 1.0), (1920, 1080, 1.25), (2560, 1440, 1.0)):
        W, H = w / ratio, h / ratio
        s = max(0.8, H / 1080.0)
        # hud_overlay 와 같은 왼쪽 판 자리(골드 비교 5줄 196, 회복 아이템 78)
        gold = QRectF(round(W * 0.008), round(H * 0.018), 196 * s, 196 * s)
        heal = QRectF(round(W * 0.008), gold.bottom() + 6 * s, 196 * s, 78 * s)
        for tag_c, c in (("시작", c1), ("죽음", c2)):
            img = QImage(w, h, QImage.Format_ARGB32)
            img.fill(0)
            p = QPainter(img)
            res = plan_paint.paint_plan(p, (W, H), ratio, {"plan": c}, None, heal)
            res0 = plan_paint.paint_plan(p, (W, H), ratio, {"plan": c})          # below 없이(왼쪽 판 있다고 봄)
            dres = decide_paint.paint_decide(p, (W, H), ratio, {
                "decide": decide_card, "hud": {"anchors": anchors(Layout.for_frame(w, h)), "frame_size": [w, h]}})
            p.end()
            tag = "%s %dx%d@%.2f" % (tag_c, w, h, ratio)
            r = res and res["card"]
            if not r:
                check("그리기 " + tag, False, None)
                continue
            inside = r.left() >= 0 and r.top() >= 0 and r.right() <= W and r.bottom() <= H
            check("그리기 %s: 화면 안, 골드·회복 판 아래(안 겹침)" % tag,
                  inside and not r.intersects(gold) and not r.intersects(heal) and r.top() >= heal.bottom(),
                  (r.getRect(), heal.getRect()))
            check("그리기 %s: 채팅창(%.2fH) 위에서 끝남" % (tag, plan_paint.CHAT_TOP_FRAC),
                  r.bottom() <= H * plan_paint.CHAT_TOP_FRAC + 0.5, (r.bottom(), H))
            check("그리기 %s: 지금 할 일 카드 자리와 안 겹침" % tag,
                  dres is not None and not r.intersects(dres["card"]), dres and dres["card"].getRect())
            check("그리기 %s: 글자 잘림 없음" % tag, not res["clipped"], res["clipped"])
            check("그리기 %s: below 없을 때도 같은 자리" % tag,
                  res0 and abs(res0["card"].top() - r.top()) <= 1 and res0["card"].left() == r.left(),
                  res0 and res0["card"].getRect())
            if h >= 1080:
                check("그리기 %s: 1080p 이상은 줄을 안 뺌" % tag, res["rows"] == len(c["rows"]), res["rows"])
            else:
                check("그리기 %s: 720p 는 빼도 되는 줄만 뺌(이기는 길은 남음)" % tag,
                      res["rows"] >= len([x for x in c["rows"] if not x.get("optional")]), res["rows"])
        # 글자 크기: 본문 12px×배율, 알약은 10px×배율 밑으로 안 줄임
        lay = plan_paint.layout(c1, W, H, s, QApplication.font().family())
        px = [row["px"] for row in lay[1] if row.get("kind") == "chips"]
        check("그리기 %dx%d@%.2f: 알약 글자 %.1fpx 이상" % (w, h, ratio, 10 * s), px and min(px) >= 10 * s - 0.01, px)
    # 채널 팁 줄: 가장 긴 두 카드(시작·죽음) 맨 아래에 팁이 붙어도 1080p 이상은 줄을 안 빼고, 어느 크기에서도 화면 안·채팅창 위·안 잘림
    longest = max(REAL_TIPS_ALL, key=lambda t: len(t["t"]))
    tip_row = {"kind": "text", "tag": "상대법", "tone": "purple", "optional": True, "text": longest["t"], "max_lines": 2}
    c1t, c2t = dict(c1, rows=c1["rows"] + [tip_row]), dict(c2, rows=c2["rows"] + [tip_row])
    for (w, h, ratio) in ((1920, 1080, 1.0), (1280, 720, 1.0), (1920, 1080, 1.25), (2560, 1440, 1.0)):
        W, H = w / ratio, h / ratio
        s = max(0.8, H / 1080.0)
        gold = QRectF(round(W * 0.008), round(H * 0.018), 196 * s, 196 * s)
        heal = QRectF(round(W * 0.008), gold.bottom() + 6 * s, 196 * s, 78 * s)
        for tag_c, c in (("시작+팁", c1t), ("죽음+팁", c2t)):
            img = QImage(w, h, QImage.Format_ARGB32)
            img.fill(0)
            p = QPainter(img)
            res = plan_paint.paint_plan(p, (W, H), ratio, {"plan": c}, None, heal)
            p.end()
            tag = "%s %dx%d@%.2f" % (tag_c, w, h, ratio)
            r = res and res["card"]
            check("그리기 %s: 화면 안, 채팅창 위, 글자 잘림 없음" % tag,
                  r and r.right() <= W and r.bottom() <= H * plan_paint.CHAT_TOP_FRAC + 0.5 and not res["clipped"],
                  res and (r.getRect(), res["clipped"]))
            if h >= 1080:
                check("그리기 %s: 1080p 이상은 팁 줄까지 다 그림" % tag, res["rows"] == len(c["rows"]), res["rows"])
            else:
                check("그리기 %s: 720p 는 팁 줄부터 뺌(이기는 길은 남음)" % tag,
                      res["rows"] >= len([x for x in c["rows"] if not x.get("optional")]), res["rows"])
    fam = QApplication.font().family()
    too_long = []
    for sc in (1.0, 0.8):
        for t in REAL_TIPS_ALL:
            lay = plan_paint.layout({"rows": [dict(tip_row, text=t["t"])]}, 1920 * sc, 1080 * sc, sc, fam)
            if lay[4]:
                too_long.append((sc, t["t"]))
    check("채널 팁 %d개 전부 카드 두 줄에 안 잘리고 들어감(1080p·720p)" % len(REAL_TIPS_ALL), not too_long, too_long[:3])
    img = QImage(400, 300, QImage.Format_ARGB32)
    p = QPainter(img)
    check("카드 없으면 안 그림", plan_paint.paint_plan(p, (1920, 1080), 1.0, {"plan": None}) is None)
    check("줄 없는 카드도 안 그림", plan_paint.draw(p, 1920, 1080, 1.0, {"rows": []}) is None)
    p.end()


if __name__ == "__main__":
    timing()
    content()
    data_and_hook()
    channel()
    paint()
    print("%d passed, %d failed" % (count["pass"], len(fails)))
    if fails:
        print("FAILED:", fails)
        sys.exit(1)
    print("ALL OK")
