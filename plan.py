"""'이번 판 구도' 카드: 이 챔피언 조합으로 이 판을 어떻게 가져갈지.

보여 주는 것(짧은 줄 2~4개):
  라인     내 맞라이너와의 상성(유리/불리/물고 물림)과 초반·후반 누가 센지, 노릴 점
  이기는 길 우리 조합 대 상대 조합으로 갈 수 있는 길 3개 + 그중 하나 ★ + 이유 한 줄
  조심     상대 핵심 스킬이 무엇을 하나(맞라이너, 죽었을 땐 나를 잡은 챔피언)

뜨는 때(지금 할 일 카드(decide.py)와 자리도 때도 안 겹치게):
  start   0:00~1:30. 지금 할 일 카드는 1:30부터 뜬다.
  dead    내가 죽어 있고 부활까지 10초 넘게 남음. 마지막 10초는 지금 할 일 M2(부활 직전)가 맡는다.
  turret  첫 포탑이 깨진 뒤 15초. 라인전이 끝나고 조합 싸움으로 넘어가는 때라 '이기는 길'만 다시 보여 준다.
  지금 할 일 카드가 떠 있으면 언제든 숨는다. 자리는 왼쪽(회복 아이템 정보 판 아래), 지금 할 일은 오른쪽.

채널 팁(data/channel_tips.json, tools/build_channel_tips.py 가 도파·씨맥·롤 사관학교 강의 기록에서 만든다): 위 카드의 맨 아래에
짧은 한 줄(꼬리표 = 출처 도파·씨맥·강의·공략·상대법)을 optional 로 붙인다. 한 번에 한 줄, TIP_ROTATE_S 마다 돌려 보여 준다.
  start   상대 팀에 대한 내 챔피언의 조합 팁(맞라이너 먼저) > 맞라이너 상대법 > 내 챔피언 공략
  dead    나를 잡은 챔피언 상대법 > 판 읽기 팁(죽어서 읽을 시간이 있을 때)
  turret  첫 포탑·타워 팁
자료: data/plan_champs.json·data/plan_matchups.json (tools/build_plan_data.py 가 나무위키 2026-12-02 수집본
champ_brief.json·matchup_index.json 과 데이터 드래곤 태그에서 만든다), 상대 스킬 한 줄은 viewmodel 의
view['enemies'][i]['tip'](빌드 enemy_tips 또는 champion_threats.json). 게임 중에 LLM 을 안 쓴다.
Qt 를 쓰지 않는다. 게임 메모리를 안 읽고 게임에 입력을 안 보낸다.
"""
from __future__ import annotations

import json
import os
import zlib

import liveclient

HERE = os.path.dirname(os.path.abspath(__file__))
START_END_S = 90.0         # decide.START_S 와 같은 값
DEAD_MIN_LEFT_S = 10.0     # decide M2(부활 직전)가 맡는 마지막 10초
TURRET_SHOW_S = 15.0
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")
SPLIT_ROLES = ("TOP", "MIDDLE", "JUNGLE")      # 원딜·서폿이 '대인전'이 세도 옆 라인 밀기 갈래로는 안 센다

_DATA = {}


def _load(name):
    if name not in _DATA:
        try:
            with open(os.path.join(HERE, "data", name), encoding="utf-8") as f:
                _DATA[name] = json.load(f)
        except (OSError, ValueError):
            _DATA[name] = {}
    return _DATA[name]


def champs():
    return _load("plan_champs.json").get("champs") or {}


def matchups():
    return _load("plan_matchups.json")


TIP_ROTATE_S = 12.0        # 채널 팁은 이 시간마다 다음 줄로 바뀐다


def channel_tips():
    return _load("channel_tips.json")


# ── 작은 도구 ─────────────────────────────────────────────────────────────
def josa(word, pair):
    """받침에 맞는 조사. pair = ('이', '가') / ('은', '는') / ('을', '를') / ('과', '와')."""
    ch = (word or " ")[-1]
    if "가" <= ch <= "힣":
        return word + (pair[0] if (ord(ch) - 0xAC00) % 28 else pair[1])
    return word + pair[0]


def ko(cid):
    return (champs().get(cid) or {}).get("ko") or cid or "모르는 챔피언"


def tags(cid, pos):
    c = champs().get(cid) or {}
    return (c.get("pos_tags") or {}).get(pos) or c.get("tags") or {}


def _names(p):
    out = set()
    for k in ("riotId", "riotIdGameName", "summonerName"):
        if p.get(k):
            out.add(p[k])
            out.add(p[k].split("#")[0])
    return out


def _join(names, n=2):
    return "·".join(names[:n])


# ── 라인 상성 ─────────────────────────────────────────────────────────────
def _pair_row(a, b, pos):
    """a 가 b 를 어떻게 보나: (+1 쉬움 / -1 힘듦 / 0 국면따라 / None 자료 없음, 까닭 문장 또는 None)."""
    m = matchups()
    row = ((m.get("pairs") or {}).get(a) or {}).get(b)
    if not row:
        return None, None
    if len(row) > 2 and row[2] and pos not in row[2].split(","):
        return None, None                       # '[미드]' 처럼 다른 포지션 이야기
    reasons = m.get("reasons") or []
    why = reasons[row[1]] if 0 <= row[1] < len(reasons) else None
    return row[0], why


# 포지션마다 할 일 말(서폿은 CS 를 안 먹고, 정글은 '라인에서 버티기'가 없다)
ACTION = {
    "": {"both": "버티면서 정글을 불러", "safe": "CS만 챙기며 버텨", "press": "먼저 때리고 눌러",
         "late": "무리하지 말고 CS", "press_bad": "그때만 짧게 때리고 빠져"},
    "UTILITY": {"both": "원딜 옆에서 버텨", "safe": "원딜 옆에서 버텨", "press": "먼저 때리고 눌러",
                "late": "무리하지 말고 원딜을 지켜", "press_bad": "그때만 짧게 때리고 빠져"},
    "JUNGLE": {"both": "정글끼리 싸움은 피해", "safe": "정글끼리 싸움은 피해", "press": "싸움을 일찍 걸어",
               "late": "무리하지 말고 정글을 돌아", "press_bad": "그때만 짧게 싸워"},
}


def lane_matchup(me, opp, pos):
    """내 챔피언 me 대 맞라이너 opp. {'verdict': 'good'|'bad'|'even'|'phase'|None, 'text': 짧은 문장들}."""
    mine, why_me = _pair_row(me, opp, pos)      # 내 목록에서 상대: +1 이면 내가 쉬움
    theirs, why_opp = _pair_row(opp, me, pos)   # 상대 목록에서 나: +1 이면 상대가 쉬움(= 내가 불리)
    n_me, n_opp = ko(me), ko(opp)
    sents = []
    verdict = None
    if mine == 0 or theirs == 0:
        verdict = "phase"
        sents.append("때에 따라 갈리는 상대야")
    elif mine is not None or theirs is not None:
        score = (mine or 0) - (theirs or 0)
        if score > 0:
            verdict = "good"
            sents.append("유리한 상대야")
        elif score < 0:
            verdict = "bad"
            sents.append("불리한 상대야")
        else:
            verdict = "even"
            sents.append("서로 물고 물리는 상대야")
    tm, to = tags(me, pos), tags(opp, pos)
    e_me, e_opp = tm.get("early", 0), to.get("early", 0)
    l_me, l_opp = tm.get("late", 0), to.get("late", 0)
    say = dict(ACTION.get(pos) or ACTION[""])
    if verdict == "bad":
        say["press"] = say["press_bad"]          # 불리한 상대에게 '먼저 눌러'는 안 맞다
    opp_ga = josa(n_opp, ("이", "가"))
    # 한쪽 자료에 적힌 것만 말한다('상대가 +1 이고 나는 +1 이 아님'). 없는 값에서 '누가 더 세다'를 짐작하지 않는다.
    action = None
    if e_opp > 0 and e_me <= 0 and l_opp > 0 and l_me <= 0:
        action = "초반·후반 다 %s 세. %s" % (opp_ga, say["both"])
    elif e_opp > 0 and e_me <= 0:
        action = "초반은 %s 세. %s" % (opp_ga, say["safe"])
    elif e_me > 0 and e_opp <= 0:
        action = "초반은 내가 세. %s" % say["press"]
    elif e_me < 0 and e_opp >= 0:
        action = "초반은 내가 약해. %s" % say["safe"]
    elif e_opp < 0 and e_me >= 0:
        action = "초반은 %s 약해. %s" % (opp_ga, say["press"])
    elif l_opp > 0 and l_me <= 0:
        action = "후반은 %s 세져. 초반에 벌려 놔" % opp_ga
    elif l_me > 0 and l_opp <= 0:
        action = "후반은 내가 세져. %s" % say["late"]
    elif l_me < 0 and l_opp >= 0:
        action = "후반은 내가 약해져. 초반에 벌려 놔"
    elif l_opp < 0 and l_me >= 0:
        action = "후반은 %s 약해져. %s" % (opp_ga, say["late"])
    if action:
        sents.append(action)
    if to.get("escape", 0) < 0 and len(sents) < 2 and pos != "JUNGLE":
        sents.append("%s 도망이 약해. 정글 올 때 같이 싸워" % josa(n_opp, ("은", "는")))
    if len(sents) < 2:
        if verdict == "bad" and why_me:
            sents.append("%s %s" % (josa(n_opp, ("은", "는")), why_me))
        elif verdict == "good" and why_me:
            sents.append("%s %s" % (josa(n_opp, ("은", "는")), why_me))
    if not sents:
        return {"verdict": None, "text": ""}
    return {"verdict": verdict, "text": ". ".join(sents[:2])}


# ── 조합 대 조합 ───────────────────────────────────────────────────────────
REASON_MAX = 46            # 이유 줄은 카드에서 두 줄(한 줄 약 24자)
AXES = ("engage", "teamfight", "poke", "split", "early", "late", "dive", "tank")


def team_profile(team):
    """team = [(챔피언 id, 포지션)]. 성향 합과, 성향마다 센 챔피언 이름(1 이상)."""
    total = {a: 0.0 for a in AXES}
    who = {a: [] for a in AXES}
    weak_escape = []
    for cid, pos in team:
        t = tags(cid, pos)
        for a in AXES:
            v = float(t.get(a, 0))
            if a == "split" and pos and pos not in SPLIT_ROLES:
                v = min(v, 0.0)
            total[a] += v
            if v >= 1:
                who[a].append(ko(cid))
        if t.get("escape", 0) < 0 and pos in ("MIDDLE", "BOTTOM", ""):
            weak_escape.append(ko(cid))
    return {"sum": total, "who": who, "weak_escape": weak_escape}


def win_paths(ours, theirs):
    """갈 수 있는 길마다 (점수, 이름, 이유). 점수 높은 순. 이유는 그 길을 ★로 뽑았을 때 쓰는 문장."""
    o, t = ours["sum"], theirs["sum"]
    W, TW = ours["who"], theirs["who"]
    paths = []

    # 뭉쳐서 한타: 싸움을 여는 힘 + 한타 힘
    s = o["engage"] + 0.7 * o["teamfight"] + 0.3 * o["tank"]
    if W["engage"] and W["teamfight"]:
        why = "%s 싸움을 열고 %s 한타에 강해" % (josa(_join(W["engage"]), ("이", "가")),
                                         josa(_join(W["teamfight"]), ("이", "가")))
    elif W["engage"]:
        why = "%s 싸움을 열어. 모여서 같이 들어가" % josa(_join(W["engage"]), ("이", "가"))
    elif W["teamfight"]:
        why = "%s 한타에 강해. 모여서 싸워" % josa(_join(W["teamfight"]), ("이", "가"))
    else:
        why = "한 군데서 크게 이기는 챔피언이 없어. 모여서 같이 싸워"
    if o["engage"] >= 1 and t["poke"] >= 1.5:
        s += 1.0
        why = "%s 싸움을 열어. 상대는 멀리서 깎는 조합(%s)이라 붙으면 약해" % (
            josa(_join(W["engage"]), ("이", "가")), _join(TW["poke"]))
    paths.append([s, "teamfight", "뭉쳐서 한타", why])

    # 멀리서 깎기: 견제 + 상대가 싸움을 못 열면 더
    s = o["poke"] - 0.7 * max(0.0, t["engage"] - 1.0) + (0.5 if t["engage"] <= 0.5 else 0.0)
    why = ("%s 멀리서 맞혀. 체력을 깎은 뒤 싸워" % josa(_join(W["poke"]), ("이", "가"))) if W["poke"] \
        else "멀리서 맞히는 챔피언이 적어"
    if W["poke"] and t["engage"] <= 0.5:
        why += ". 상대는 먼저 들어올 챔피언이 없어"
    paths.append([s, "poke", "멀리서 깎기", why])

    # 옆 라인 밀기: 1대1 센 탑·미드·정글
    s = o["split"] + (0.3 if t["split"] <= 0 else 0.0) - 0.3 * max(0.0, o["engage"] - 1.0)
    why = ("%s 1대1에 강해. 옆 라인을 밀어 상대를 끌어내" % josa(W["split"][0], ("이", "가"))) if W["split"] \
        else "1대1에 센 챔피언이 없어"
    paths.append([s, "split", "옆 라인 밀기", why])

    # 초반에 굴리기 / 버티고 후반
    de, dl = o["early"] - t["early"], o["late"] - t["late"]
    s = 0.8 * de + 0.5 * max(0.0, -dl)
    why = "초반은 우리가 세고 후반은 상대가 세져. 용·유충을 먼저 챙겨" if dl < 0 \
        else "초반은 우리가 세. 싸움을 자주 걸어 앞서 가"
    paths.append([s, "early", "초반에 굴리기", why])
    s = 0.8 * dl + 0.5 * max(0.0, -de)
    why = "초반은 상대가 세고 후반은 우리가 세져. 싸움 피하고 CS" if de < 0 \
        else "후반은 우리가 세져. 무리하지 말고 CS"
    paths.append([s, "late", "버티고 후반", why])

    # 한 명 끊기: 들어가서 잡는 챔피언 + 도망 약한 상대 딜러
    s = 0.8 * o["dive"] + (0.3 * len(theirs["weak_escape"]) if W["dive"] else 0.0)
    if W["dive"] and theirs["weak_escape"]:
        why = "%s 혼자 있는 상대를 잡아. %s 도망이 약해" % (josa(_join(W["dive"]), ("이", "가")),
                                               josa(_join(theirs["weak_escape"]), ("은", "는")))
    elif W["dive"]:
        why = "%s 혼자 있는 상대를 잡아" % josa(_join(W["dive"]), ("이", "가"))
    else:
        why = "들어가서 잡는 챔피언이 적어"
    paths.append([s, "pick", "한 명 끊기", why])

    order = {"teamfight": 0, "late": 1, "early": 2, "poke": 3, "split": 4, "pick": 5}   # 비기면 쉬운 길
    paths.sort(key=lambda p: (-round(p[0], 3), order[p[1]]))
    return paths


def plan_choice(ours, theirs):
    """{'options': [{key,label,id}] 3개, 'star': 'A', 'reason': 문장}. ★는 늘 맨 앞(A)."""
    paths = win_paths(ours, theirs)[:3]
    opts = [{"key": k, "id": p[1], "label": p[2]} for k, p in zip("ABC", paths)]
    reason = paths[0][3]
    de = ours["sum"]["early"] - theirs["sum"]["early"]
    extra = None
    if de <= -2 and paths[0][1] not in ("late", "early"):
        extra = "초반은 상대가 세니 무리하지 마"
    elif de >= 2 and paths[0][1] not in ("early", "late"):
        extra = "초반은 우리가 세니 먼저 걸어"
    if extra and len(reason) + len(extra) <= REASON_MAX:     # 두 줄을 넘기면 덧말은 뺀다
        reason += ". " + extra
    return {"options": opts, "star": "A", "reason": reason}


# ── 판 자료 ─────────────────────────────────────────────────────────────
_GAME = {}


def game_facts(dd, data):
    """한 판 동안 안 바뀌는 것(조합·맞라이너·이기는 길). 같은 판이면 다시 셈하지 않는다."""
    me = liveclient.me(data)
    if me is None:
        return None
    team = me.get("team")
    players = data.get("allPlayers") or []
    allies = [p for p in players if p.get("team") == team]
    enemies = [p for p in players if p.get("team") and p.get("team") != team]
    if not allies or not enemies:
        return None
    cid = dd.champion_id_from_player
    key = (cid(me), me.get("position") or "", team, tuple((cid(p), p.get("position") or "") for p in players))
    if key in _GAME:
        return _GAME[key]
    pos = me.get("position") or ""
    opp = next((e for e in enemies if pos and e.get("position") == pos), None)
    f = {
        "me": cid(me), "pos": pos, "opp": cid(opp) if opp else None, "opp_player": opp,
        "ours": team_profile([(cid(p), p.get("position") or "") for p in allies]),
        "theirs": team_profile([(cid(p), p.get("position") or "") for p in enemies]),
        "enemy_ids": [cid(p) for p in enemies], "enemies": enemies,
    }
    f["plan"] = plan_choice(f["ours"], f["theirs"]) if len(allies) >= 3 and len(enemies) >= 3 else None
    f["lane"] = lane_matchup(f["me"], f["opp"], pos) if f["opp"] else None
    _GAME.clear()
    _GAME[key] = f
    return f


def _tip(view, cid):
    """viewmodel 이 붙인 상대 스킬 한 줄. 자료 없는 챔피언의 기본 문장('모르는 챔피언임...')은 안 쓴다."""
    for e in (view or {}).get("enemies") or []:
        tip = e.get("tip") or ""
        if e.get("champion_id") == cid and tip and not tip.startswith("모르는 챔피언"):
            return tip
    return None


def _killer(data, me, enemies, dd):
    """나를 마지막으로 잡은 것: ('champ', id, [도운 id]) / ('turret'|'minion', None, []) / None."""
    names = _names(me)
    kills = [e for e in liveclient.events(data) or []
             if e.get("EventName") == "ChampionKill" and e.get("VictimName") in names]
    if not kills:
        return None
    k = max(kills, key=lambda e: e.get("EventTime") or 0)
    by_name = {}
    for p in enemies:
        for n in _names(p):
            by_name[n] = dd.champion_id_from_player(p)
    who = k.get("KillerName") or ""
    helpers = [by_name[n] for n in k.get("Assisters") or [] if n in by_name]
    if who in by_name:
        return "champ", by_name[who], [h for h in helpers if h != by_name[who]]
    low = who.lower()
    if "turret" in low:
        return "turret", None, helpers
    if "minion" in low:
        return "minion", None, helpers
    return None


def _lane_row(f):
    lane = f.get("lane")
    if not lane or not lane.get("text"):
        return None
    tone = {"good": "green", "bad": "red"}.get(lane.get("verdict"), "gold")
    return {"kind": "text", "tag": "정글" if f["pos"] == "JUNGLE" else "라인", "tone": tone,
            "text": lane["text"], "max_lines": 2}


def _plan_rows(f):
    p = f.get("plan")
    if not p:
        return []
    return [{"kind": "chips", "tag": "이기는 길", "tone": "blue",
             "options": [{"key": o["key"], "label": o["label"]} for o in p["options"]], "star": p["star"]},
            {"kind": "note", "text": p["reason"], "max_lines": 2}]


def _macro_pool(ctx, pos):
    """판 읽기 팁 중 이 때(ctx)·이 포지션에 맞는 것."""
    return [t for t in channel_tips().get("macro") or []
            if ctx in (t.get("ctx") or []) and (not t.get("pos") or pos in t["pos"])]


def _tip_row(pool, now, offset=0):
    """pool 에서 지금 보여 줄 한 줄(optional 줄). 같은 시각엔 같은 줄, TIP_ROTATE_S 마다 다음 줄."""
    if not pool:
        return None
    t = pool[(offset + int(max(now, 0.0) // TIP_ROTATE_S)) % len(pool)]
    return {"kind": "text", "tag": t["s"], "tone": "purple", "optional": True, "text": t["t"], "max_lines": 2}


def _start_pool(f):
    """시작 카드 팁 후보: 내 챔피언 대 (맞라이너 먼저, 그다음 다른 상대) 조합 팁 > 맞라이너 상대법 > 내 공략."""
    ct = channel_tips()
    pairs = ct.get("pair") or {}
    order = ([f["opp"]] if f["opp"] else []) + [e for e in f["enemy_ids"] if e != f["opp"]]
    pool = []
    for e in order:
        pool += pairs.get("%s|%s" % (f["me"], e)) or []
    if f["opp"]:
        pool += (ct.get("vs") or {}).get(f["opp"]) or []
    pool += (ct.get("mine") or {}).get(f["me"]) or []
    return pool


def build(dd, data, view=None, snap=None):
    """화면에 띄울 카드(dict) 또는 None."""
    view = view or {}
    if view.get("decide"):
        return None                       # 지금 할 일 카드가 우선
    now = liveclient.game_time(data)
    me = liveclient.me(data)
    if now is None or me is None:
        return None
    f = game_facts(dd, data)
    if f is None:
        return None
    sub = "%s vs %s" % (ko(f["me"]), ko(f["opp"])) if f["opp"] else ko(f["me"])

    if me.get("isDead"):
        left = me.get("respawnTimer")
        if not isinstance(left, (int, float)) or left <= DEAD_MIN_LEFT_S:
            return None
        rows = []
        k = _killer(data, me, f["enemies"], dd)
        title_sub = "부활 %d초" % round(left)
        if k and k[0] == "champ":
            tip = _tip(view, k[1])
            title_sub = "%s 잡음" % josa(ko(k[1]), ("이", "가"))
            if k[2]:
                title_sub += "(+%s)" % _join([ko(h) for h in k[2]], 2)
            if tip:
                rows.append({"kind": "text", "tag": "조심", "tone": "red",
                             "text": "%s: %s" % (ko(k[1]), tip), "max_lines": 2})
            if k[1] == f["opp"]:
                lr = _lane_row(f)
                if lr:
                    rows.append(dict(lr, optional=True))     # 자리가 모자라면 그리는 쪽이 뺀다
        elif k and k[0] == "turret":
            rows.append({"kind": "text", "tag": "조심", "tone": "red", "max_lines": 2,
                         "text": "포탑에 죽음. 우리 미니언이 먼저 맞을 때만 상대 포탑 밑에 들어가"})
        elif k and k[0] == "minion":
            rows.append({"kind": "text", "tag": "조심", "tone": "red", "max_lines": 2,
                         "text": "미니언에 죽음. 상대 미니언이 많은 쪽에서 오래 싸우지 마"})
        rows += _plan_rows(f)
        pool = list((channel_tips().get("vs") or {}).get(k[1]) or []) if k and k[0] == "champ" else []
        pool += _macro_pool("dead", f["pos"])
        offset = zlib.crc32((f["me"] or "").encode("utf-8"))
        tip_row = _tip_row(pool, now, offset)
        if tip_row:
            rows.append(tip_row)
        if not rows:
            return None
        return {"mode": "dead", "title": "죽은 동안 볼 것", "sub": title_sub, "rows": rows}

    if now < START_END_S:
        rows = []
        lr = _lane_row(f)
        if lr:
            rows.append(lr)
        rows += _plan_rows(f)
        tip = _tip(view, f["opp"]) if f["opp"] else None
        if tip:
            rows.append({"kind": "text", "tag": "조심", "tone": "red", "optional": True,
                         "text": "%s: %s" % (ko(f["opp"]), tip), "max_lines": 2})
        tip_row = _tip_row(_start_pool(f), now)
        if tip_row:
            rows.append(tip_row)
        if not rows:
            return None
        return {"mode": "start", "title": "이번 판 구도", "sub": sub, "rows": rows}

    turrets = [e.get("EventTime") for e in liveclient.events(data) or []
               if e.get("EventName") == "TurretKilled" and isinstance(e.get("EventTime"), (int, float))]
    if turrets and 0 <= now - min(turrets) <= TURRET_SHOW_S and f.get("plan"):
        if snap and snap.get("enemy_bars") and (snap.get("age_s") or 0) <= 3.0:
            return None                   # 싸우는 중
        rows = _plan_rows(f)
        tip_row = _tip_row(_macro_pool("turret", f["pos"]), now)
        if tip_row:
            rows.append(tip_row)
        return {"mode": "turret", "title": "첫 포탑이 깨졌어", "sub": "이제 조합 싸움", "rows": rows}
    return None
