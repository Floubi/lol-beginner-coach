"""'지금 할 일' 코치: 그 순간 갈 수 있는 길 2~3개와 그중 하나(★), 짧은 이유 한 줄.

설계: ~/projects/lol-coach/decide-20261207/DESIGN.md (첫 판 = M1,M2,M3,M4,M7,M8,M9,M10,M11,M13,M14,M15).
Qt 를 쓰지 않는다. 자료는 라이엇 Live Client API(allgamedata)와 화면 읽기(snap: 미니맵 적 위치·적 체력바)뿐이다.
게임 메모리는 안 읽고 게임에 입력도 안 보낸다. 이길 확률 숫자는 카드에 쓰지 않는다(swing 은 목표물 순서만).

흐름: facts() 로 지금 상태를 한 dict 로 모은다 -> evaluate() 가 맞는 순간마다 카드 후보를 만든다(순수 함수)
-> Coach.step() 이 잡음 막기 규칙(2번 확인·최소/최대 시간·다시 뜨기 대기·우선순위·한 장만)으로 한 장을 고른다.
tick() 은 viewmodel 이 매초 부르는 입구(모듈 하나에 Coach 하나).

점수(설계 2절): 갈래마다 항목 점수(-2~+2)를 더한다. 규칙(★ 조건)은 'rule' 항목으로 +3(확실)·+1~2(경계)을 준다.
그래서 규칙이 분명하면 규칙이 이기고, 경계면 나머지 항목이 가른다. 이유 한 줄은 규칙이 정했으면 규칙 문장,
아니면 ★와 2등의 차이에 가장 크게 기여한 항목의 문장이다. 비기면 안전한 갈래, 싸움 갈래는 1점 넘게 앞서야 ★.
"""
from __future__ import annotations

import math
import time

import liveclient

try:
    import hudlayer
except ImportError:          # 곳곳 표시 층이 없어도 코치는 돈다(라인 짝·아이템 골드만 아래 대체 함수로)
    hudlayer = None

# ── 수치(설계 문턱값. 어림이라 판 기록으로 다시 맞출 것) ───────────────────────────
START_S = 90.0                # 1:30 전엔 아무것도 안 띄운다
HOLD_MIN, HOLD_MAX = 8.0, 20.0
LINGER_S = 2.0                # 조건이 끝나고 이만큼 뒤에 닫는다
COOLDOWN_S = 60.0
COOLDOWN = {"M1": 90.0}
PENDING_S = 10.0              # 밀린 카드는 이만큼 기다렸다 버린다
CHANGE_MARGIN = 2.0           # ★ 바꾸려면 새 ★가 이만큼 앞서야(사건 없을 때)
FIGHT_HP_DROP = 0.15          # 2초에 체력이 이만큼 넘게 줄면 싸움 중
STALE_S = 3.0                 # 화면 읽기·API 가 이만큼 넘게 낡으면 안 쓴다
TRAVEL_S = 40.0               # 미니맵 거리 1(한 변) ≈ 14,800 맵 단위, 이동 속도 약 360 -> 40초
BIG_ITEM_G = 2200             # 이 값 넘는 아이템 완성 = 힘 오름

PRIORITY = {"M9": 100, "M13": 100, "M15": 90, "M14": 85, "M7": 80, "M8": 70, "M2": 60,
            "M3": 50, "M1": 40, "M4": 30, "M10": 20, "M11": 20}
CONFIRM = {"M1": 2, "M4": 2}  # 상태로 켜지는 순간은 2번 연속 맞아야 뜬다(사건은 바로)

ROLE_LANE = {"TOP": "top", "MIDDLE": "mid", "BOTTOM": "bot", "UTILITY": "bot"}
LANE_KO = {"top": "탑", "mid": "미드", "bot": "바텀"}

# ── 미니맵 자리(0~1, 왼쪽 위 0,0. ORDER 기지 = 왼쪽 아래). 맵 단위 좌표를 mmgrade.PRIOR 로 옮긴 어림값 ──
BARON_POS = (0.31, 0.29)      # hud/zones.py 와 같은 값
DRAGON_POS = (0.69, 0.71)
LANE_MID = {"top": (0.08, 0.08), "mid": (0.50, 0.50), "bot": (0.92, 0.92)}
BASE = {"ORDER": (0.11, 0.89), "CHAOS": (0.89, 0.11)}
OUTER_TOWER = {   # 바깥 포탑 자리(맵 단위 기억값 -> 미니맵). 부서졌는지는 아직 안 본다(설계 5절 '포탑 좌표 표'가 나중)
    "ORDER": {"top": (0.066, 0.298), "mid": (0.393, 0.570), "bot": (0.706, 0.931)},
    "CHAOS": {"top": (0.290, 0.067), "mid": (0.602, 0.428), "bot": (0.932, 0.697)},
}
JUNGLE_SIDE = {   # 팀 정글의 위쪽·아래쪽 절반 가운데(푸른·붉은 버프 근처)
    "ORDER": {"top": (0.256, 0.469), "bot": (0.525, 0.731)},
    "CHAOS": {"top": (0.477, 0.267), "bot": (0.746, 0.536)},
}

# ── 목표물 시각(objectives_ko.json 12-02 확정값, 26.01: 아타칸 삭제·바론 20:00) ────────────
DRAGON_FIRST, DRAGON_RESPAWN, ELDER_RESPAWN, SOUL_AT = 300.0, 300.0, 360.0, 4
BARON_FIRST, BARON_RESPAWN = 1200.0, 360.0
GRUBS_FIRST, GRUBS_GONE = 480.0, 885.0       # 8:00 세 마리 한 번, 14:45 사라짐
HERALD_FIRST, HERALD_GONE = 900.0, 1185.0    # 15:00 한 번, 19:45 사라짐
OBJ_NAME = {"dragon": "드래곤", "elder": "장로 드래곤", "baron": "바론", "grubs": "유충", "herald": "전령"}
OBJ_POS = {"dragon": DRAGON_POS, "elder": DRAGON_POS, "baron": BARON_POS, "grubs": BARON_POS, "herald": BARON_POS}
KEY_EVENTS = ("ChampionKill", "DragonKill", "BaronKill", "HeraldKill", "HordeKill", "InhibKilled")


# ── 작은 도구 ─────────────────────────────────────────────────────────────
class Facts(dict):
    """지금 상태 한 묶음. F.t 처럼 읽는다(없는 키는 None)."""
    __getattr__ = dict.get


def josa(word, pair):
    """받침에 맞는 조사. pair = ('이', '가') / ('을', '를') / ('은', '는') / ('과', '와')."""
    ch = (word or " ")[-1]
    if "가" <= ch <= "힣":
        return word + (pair[0] if (ord(ch) - 0xAC00) % 28 else pair[1])
    return word + pair[0]


def _pct(x):
    return "%d%%" % round(x * 100)


def _g(n):
    return "{:,}G".format(int(abs(n)))


def _clamp(x, lo=-2.0, hi=2.0):
    return max(lo, min(hi, x))


def _names(p):
    out = set()
    for k in ("riotId", "riotIdGameName", "summonerName"):
        if p.get(k):
            out.add(p[k])
            out.add(p[k].split("#")[0])
    return out


def _respawn(p):
    r = p.get("respawnTimer")
    return float(r) if p.get("isDead") and isinstance(r, (int, float)) else 0.0


def _item_gold(dd, p):
    if hudlayer is not None:
        return hudlayer.item_gold(dd, p)
    total = 0
    for it in p.get("items") or []:
        try:
            total += dd.item_cost(int(it.get("itemID") or 0)) * max(1, int(it.get("count") or 1))
        except (TypeError, ValueError):
            continue
    return total


def _pair_lanes(allies, enemies):
    if hudlayer is not None:
        return hudlayer.pair_lanes(allies, enemies)
    return list(zip(allies, enemies))


def _item_name(dd, iid):
    try:
        return dd.item_name(iid)
    except Exception:
        return "아이템"


def _dist(a, b):
    return math.dist(a, b)


# ── 상태 모으기 ───────────────────────────────────────────────────────────
def _objective_rows(data, team_of, now):
    """dragon(영혼 뒤엔 elder)·baron·grubs·herald: {key, name, state 'up'|'wait'|'gone', left_s, up_for}."""
    ev = liveclient.events(data) or []
    rows = []

    def row(key, spawn, gone=None):
        if gone is not None and now >= gone:
            return {"key": key, "name": OBJ_NAME[key], "state": "gone"}
        if now >= spawn:
            return {"key": key, "name": OBJ_NAME[key], "state": "up", "left_s": 0.0, "up_for": now - spawn}
        return {"key": key, "name": OBJ_NAME[key], "state": "wait", "left_s": spawn - now}

    drakes = [e for e in ev if e.get("EventName") == "DragonKill" and isinstance(e.get("EventTime"), (int, float))]
    count = {"ORDER": 0, "CHAOS": 0}
    elder_seen = False
    for e in drakes:
        if e.get("DragonType") == "Elder":
            elder_seen = True
            continue
        side = team_of.get(e.get("KillerName") or "")
        if side in count:
            count[side] += 1
    soul = elder_seen or max(count.values()) >= SOUL_AT or len(drakes) >= 2 * SOUL_AT - 1
    last = max((e["EventTime"] for e in drakes), default=None)
    if soul:
        rows.append(row("elder", (last + ELDER_RESPAWN) if last is not None else DRAGON_FIRST))
    else:
        rows.append(row("dragon", (last + DRAGON_RESPAWN) if last is not None else DRAGON_FIRST))
    barons = [e["EventTime"] for e in ev if e.get("EventName") == "BaronKill"
              and isinstance(e.get("EventTime"), (int, float))]
    rows.append(row("baron", max(barons) + BARON_RESPAWN if barons else BARON_FIRST))
    grubs_dead = sum(1 for e in ev if e.get("EventName") == "HordeKill")
    rows.append({"key": "grubs", "name": "유충", "state": "gone"} if grubs_dead >= 3
                else row("grubs", GRUBS_FIRST, GRUBS_GONE))
    herald_dead = any(e.get("EventName") == "HeraldKill" for e in ev)
    rows.append({"key": "herald", "name": "전령", "state": "gone"} if herald_dead
                else row("herald", HERALD_FIRST, HERALD_GONE))
    return rows, count


def _inhibs_down(data, now):
    """부서진 억제기 [(주인 팀, 라인, 부서진 시각)]. 5분 뒤 다시 선다."""
    if hudlayer is None:
        return []
    ev = liveclient.events(data) or []
    down = {}
    for e in sorted(ev, key=lambda e: e.get("EventTime") or 0):
        if e.get("EventName") == "InhibKilled":
            k = hudlayer.inhib_key(e.get("InhibKilled"))
            if k:
                down[k] = e.get("EventTime") or 0
        elif e.get("EventName") == "InhibRespawned":
            down.pop(hudlayer.inhib_key(e.get("InhibRespawned")), None)
    return [(k[0], k[1], t) for k, t in down.items() if now - t < hudlayer.INHIB_RESPAWN]


def _minimap(snap):
    """적 챔피언 id -> {x, y, ago, visible, side_top}. 화면 읽기가 없거나 3초 넘게 낡았으면 None."""
    if not snap or snap.get("minimap_enemies") is None:
        return None
    age = snap.get("age_s")
    if isinstance(age, (int, float)) and age > STALE_S:
        return None
    out = {}
    for m in snap.get("minimap_enemies") or []:
        out[m.get("champ")] = m
    return out


def facts(dd, data, view=None, snap=None):
    """지금 상태 한 묶음(Facts). 내가 안 보이면 None."""
    me = liveclient.me(data)
    now = liveclient.game_time(data)
    if me is None or now is None:
        return None
    view = view or {}
    team = me.get("team")
    players = data.get("allPlayers") or []
    allies = [p for p in players if p.get("team") == team]
    enemies = [p for p in players if p.get("team") and p.get("team") != team]
    team_of = {}
    for p in players:
        for n in _names(p):
            team_of[n] = p.get("team")
    ap = data.get("activePlayer") or {}
    st = ap.get("championStats") or {}
    hp = None
    if isinstance(st.get("maxHealth"), (int, float)) and st["maxHealth"] > 0:
        hp = max(0.0, min(1.0, float(st.get("currentHealth") or 0) / st["maxHealth"]))
    elif snap and isinstance(snap.get("hp_ratio"), (int, float)):
        hp = float(snap["hp_ratio"])
    role = me.get("position") or ""
    lane = ROLE_LANE.get(role)
    opp = None
    for a, e in _pair_lanes(allies, enemies):
        if a is me:
            opp = e
    enemy_jg = next((e for e in enemies if e.get("position") == "JUNGLE"), None)
    ally_jg = next((a for a in allies if a.get("position") == "JUNGLE"), None)

    # 살 것: 다음 아이템 전체를 살 수 있거나, 300G 넘는 부품을 살 수 있으면 '골드 찼음'
    buy = None
    ni = view.get("next_item")
    if ni:
        if ni.get("short", 1) <= 0 and (ni.get("left") or 0) >= 300:
            buy = {"name": ni.get("name"), "cost": ni.get("left")}
        elif ni.get("part") and (ni["part"].get("cost") or 0) >= 300:
            buy = {"name": ni["part"].get("name"), "cost": ni["part"].get("cost")}

    rows, drakes = _objective_rows(data, team_of, now)
    swing = {}
    for o in view.get("objectives") or []:
        k = "elder" if o.get("name") == "장로 드래곤" else o.get("key")
        if o.get("swing_up") is not None:
            swing[k] = (o["swing_up"], o.get("swing_down") or 0.0)
    for r in rows:
        if r["key"] in swing:
            r["swing_up"], r["swing_down"] = swing[r["key"]]

    enemy_team = "CHAOS" if team == "ORDER" else "ORDER"
    inhibs = _inhibs_down(data, now)
    mm = _minimap(snap)
    fight = bool(snap and (snap.get("age_s") or 0) <= STALE_S and snap.get("enemy_bars"))
    my_items = [int(i.get("itemID") or 0) for i in me.get("items") or []]
    opp_items = [int(i.get("itemID") or 0) for i in (opp or {}).get("items") or []]
    return Facts(
        t=float(now), team=team, enemy_team=enemy_team, role=role, lane=lane,
        is_jungle=role == "JUNGLE",
        me=me, me_dead=bool(me.get("isDead")), my_respawn=_respawn(me),
        level=int(ap.get("level") or me.get("level") or 0),
        hp=hp, gold=liveclient.current_gold(data), buy=buy,
        has_control_ward=2055 in my_items,
        my_items=my_items, opp_items=opp_items,
        my_item_gold=_item_gold(dd, me), opp=opp,
        opp_level=int((opp or {}).get("level") or 0), opp_dead=bool((opp or {}).get("isDead")),
        opp_respawn=_respawn(opp or {}), opp_item_gold=_item_gold(dd, opp) if opp else 0,
        allies=allies, enemies=enemies, ally_jg=ally_jg, enemy_jg=enemy_jg,
        enemy_jg_id=dd.champion_id_from_player(enemy_jg) if enemy_jg else None,
        enemy_ids=[dd.champion_id_from_player(e) for e in enemies],
        team_gold_diff=sum(_item_gold(dd, p) for p in allies) - sum(_item_gold(dd, p) for p in enemies),
        objectives=rows, drakes=drakes,
        our_inhibs_down=[x for x in inhibs if x[0] == team],
        their_inhibs_down=[x for x in inhibs if x[0] == enemy_team],
        minimap=mm, fight=fight,
        events=[e for e in liveclient.events(data) or [] if e.get("EventName") in KEY_EVENTS],
        item_name=lambda iid: _item_name(dd, iid), item_cost=dd.item_cost,
    )


# ── 상태에서 뽑는 값 ───────────────────────────────────────────────────────
def alive_at(players, sec=0.0):
    """sec 초 뒤에 살아 있을 수(지금 살아 있거나 그 안에 부활)."""
    return sum(1 for p in players if not p.get("isDead") or _respawn(p) <= sec)


def numbers(F, sec=0.0):
    a, b = alive_at(F.allies, sec), alive_at(F.enemies, sec)
    return a, b, a - b


def obj(F, key):
    return next((o for o in F.objectives if o["key"] == key), None)


def _soon(o, within):
    return o is not None and (o["state"] == "up" or (o["state"] == "wait" and o["left_s"] <= within))


def _spawn_in(o):
    return 0.0 if o["state"] == "up" else o["left_s"]


def target(F, name, lane=None):
    """갈래 목표 자리(미니맵 0~1)."""
    lane = lane or F.lane or "mid"
    if name in OBJ_POS:
        return OBJ_POS[name]
    if name == "base":
        return BASE[F.team]
    if name == "lane":
        return LANE_MID[lane]
    if name == "my_tower":
        return OUTER_TOWER[F.team][lane]
    if name == "enemy_tower":
        return OUTER_TOWER[F.enemy_team][lane]
    if name in ("enemy_jungle_top", "enemy_jungle_bot"):
        return JUNGLE_SIDE[F.enemy_team][name.rsplit("_", 1)[1]]
    if name in ("my_jungle_top", "my_jungle_bot"):
        return JUNGLE_SIDE[F.team][name.rsplit("_", 1)[1]]
    return None


def seen(F, champ):
    """미니맵 한 명 -> (자리, 지난 초, 지금 보임). 모르면 (None, None, False)."""
    m = (F.minimap or {}).get(champ)
    if not m or m.get("x") is None or m.get("ago") is None:
        return None, None, False
    return (m["x"], m["y"]), float(m["ago"]), bool(m.get("visible"))


def side_of(pos):
    """맵 위쪽 절반(탑 쪽) 'top' / 아래쪽 'bot'. 미드 대각선(x + y = 1)으로 가른다."""
    return "top" if pos[0] + pos[1] < 1.0 else "bot"


def zone_word(F, pos):
    """'우리 쪽 정글'·'탑 라인' 처럼. '상대 정글'은 사람(정글러)과 헷갈려서 '상대 쪽 정글'로 쓴다."""
    try:
        from hud.zones import zone_ko
        w = zone_ko(pos[0], pos[1], "blue" if F.team == "ORDER" else "red")
    except Exception:
        return "미니맵"
    return w.replace("우리 ", "우리 쪽 ").replace("상대 ", "상대 쪽 ")


def _ago_ko(sec):
    sec = int(round(sec))
    return "%d초 전" % sec if sec < 60 else ("%d분 전" % (sec // 60) if sec % 60 < 30 else "%d분 반 전" % (sec // 60))


def enemies_one_side(F, within=10.0):
    """살아 있는 적이 모두 최근(within 초)에 한쪽 절반에서 보였으면 'top'/'bot', 아니면 None."""
    if F.minimap is None:
        return None
    sides = set()
    for e, cid in zip(F.enemies, F.enemy_ids):
        if e.get("isDead"):
            continue
        pos, ago, vis = seen(F, cid)
        if pos is None or ago > within:
            return None
        sides.add(side_of(pos))
    return sides.pop() if len(sides) == 1 else None


def enemies_near_base(F):
    """지금 미니맵에 보이는 적 중 우리 기지 근처(모서리에서 0.45 안)인 수."""
    if F.minimap is None:
        return 0
    corner = (0.0, 1.0) if F.team == "ORDER" else (1.0, 0.0)
    n = 0
    for e, cid in zip(F.enemies, F.enemy_ids):
        pos, ago, vis = seen(F, cid)
        if not e.get("isDead") and pos is not None and (vis or ago <= 2.0) and _dist(pos, corner) < 0.45:
            n += 1
    return n


# ── 갈래·점수·이유 ────────────────────────────────────────────────────────
KIND_ORDER = {"safe": 0, "mid": 1, "fight": 2}


def opt(key, label, kind, F=None, where=None, lane=None, s=None, why=None):
    o = {"key": key, "label": label, "kind": kind, "s": dict(s or {}), "why": dict(why or {})}
    if F is not None and where:
        o["target"] = where
        o["target_pos"] = target(F, where, lane)
    return o


def total(o):
    return sum(o["s"].values())


def pick(opts):
    """★ 고르기: 점수 높은 것. 비기면 안전한 갈래. 싸움 갈래는 안전한 쪽보다 1점 넘게 앞설 때만."""
    ranked = sorted(opts, key=lambda o: (-total(o), KIND_ORDER[o["kind"]]))
    best = ranked[0]
    if best["kind"] == "fight":
        alt = next((o for o in ranked[1:] if o["kind"] != "fight"), None)
        if alt is not None and total(best) - total(alt) <= 1.0:
            best = alt
    return best["key"]


def reason(opts, star):
    """규칙이 ★를 정했으면 규칙 문장. 아니면 ★와 2등 차이에 가장 크게 기여한 항목의 문장."""
    o = next(x for x in opts if x["key"] == star)
    if o["s"].get("rule", 0) >= 2 and o["why"].get("rule"):
        return o["why"]["rule"]
    others = [x for x in opts if x["key"] != star]
    if others:
        second = max(others, key=total)
        axes = sorted(set(o["s"]) | set(second["s"]),
                      key=lambda a: -(o["s"].get(a, 0) - second["s"].get(a, 0)))
        for a in axes:
            if o["s"].get(a, 0) - second["s"].get(a, 0) > 0 and o["why"].get(a):
                return o["why"][a]
    return o["why"].get("rule") or next(iter(o["why"].values()), "")


def card(moment, title, opts, once=None, confirm=None):
    star = pick(opts)
    return {"moment": moment, "title": title, "options": opts, "star": star, "reason": reason(opts, star),
            "prio": PRIORITY[moment], "confirm": confirm or CONFIRM.get(moment, 1), "once": once}


# 자주 쓰는 항목 점수 -----------------------------------------------------
def body_fight(F):
    """싸움·목표물 갈래의 '몸' 점수."""
    if F.hp is None:
        return 0, None
    if F.hp < 0.3:
        return -2, "체력이 %s야" % _pct(F.hp)
    if F.hp < 0.5:
        return -1, "체력이 %s야" % _pct(F.hp)
    return 0, None


def body_rest(F):
    """귀환·안전 갈래의 '몸' 점수(체력이 낮을수록 +)."""
    if F.hp is None:
        return 0, None
    if F.hp < 0.3:
        return 2, "체력이 %s야" % _pct(F.hp)
    if F.hp < 0.5:
        return 1, "체력이 %s야" % _pct(F.hp)
    return 0, None


def num_score(n):
    return _clamp(n)


def gold_score(diff):
    return _clamp(diff / 1500.0)


def gold_phrase(diff, who="아이템이"):
    return "%s %s %s" % (who, _g(diff), "앞서" if diff >= 0 else "뒤져")


def add(o, axis, value, phrase=None):
    if value:
        o["s"][axis] = o["s"].get(axis, 0) + value
    if phrase and value:
        o["why"].setdefault(axis, phrase)


def risk_jungle(F):
    """상대 정글 위험: 죽었으면 +1, 위치 모름(30초 넘게)이면 -0.5."""
    if F.enemy_jg is None:
        return 0, None
    if F.enemy_jg.get("isDead"):
        return 1, "상대 정글이 죽어 있어"
    pos, ago, vis = seen(F, F.enemy_jg_id)
    if F.minimap is not None and (pos is None or ago > 30):
        return -0.5, "상대 정글 위치를 몰라"
    return 0, None


# ── 순간들 ────────────────────────────────────────────────────────────────
def m1_recall(F, P):
    """M1 귀환 타이밍(라이너, 3:00 뒤): 체력 35% 밑 또는 300G 넘는 살 것."""
    if F.is_jungle or F.me_dead or F.t < 180 or F.lane is None:
        return None
    if F.since_respawn is not None and F.since_respawn < 25:      # 막 부활 = 기지 안(내 자리 모름, 어림)
        return None
    low = F.hp is not None and F.hp < 0.35
    if not (low or F.buy):
        return None
    soon = [o for o in F.objectives if o["state"] == "wait" and 60 <= o["left_s"] <= 100]
    A = opt("A", "지금 귀환", "safe", F, "base")
    B = opt("B", "웨이브 밀고 귀환", "mid", F, "enemy_tower")
    C = opt("C", "라인에 남기", "mid", F, "lane")
    v, ph = body_rest(F)
    add(A, "body", v, ph)
    add(B, "body", v / 2, ph)
    v, ph = body_fight(F)
    add(C, "body", v, ph)
    if F.buy:
        big = 2 if (F.buy["cost"] or 0) >= 1000 else 1
        ph = "%s 살 골드가 있어" % F.buy["name"]
        add(A, "power", big, ph)
        add(B, "power", big, ph)
        add(C, "power", -1)
    r, ph = risk_jungle(F)
    if r < 0:
        add(B, "risk", r)
        add(A, "risk", -r, "상대 정글 위치를 몰라. 오래 밀면 위험해")
    if F.hp is not None and F.hp < 0.3:
        add(A, "rule", 3, "체력 %s로는 다음 싸움에서 지고 CS도 잃어" % _pct(F.hp))
    elif soon:
        o = min(soon, key=lambda o: o["left_s"])
        add(A, "rule", 3, "%s까지 %d초, 지금 사고 와야 늦지 않아" % (o["name"], round(o["left_s"])))
    elif F.buy and not low:
        add(B, "rule", 3, "%s 살 골드가 찼어. 웨이브를 밀고 가면 CS를 덜 잃어" % F.buy["name"])
    else:
        add(A, "rule", 1, "체력 %s야. 더 버티면 다음 싸움에서 불리해" % _pct(F.hp or 0))
    return card("M1", "귀환 타이밍", [A, B, C])


def m2_respawn(F, P):
    """M2 부활 직전(내가 죽음, 10초 안에 부활)."""
    if not F.me_dead or not (0 < F.my_respawn <= 10):
        return None
    sec = F.my_respawn
    a, b, n = numbers(F, sec)
    cands = [o for o in F.objectives if _soon(o, sec + 30)]
    o = min(cands, key=_spawn_in) if cands else None
    A = opt("A", "정글 돌기" if F.is_jungle else "내 라인 복귀", "safe", F,
            "my_jungle_top" if F.is_jungle else "lane")
    B = opt("B", "%s 쪽 합류" % (o["name"] if o else "팀"), "fight", F, o["key"] if o else "lane")
    C = opt("C", "기지 방어", "safe", F, "base")
    near = enemies_near_base(F)
    add(B, "numbers", num_score(n), "부활하면 %d대%d" % (a, b))
    add(C, "numbers", -num_score(n) if n < 0 else 0, "부활하면 %d대%d" % (a, b))
    if F.our_inhibs_down or near >= 3:
        add(C, "rule", 3, "억제기가 없으면 슈퍼 미니언이 계속 와. 먼저 막아" if F.our_inhibs_down
            else "상대 %d명이 우리 기지 쪽이야. 먼저 막아" % near)
    elif o is not None and _spawn_in(o) <= sec + 30 and n >= 0:
        when = "나와 있고" if o["state"] == "up" else "%d초 뒤인데" % round(_spawn_in(o))
        add(B, "rule", 3, "%s %s %s. 바로 합류해" % (josa(o["name"], ("이", "가")), when,
                                               "숫자가 같아" if n == 0 else "우리가 %d명 많아" % n))
    else:
        add(A, "rule", 2, "급한 목표물이 없어. %s에서 골드·경험치를 챙겨" % ("정글" if F.is_jungle else "라인"))
    return card("M2", "부활 직전", [A, B, C])


def _lane_objective(F):
    """내 라인 쪽 목표물(나와 있는 것). 바텀 -> 용, 탑 -> 유충·전령, 미드 -> 아무거나."""
    keys = {"bot": ("dragon", "elder"), "top": ("grubs", "herald"),
            "mid": ("dragon", "elder", "herald", "grubs")}.get(F.lane, ())
    for k in keys:
        o = obj(F, k)
        if o and o["state"] == "up":
            return o
    return None


def m3_opp_dead(F, P):
    """M3 맞라이너가 죽음(부활 15초 넘게)."""
    if F.is_jungle or F.me_dead or F.opp is None or not F.opp_dead or F.opp_respawn < 15 or F.lane is None:
        return None
    sec = round(F.opp_respawn)
    o = _lane_objective(F)
    A = opt("A", "포탑 치기", "mid", F, "enemy_tower")
    B = opt("B", "귀환해서 아이템", "safe", F, "base")
    C = opt("C", "%s 잡으러 가기" % o["name"] if o else "근처 목표물 돕기", "mid", F, o["key"] if o else "lane")
    v, ph = body_fight(F)
    add(A, "body", v, ph)
    v, ph = body_rest(F)
    add(B, "body", v, ph)
    if F.buy:
        add(B, "power", 1, "%s 살 골드가 있어" % F.buy["name"])
    jg_alive = F.ally_jg is not None and not F.ally_jg.get("isDead")
    if o is not None and jg_alive:
        add(C, "rule", 3, "맞라이너가 %d초 없어. 우리 정글과 %s %s" % (sec, josa(o["name"], ("을", "를")), "잡아"))
    elif F.hp is not None and F.hp < 0.5 and F.buy:
        add(B, "rule", 3, "체력 %s에 %s 살 골드도 있어. 지금 다녀와" % (_pct(F.hp), F.buy["name"]))
    else:
        add(A, "rule", 3, "맞라이너가 %d초 동안 없어. 포탑을 칠 시간이야" % sec)
    return card("M3", "맞라이너 없음", [A, B, C])


def m4_jungle_unseen(F, P):
    """M4 상대 정글이 안 보임(라이너, 2:45~14:00, 20초 넘게)."""
    if F.is_jungle or F.me_dead or F.lane is None or not (165 <= F.t <= 840):
        return None
    if F.enemy_jg is None or F.enemy_jg.get("isDead") or F.minimap is None:
        return None
    pos, ago, vis = seen(F, F.enemy_jg_id)
    if vis or (ago is not None and ago <= 20):
        return None
    mine = LANE_MID[F.lane]
    near = False
    eta = None
    if pos is not None:
        d = _dist(pos, mine)
        eta = max(0, round(d * TRAVEL_S - ago))
        if F.lane == "mid":
            near = _dist(pos, (0.5, 0.5)) <= 0.3
        else:
            other = LANE_MID["bot" if F.lane == "top" else "top"]
            near = d < _dist(pos, other)
    A = opt("A", "계속 밀기", "fight", F, "enemy_tower")
    B = opt("B", "포탑 쪽에서 CS만", "safe", F, "my_tower")
    C = opt("C", "와드 놓고 밀기", "mid", F, "lane")
    where = zone_word(F, pos) if pos is not None else None
    if pos is not None and ago <= 40 and near:
        add(B, "rule", 3, "상대 정글을 %s %s에서 봤어. %s" % (
            _ago_ko(ago), where, "벌써 왔을 수 있어" if eta == 0 else "%d초면 여기 와" % eta))
    elif pos is not None and ago <= 30 and not near:
        add(A, "rule", 3, "상대 정글을 %s 반대쪽에서 봤어. 지금은 밀어도 돼" % _ago_ko(ago))
    else:
        last = "마지막: %s %s" % (_ago_ko(ago), where) if pos is not None else "아직 못 봄"
        if F.has_control_ward:
            add(C, "rule", 2, "상대 정글 위치 모름(%s). 와드부터 놓자" % last)
        else:
            add(B, "rule", 2, "상대 정글 위치 모름(%s). 모를 땐 안전하게" % last)
    v, ph = body_fight(F)
    add(A, "body", v, ph)
    return card("M4", "상대 정글 안 보임", [A, B, C])


def _value_rank(F, keys):
    """목표물 순서: swing(잡으면 − 뺏기면) 큰 순. swing 이 없으면 용 > 전령 > 유충."""
    base = {"dragon": 3, "herald": 2, "grubs": 1}
    rows = [o for o in F.objectives if o["key"] in keys]
    return sorted(rows, key=lambda o: (-(o.get("swing_up", 0) - o.get("swing_down", 0)), -base.get(o["key"], 0)))


def _soul_phrase(F, key):
    if key != "dragon":
        return None
    if F.drakes.get(F.enemy_team, 0) == SOUL_AT - 1:
        return "이번 용을 뺏기면 상대 영혼이야"
    if F.drakes.get(F.team, 0) == SOUL_AT - 1:
        return "이번 용을 잡으면 우리 영혼이야"
    return None


def m7_objective(F, P):
    """M7 목표물 곧 나옴(용·유충·전령, 60초 안 또는 나와 있음)."""
    cands = [o for o in _value_rank(F, ("dragon", "herald", "grubs")) if _soon(o, 60)]
    if not cands:
        return None
    o = cands[0]
    sec = _spawn_in(o)
    a, b, n = numbers(F, sec + 10)
    if o["state"] == "up" and o.get("up_for", 0) > 90 and n < 1:
        return None          # 오래 나와 있던 목표물은 숫자가 앞설 때만 다시 말한다
    diff = F.team_gold_diff
    name = o["name"]
    other = "top" if side_of(OBJ_POS[o["key"]]) == "bot" else "bot"
    A = opt("A", "모여서 %s 잡기" % name, "fight", F, o["key"])
    B = opt("B", "반대쪽 포탑·캠프", "mid", F, "enemy_jungle_" + other)
    C = opt("C", "내주고 라인 정리", "safe", F, "lane")
    dead = b < len(F.enemies)
    add(A, "numbers", num_score(n), ("상대 %d명이 죽어 있어 지금 %d대%d" % (len(F.enemies) - b, a, b)) if dead
        else "그때 %d대%d" % (a, b))
    add(C, "numbers", -num_score(n) if n < 0 else 0, "그때 %d대%d" % (a, b))
    add(A, "power", gold_score(diff), gold_phrase(diff, "팀 아이템이"))
    add(C, "power", -gold_score(diff) if diff < 0 else 0, gold_phrase(diff, "팀 아이템이"))
    soul = _soul_phrase(F, o["key"])
    if soul:
        add(A, "value", 2, soul)
    elif len(cands) > 1 and o.get("swing_up") is not None:
        add(A, "value", 1, "지금 걸린 것 중 %s 가장 커" % josa(name, ("이", "가")))
    v, ph = body_fight(F)
    add(A, "body", v, ph)
    title = "%s 나와 있음" % name if o["state"] == "up" else "%s 곧 나옴" % name
    if n >= 0 and diff >= -1500:
        rule = soul or (("상대 %d명이 죽어 있어 지금 %d대%d" % (len(F.enemies) - b, a, b)) if dead
                        else "숫자가 같고 아이템도 밀리지 않아. 먼저 자리 잡아")
        add(A, "rule", 3, rule)
    elif n <= -2 or diff < -3000:
        add(C, "rule", 3, "%d대%d로는 %s 싸움을 못 이겨. 라인을 챙겨" % (a, b, name) if n <= -2
            else "%s. 붙으면 진다" % gold_phrase(diff, "팀 아이템이"))
    else:
        add(B, "rule", 2, "정면으로 붙기엔 조금 밀려. 반대쪽에서 그만큼 챙겨")
    return card("M7", title, [A, B, C])


def m8_ahead(F, P):
    """M8 숫자 우위(적 2명 넘게 죽음, 부활 20초 넘게)."""
    if F.me_dead:
        return None
    long_dead = [_respawn(e) for e in F.enemies if e.get("isDead") and _respawn(e) >= 20]
    k = len(long_dead)
    if k < 2:
        return None
    least = round(min(long_dead))
    baron, drag = obj(F, "baron"), obj(F, "dragon") or obj(F, "elder")
    up = next((o for o in (baron, drag, obj(F, "herald"), obj(F, "grubs")) if o and o["state"] == "up"), None)
    if up is not None:
        A = opt("A", "%s 치기" % up["name"], "fight", F, up["key"])
    else:      # 나온 목표물이 없으면 상대 정글 캠프(내 라인 쪽 절반)
        A = opt("A", "상대 정글 캠프 먹기", "mid", F,
                "enemy_jungle_" + ("bot" if F.lane == "bot" else "top"))
    B = opt("B", "가까운 포탑 밀기", "mid", F, "enemy_tower")
    C = opt("C", "귀환", "safe", F, "base")
    opts = [A, B, C]
    v, ph = body_fight(F)
    add(A, "body", v, ph)
    add(B, "body", v, ph)
    v, ph = body_rest(F)
    add(C, "body", v, ph)
    if baron is not None and up is baron and (k >= 3 or least >= 40):
        add(A, "rule", 3, "상대 %d명이 %d초 동안 없어. 바론 잡을 시간이 충분해" % (k, least))
    elif up is not None and up is not baron:
        add(A, "rule", 3, "상대 %d명이 없어. %s 안전하게 잡아" % (k, josa(up["name"], ("을", "를"))))
    elif F.hp is not None and F.hp < 0.3:
        add(C, "rule", 3, "체력 %s야. 숫자가 앞서도 혼자 죽으면 끝이야" % _pct(F.hp))
    else:
        add(B, "rule", 3, "상대 %d명이 %d초 동안 없어. 포탑을 밀 시간이야" % (k, least))
    return card("M8", "숫자 우위 %d대%d" % numbers(F)[:2], opts)


def m9_behind(F, P):
    """M9 숫자 열세(우리 2명 넘게 죽음, 부활 15초 넘게, 나는 살아 있음)."""
    if F.me_dead:
        return None
    long_dead = [p for p in F.allies if p.get("isDead") and _respawn(p) >= 15]
    if len(long_dead) < 2:
        return None
    a, b, n = numbers(F)
    one = enemies_one_side(F)
    lane = F.lane or "mid"
    A = opt("A", "포탑 밑에서 CS만", "safe", F, "my_tower", lane)
    away = "bot" if one == "top" else "top"
    B = opt("B", "반대쪽 라인 정리", "safe", F, "lane", away if one else lane)
    C = opt("C", "목표물 다투기", "fight", F, "dragon" if side_of(LANE_MID[lane]) == "bot" else "baron")
    add(C, "rule", -9)       # 열세에선 싸움 갈래를 ★로 안 고른다
    add(C, "numbers", num_score(n))
    if one is not None:
        add(B, "rule", 3, "상대 %d명이 모두 %s에 있어. 반대쪽 라인을 챙겨" % (b, "위" if one == "top" else "아래"))
    else:
        add(A, "rule", 3, "%d대%d로 싸우면 거의 진다. 동료가 살아날 때까지 버텨" % (a, b))
    return card("M9", "숫자 열세 %d대%d" % (a, b), [A, B, C])


def _new_big(F, P, mine=True):
    """이번에 새로 생긴 큰 아이템 id (없으면 None). 처음 보는 판(P 없음)이면 안 센다."""
    if P is None:
        return None
    now, before = (F.my_items, P.my_items) if mine else (F.opp_items, P.opp_items)
    if not mine and (F.opp is None or P.opp is None or F.opp.get("championName") != P.opp.get("championName")):
        return None
    for iid in now:
        if iid not in (before or []) and (F.item_cost(iid) or 0) >= BIG_ITEM_G:
            return iid
    return None


def m10_my_power(F, P):
    """M10 내 힘 오름(내가 먼저 6레벨, 큰 아이템 완성)."""
    if F.is_jungle or F.me_dead or F.opp is None or P is None or F.lane is None:
        return None
    lv6 = P.level < 6 <= F.level and F.opp_level <= 5
    item = _new_big(F, P)
    if not (lv6 or item):
        return None
    lane_diff = F.my_item_gold - F.opp_item_gold + (F.level - F.opp_level) * 300
    A = opt("A", "맞라이너와 싸움 걸기", "fight", F, "lane")
    B = opt("B", "다른 라인 돕기", "mid", F, "lane", {"top": "mid", "mid": "bot", "bot": "mid"}[F.lane])
    C = opt("C", "계속 CS", "safe", F, "lane")
    v, ph = body_fight(F)
    add(A, "body", v, ph)
    add(A, "power", gold_score(lane_diff), gold_phrase(lane_diff, "맞라이너보다"))
    hp_ok = F.hp is None or F.hp > 0.6
    if lv6:
        once, title = "M10:lv6", "내가 먼저 6레벨"
        if F.opp_dead:
            add(B, "rule", 3, "맞라이너가 없어. 궁극기로 다른 라인을 도와")
        elif hp_ok:
            add(A, "rule", 3, "궁극기가 있는 쪽이 이 레벨에서 제일 세. 상대는 아직 %d레벨" % F.opp_level)
        else:
            add(C, "rule", 2, "체력 %s로는 걸기 어려워. CS를 챙기며 기회를 봐" % _pct(F.hp))
    else:
        name = F.item_name(item)
        once, title = "M10:item:%d" % item, "%s 완성" % name
        if F.opp_dead:
            add(B, "rule", 3, "맞라이너가 없어. 새 아이템으로 다른 라인을 도와")
        elif hp_ok and lane_diff >= 0:
            add(A, "rule", 3, "%s 완성. 맞라이너보다 %s 앞서" % (name, _g(lane_diff)))
        else:
            add(C, "rule", 2, "%s 샀지만 아직 맞라이너보다 %s 뒤져" % (josa(name, ("을", "를")), _g(lane_diff)))
    return card("M10", title, [A, B, C], once=once)


def m11_opp_power(F, P):
    """M11 상대 힘 오름(맞라이너가 먼저 6레벨, 큰 아이템 완성)."""
    if F.is_jungle or F.me_dead or F.opp is None or P is None or F.lane is None or F.opp_dead:
        return None
    lv6 = (P.opp_level or 0) < 6 <= F.opp_level and F.level <= 5
    item = _new_big(F, P, mine=False)
    if not (lv6 or item):
        return None
    A = opt("A", "안전하게 CS", "safe", F, "my_tower")
    B = opt("B", "귀환해서 맞추기", "safe", F, "base")
    C = opt("C", "정글 부르기", "mid", F, "lane")
    if lv6:
        once, title, why = "M11:lv6", "상대가 먼저 6레벨", "상대만 궁극기가 있어. 지금 싸우면 진다"
    else:
        name = F.item_name(item)
        once, title = "M11:item:%d" % item, "상대 %s 완성" % name
        why = "상대가 %s 샀어. 지금 싸우면 진다" % josa(name, ("을", "를"))
    if F.buy:
        add(B, "rule", 3, "%s 살 골드가 있어. 사 와서 맞서" % F.buy["name"])
        add(A, "rule", 1, why)
    else:
        add(A, "rule", 3, why)
    return card("M11", title, [A, B, C], once=once)


def m13_base(F, P):
    """M13 우리 기지 위험(우리 억제기 깨짐, 또는 적 3명 넘게 우리 기지 근처에 보임)."""
    if F.me_dead:
        return None
    near = enemies_near_base(F)
    fresh = [x for x in F.our_inhibs_down if F.t - x[2] <= 60]
    if not fresh and near < 3:
        return None
    a, b, n = numbers(F)
    A = opt("A", "기지로 돌아가 방어", "safe", F, "base")
    away = {"top": "bot", "bot": "top"}.get(fresh[-1][1] if fresh else "mid", F.lane or "top")
    B = opt("B", "다른 라인 밀어 맞바꾸기", "mid", F, "enemy_tower", away)
    C = opt("C", "내 웨이브만 정리", "mid", F, "lane")
    add(A, "numbers", -num_score(n) if n < 0 else 0, "지금 %d대%d" % (a, b))
    add(B, "numbers", num_score(n) if n > 0 else 0, "지금 %d대%d" % (a, b))
    if n <= 0:
        add(A, "rule", 3, "억제기가 없으면 슈퍼 미니언이 계속 와. 먼저 막아" if fresh
            else "상대 %d명이 우리 기지 쪽이야. %d대%d라 막아야 해" % (near, a, b))
    elif n >= 2:
        add(B, "rule", 3, "지금 %d대%d. 다른 라인을 밀어 맞바꿔" % (a, b))
    else:
        add(C, "rule", 2, "숫자가 비슷해. 웨이브만 정리하고 합류해")
    once = "M13:inhib:%s" % fresh[-1][2] if fresh else None
    return card("M13", "우리 기지 위험", [A, B, C], once=once, confirm=1 if fresh else 2)


def m14_baron(F, P):
    """M14 바론 나옴. 막 나왔을 때(60초 안)나 칠 기회가 생겼을 때만 말한다."""
    baron = obj(F, "baron")
    if baron is None or baron["state"] != "up":
        return None
    a, b, n = numbers(F)
    jg_dead = F.enemy_jg is not None and F.enemy_jg.get("isDead")
    long40 = [e for e in F.enemies if e.get("isDead") and _respawn(e) >= 40]
    chance = (jg_dead or len(long40) >= 2) and a >= 4
    if baron.get("up_for", 0) > 60 and not chance:
        return None
    diff = F.team_gold_diff
    drag = obj(F, "dragon") or obj(F, "elder")
    A = opt("A", "바론 치기", "fight", F, "baron")
    B = opt("B", "바론 시야 잡고 기다리기", "mid", F, "baron")
    C = opt("C", "다른 곳(포탑·용)", "safe", F, drag["key"] if drag and drag["state"] == "up" else "enemy_tower")
    add(A, "numbers", num_score(n), "지금 %d대%d" % (a, b))
    add(A, "power", gold_score(diff), gold_phrase(diff, "팀 아이템이"))
    r, ph = risk_jungle(F)
    add(A, "risk", r, ph)
    if chance:
        add(A, "rule", 3, "상대 정글이 없어서 강타로 뺏길 걱정이 없어" if jg_dead
            else "상대 %d명이 %d초 동안 없어. 바론 칠 시간이 있어" % (
                len(long40), round(min(_respawn(e) for e in long40))))
    elif diff > 0:
        add(B, "rule", 3, "%s. 시야를 잡고 상대가 오게 해" % gold_phrase(diff, "팀 아이템이"))
    else:
        add(C, "rule", 3, "상대 다섯이 다 살아 있어. 치다 뒤를 잡힌다" if b == 5
            else "%s. 바론 말고 다른 곳을 챙겨" % gold_phrase(diff, "팀 아이템이"))
    return card("M14", "바론 나옴", [A, B, C])


def m15_elder(F, P):
    """M15 장로 드래곤(나와 있음 또는 60초 안)."""
    el = obj(F, "elder")
    if not _soon(el, 60):
        return None
    sec = _spawn_in(el)
    a, b, n = numbers(F, sec + 10)
    baron = obj(F, "baron")
    baron_up = baron is not None and baron["state"] == "up"
    A = opt("A", "장로 싸움", "fight", F, "elder")
    B = opt("B", "내주고 기지 방어", "safe", F, "base")
    opts = [A, B]
    if baron_up:
        opts.append(opt("C", "바론과 맞바꾸기", "mid", F, "baron"))
    add(A, "numbers", num_score(n), "그때 %d대%d" % (a, b))
    if n >= -1:
        add(A, "rule", 3, "지금 %d대%d. 장로를 잡으면 끝낼 수 있어" % (a, b) if n >= 1
            else "장로를 내주면 체력 낮은 사람이 바로 죽어 기지가 밀린다")
    elif baron_up and enemies_one_side(F) == "bot":
        add(opts[2], "rule", 3, "상대가 모두 아래에 있어. 바론과 맞바꿔")
    else:
        add(B, "rule", 3, "%d대%d로는 장로 싸움을 못 이겨. 기지에서 막아" % (a, b))
    title = "장로 드래곤 나옴" if el["state"] == "up" else "장로 드래곤 곧 나옴"
    return card("M15", title, opts)


MOMENTS = (m9_behind, m13_base, m15_elder, m14_baron, m7_objective, m8_ahead, m2_respawn,
           m3_opp_dead, m1_recall, m4_jungle_unseen, m10_my_power, m11_opp_power)


def evaluate(F, P=None):
    """지금 맞는 순간 카드 후보 전부(우선순위 높은 순). 잡음 막기는 Coach 가 한다."""
    if F is None or F.t < START_S:
        return []
    out = []
    for fn in MOMENTS:
        c = fn(F, P)
        if c is not None:
            out.append(c)
    out.sort(key=lambda c: -c["prio"])
    return out


# ── 잡음 막기 ────────────────────────────────────────────────────────────
class Coach:
    """한 번에 카드 한 장. step() 을 API 주기(1초)마다 부른다. 시각은 게임 시각(초)을 쓴다."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.card = None           # 지금 띄운 카드
        self.shown_at = None
        self.false_since = None    # 조건이 끝난 시각
        self.star_changes = 0
        self.streak = {}           # 순간 -> 연속으로 맞은 횟수
        self.closed_at = {}        # 순간 -> 닫힌 시각(다시 뜨기 대기)
        self.used_once = set()     # 한 번만 뜨는 사건 카드
        self.pending = {}          # 순간 -> 처음 밀린 시각
        self.prev = None           # 지난 Facts
        self.respawn_t = None
        self.ev_count = None
        self.hp_hist = []
        self.last_t = None
        self.clock = (None, None)  # (마지막 게임 시각, 그때 monotonic) — 멈춤 알아보기

    # 상태 덧붙이기 ------------------------------------------------------
    def observe(self, F):
        """Facts 에 지난 상태가 있어야 아는 값(부활 뒤 지난 시간)을 붙인다."""
        if self.last_t is not None and F.t < self.last_t - 5:
            self.reset()                        # 새 판(시각이 거꾸로 감)
        P = self.prev
        if P is not None and P.me_dead and not F.me_dead:
            self.respawn_t = F.t
        F["since_respawn"] = None if self.respawn_t is None else F.t - self.respawn_t
        return P

    def _fighting(self, F):
        if F.hp is not None:
            self.hp_hist = [(t, h) for t, h in self.hp_hist if F.t - t <= 2.0] + [(F.t, F.hp)]
            if max(h for _, h in self.hp_hist) - F.hp > FIGHT_HP_DROP:
                return True
        return bool(F.fight)

    def _close(self, t):
        if self.card is not None:
            self.closed_at[self.card["moment"]] = t
        self.card = self.shown_at = self.false_since = None
        self.star_changes = 0

    def _open(self, c, t):
        self.card = dict(c)
        self.shown_at = t
        self.false_since = None
        self.star_changes = 0
        self.pending.pop(c["moment"], None)
        if c.get("once"):
            self.used_once.add(c["once"])

    def _eligible(self, c, t):
        m = c["moment"]
        if self.streak.get(m, 0) < c["confirm"]:
            return False
        if c.get("once") and c["once"] in self.used_once:
            return False
        closed = self.closed_at.get(m)
        return closed is None or t - closed >= COOLDOWN.get(m, COOLDOWN_S)

    def step(self, F, cands):
        """이번 주기에 보일 카드(dict, 'dim' 붙음) 또는 None."""
        t = F.t
        ev = len(F.events or [])
        event_now = self.ev_count is not None and ev != self.ev_count
        self.ev_count = ev
        fighting = self._fighting(F)
        by_m = {c["moment"]: c for c in cands}
        for m in list(self.streak):
            if m not in by_m:
                self.streak[m] = 0
        for m in by_m:
            self.streak[m] = self.streak.get(m, 0) + 1
        for m in list(self.pending):
            if m not in by_m:
                self.pending.pop(m)

        # 1) 띄운 카드 갱신·닫기
        if self.card is not None:
            m = self.card["moment"]
            cur = by_m.get(m)
            if cur is not None:
                self.false_since = None
                self._refresh(cur, event_now)
            elif self.false_since is None:
                self.false_since = t
            age = t - self.shown_at
            if age >= HOLD_MAX or (self.false_since is not None and t - self.false_since >= LINGER_S
                                   and age >= HOLD_MIN):
                self._close(t)

        # 2) 새 카드(싸움 중엔 새 카드 금지)
        ready = [c for c in cands if self._eligible(c, t)]
        if not fighting:
            if self.card is not None:
                top = next((c for c in ready if c["prio"] > self.card["prio"]), None)
                if top is not None:                 # 더 급한 카드가 오면 바로 바꾼다
                    self._close(t)
                    self._open(top, t)
            if self.card is None:
                for c in ready:
                    first = self.pending.get(c["moment"])
                    if first is not None and t - first > PENDING_S:
                        continue                     # 너무 오래 밀렸다: 버린다(아래에서 처리)
                    self._open(c, t)
                    break
        # 밀린 카드 기록·버리기
        for c in ready:
            m = c["moment"]
            if self.card is not None and self.card["moment"] == m:
                continue
            first = self.pending.setdefault(m, t)
            if t - first > PENDING_S:
                self.pending.pop(m)
                self.closed_at[m] = t
                if c.get("once"):
                    self.used_once.add(c["once"])
        self.prev = F
        self.last_t = t
        if self.card is None:
            return None
        out = dict(self.card)
        out["dim"] = fighting
        return out

    def _refresh(self, cur, event_now):
        """같은 순간의 새 계산으로 글·점수를 고친다. ★는 한 카드에서 한 번만, 2점 넘게 앞설 때(사건이면 바로)."""
        old = self.card["star"]
        new = cur["star"]
        keys = {o["key"] for o in cur["options"]}
        if new != old and old in keys:
            score = {o["key"]: total(o) for o in cur["options"]}
            if event_now or (self.star_changes == 0 and score[new] - score[old] >= CHANGE_MARGIN):
                self.star_changes += 1
            else:
                new = old
        self.card = dict(cur, star=new, reason=reason(cur["options"], new) if new in keys else cur["reason"])


# ── 입구 ────────────────────────────────────────────────────────────────
COACH = Coach()


def public(c):
    """화면에 넘길 모양: 점수·내부 값은 뺀다."""
    if c is None:
        return None
    return {"moment": c["moment"], "title": c["title"], "star": c["star"], "reason": c["reason"],
            "dim": bool(c.get("dim")),
            "options": [{k: o[k] for k in ("key", "label", "target", "target_pos") if k in o}
                        for o in c["options"]]}


def tick(dd, data, view=None, snap=None, coach=None, mono=None):
    """viewmodel 이 매초 부르는 입구. 띄울 카드(public 모양) 또는 None."""
    coach = coach or COACH
    F = facts(dd, data, view, snap)
    if F is None:
        return None
    mono = time.monotonic() if mono is None else mono
    last = coach.clock
    if last[0] == F.t and last[1] is not None and mono - last[1] > STALE_S:
        return None                              # 게임 시각이 3초 넘게 멈춤(일시 정지·API 낡음)
    if last[0] != F.t:
        coach.clock = (F.t, mono)
    P = coach.observe(F)
    return public(coach.step(F, evaluate(F, P)))
