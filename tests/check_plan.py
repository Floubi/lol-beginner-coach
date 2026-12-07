"""'이번 판 구도' 카드(plan.py, widgets/plan_paint.py) 시험. 서버·Windows CI 둘 다에서 돈다.

1) 뜨는 때: 0:00~1:30, 죽은 동안(부활 10초 넘게 남음), 첫 포탑 뒤 15초. 지금 할 일 카드가 있으면 숨음. 그 밖엔 없음
2) 내용: 맞라이너·잡은 챔피언·포탑/미니언 죽음, 정글·서폿 말투, 조합별 ★, 갈래 3개 중 ★ 하나, 이길 확률 같은 말 없음
3) 자료 파일(data/plan_*.json) 모양, viewmodel 고리가 예외를 삼키는지
4) (PyQt5 가 있으면) 그리기: 1080p·720p·1440p·배율 1.25 에서 화면 안, 왼쪽 판(골드·회복) 아래, 채팅창 위,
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
    img = QImage(400, 300, QImage.Format_ARGB32)
    p = QPainter(img)
    check("카드 없으면 안 그림", plan_paint.paint_plan(p, (1920, 1080), 1.0, {"plan": None}) is None)
    check("줄 없는 카드도 안 그림", plan_paint.draw(p, 1920, 1080, 1.0, {"rows": []}) is None)
    p.end()


if __name__ == "__main__":
    timing()
    content()
    data_and_hook()
    paint()
    print("%d passed, %d failed" % (count["pass"], len(fails)))
    if fails:
        print("FAILED:", fails)
        sys.exit(1)
    print("ALL OK")
