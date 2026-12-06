"""곳곳 표시 층(widgets/hud_overlay.py)에 줄 자료. Qt 를 쓰지 않아 서버·시험에서 그대로 돈다.

OP.GG 데스크톱 오버레이처럼 정보를 한 창에 모으지 않고 관련 HUD 옆에 뿌린다. 여기서는 숫자만 만든다.
자료는 라이엇 공식 Live Client API(allgamedata)와 화면 읽기(snap)뿐이다. 게임 메모리는 안 본다.
상대 소환사 주문·궁극기 쿨다운은 라이엇 정책으로 금지라 만들지 않는다.
"""
from __future__ import annotations

import json
import os
import re

import buildlogic
import liveclient
from mmgrade import MAP, PRIOR   # 미니맵 정답 채점이 쓰는 맵 단위 -> 미니맵(0~1) 변환과 같은 것을 쓴다

HERE = os.path.dirname(os.path.abspath(__file__))
CONTROL_WARD = 2055
INHIB_RESPAWN = 300.0          # 억제기는 부서지고 5분 뒤 다시 선다
ROLES = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY")

# 소환사의 협곡 맵 단위 좌표(라이엇 match-v5 타임라인과 같은 단위, y 가 위로).
# 둥지는 몬스터가 서는 자리, 억제기는 건물 자리. 미니맵 위 글자를 놓을 때만 쓴다.
PITS = {
    "dragon": (9866, 4414),
    "baron": (5007, 10471),
    "herald": (5007, 10471),   # 전령·공허 유충은 바론 둥지에서 나온다
    "grubs": (5007, 10471),
}
INHIBS = {     # (주인 팀, 라인) -> 억제기 자리
    ("ORDER", "top"): (1171, 3571), ("ORDER", "mid"): (3203, 3208), ("ORDER", "bot"): (3452, 1236),
    ("CHAOS", "top"): (11261, 13676), ("CHAOS", "mid"): (11598, 11667), ("CHAOS", "bot"): (13604, 11316),
}

_CACHE = {}


def _load_json(name):
    if name not in _CACHE:
        try:
            with open(os.path.join(HERE, "data", name), encoding="utf-8") as f:
                _CACHE[name] = json.load(f)
        except (OSError, ValueError):
            _CACHE[name] = None
    return _CACHE[name]


def world_to_minimap(x, y):
    """맵 단위 -> 미니맵 상자 안 비율(0~1, 왼쪽 위 0,0). mmgrade.PRIOR 와 같은 직선 변환."""
    ax, bx, ay, by = PRIOR
    return ax * x + bx, ay * y + by


# ── 아이템 골드 ────────────────────────────────────────────────────────────
def item_gold(dd, player):
    """가진 아이템 값의 합(데이터 드래곤 gold.total × 개수). 공식 API 는 남의 골드를 안 주므로
    OP.GG 와 같이 '아이템 골드'로 견준다."""
    total = 0
    for it in player.get("items") or []:
        try:
            total += dd.item_cost(int(it.get("itemID") or 0)) * max(1, int(it.get("count") or 1))
        except (TypeError, ValueError):
            continue
    return total


def pair_lanes(allies, enemies):
    """같은 라인끼리 짝짓는다. position 이 비어 있으면(일반 게임 등) 남은 사람을 목록 순서대로 잇는다."""
    pairs, left_a, left_e = [], list(allies), list(enemies)
    for role in ROLES:
        a = next((p for p in left_a if p.get("position") == role), None)
        e = next((p for p in left_e if p.get("position") == role), None)
        if a is not None and e is not None:
            pairs.append((a, e))
            left_a.remove(a)
            left_e.remove(e)
    for a, e in zip(left_a, left_e):
        pairs.append((a, e))
    return pairs


def gold_compare(dd, data, my_team):
    allies = [p for p in data.get("allPlayers") or [] if p.get("team") == my_team]
    enemies = liveclient.enemies(data, my_team)
    ally_sum = sum(item_gold(dd, p) for p in allies)
    enemy_sum = sum(item_gold(dd, p) for p in enemies)
    lanes = [{"ally": {"champ": dd.champion_id_from_player(a), "gold": item_gold(dd, a)},
              "enemy": {"champ": dd.champion_id_from_player(e), "gold": item_gold(dd, e)}}
             for a, e in pair_lanes(allies, enemies)]
    return {"ally_side": "blue" if my_team == "ORDER" else "red",
            "ally": ally_sum, "enemy": enemy_sum, "diff": ally_sum - enemy_sum, "lanes": lanes}


# ── 회복·치유 감소 아이템 ───────────────────────────────────────────────────
def _plain(text):
    return re.sub(r"<[^>]+>", "", text or "")


def item_kind(dd, item_id, rules):
    """'heal' / 'antiheal' / None. 규칙은 data/hud_heal_rules.json 에 적어 두었다."""
    it = dd.items.get(str(item_id)) or {}
    tags = set(it.get("tags") or [])
    desc = _plain(it.get("description"))
    if any(p in desc for p in rules.get("antiheal_patterns") or []):
        return "antiheal"
    if int(item_id) in set(rules.get("heal_extra_ids") or []):
        return "heal"
    if tags & set(rules.get("heal_tags") or []) and not tags & set(rules.get("heal_skip_tags") or []):
        return "heal"
    return None


def heal_info(dd, data, my_team, rules=None):
    """상대가 가진 회복 아이템 수, 우리 편이 가진 치유 감소 아이템 수."""
    rules = rules if rules is not None else (_load_json("hud_heal_rules.json") or {})
    enemy_heal = ally_anti = 0
    for p in data.get("allPlayers") or []:
        mine = p.get("team") == my_team
        for it in p.get("items") or []:
            kind = item_kind(dd, it.get("itemID") or 0, rules)
            n = max(1, int(it.get("count") or 1))
            if kind == "heal" and not mine:
                enemy_heal += n
            elif kind == "antiheal" and mine:
                ally_anti += n
    return {"enemy_heal": enemy_heal, "ally_antiheal": ally_anti}


# ── 실시간 스탯 ──────────────────────────────────────────────────────────
def _bench_at(table, minute, key):
    """분 단위 중앙값을 사이 분은 직선으로 잇는다. 표 끝을 넘으면 끝값."""
    keys = sorted(int(k) for k in table)
    if not keys:
        return None
    m = min(max(minute, keys[0]), keys[-1])
    lo = max(k for k in keys if k <= m)
    hi = min(k for k in keys if k >= m)
    a, b = table[str(lo)][key], table[str(hi)][key]
    return a if hi == lo else a + (b - a) * (m - lo) / (hi - lo)


def live_stats(dd, data, player, bench=None):
    """내 분당 CS·분당 골드와 에메랄드~다이아 같은 자리 중앙값.

    공식 API 는 내 지금 골드(currentGold)와 CS(10 단위로 오름)만 준다. 번 골드 합계는 없으므로
    '가진 아이템 값 + 지금 골드'로 어림한다. 판 소모품·팔아 버린 아이템은 빠져 실제보다 조금 낮게 나온다.
    """
    now = liveclient.game_time(data)
    if now is None or now < 60:
        return None
    minute = now / 60.0
    cs = int(((player.get("scores") or {}).get("creepScore")) or 0)
    earned = item_gold(dd, player) + liveclient.current_gold(data)
    out = {"minute": int(minute), "cs_min": cs / minute, "gold_min": earned / minute,
           "avg_cs_min": None, "avg_gold_min": None, "vs": "vs 에메·다이아"}
    bench = bench if bench is not None else _load_json("benchmark.json")
    table = ((bench or {}).get("roles") or {}).get(player.get("position") or "")
    if table:
        out["avg_cs_min"] = _bench_at(table, minute, "cs") / minute
        out["avg_gold_min"] = _bench_at(table, minute, "gold") / minute
    return out


# ── 제어 와드 ────────────────────────────────────────────────────────────
def control_wards(dd, data, my_team):
    """상대마다 가진 제어 와드 수와, 죽어 있으면 부활까지 초(게임 점수판에도 나오는 값)."""
    rows = []
    for p in liveclient.enemies(data, my_team):
        n = sum(max(1, int(it.get("count") or 1)) for it in p.get("items") or []
                if int(it.get("itemID") or 0) == CONTROL_WARD)
        left = p.get("respawnTimer")
        dead = bool(p.get("isDead")) and isinstance(left, (int, float)) and left > 0
        rows.append({"champ": dd.champion_id_from_player(p), "wards": n,
                     "dead_s": int(round(left)) if dead else None})
    return rows


# ── 스킬 점수 ────────────────────────────────────────────────────────────
def skill_point(data):
    """찍을 스킬 점수가 남았나: 챔피언 레벨 > 찍은 랭크 합."""
    lv = liveclient.my_level(data)
    return lv > 0 and lv > sum(liveclient.ability_ranks(data).values())


# ── 미니맵 타이머 ─────────────────────────────────────────────────────────
def _pp(x):
    return "%+d%%p" % round(x * 100)


def objective_marks(objectives):
    """viewmodel 이 계산한 목표물(용·바론 …) -> 미니맵에 놓을 글자.
    기다리는 중이면 m:ss, 나와 있으면 시간 없이 이길 확률 변화만."""
    out = []
    for obj in objectives or []:
        where = PITS.get(obj.get("key"))
        if where is None:
            continue
        mark = {"key": obj["key"], "pos": world_to_minimap(*where), "state": obj.get("state"),
                "text": None, "swing": None}
        if obj.get("state") == "wait" and obj.get("left_s") is not None:
            mark["text"] = buildlogic.mmss(obj["left_s"])
        elif obj.get("state") != "up":
            continue
        if obj.get("swing_up") is not None:
            mark["swing"] = _pp(obj["swing_up"])
        out.append(mark)
    return out


def inhib_key(name):
    """억제기 이름 -> (주인 팀, 'top'|'mid'|'bot'), 모르면 None.

    이름이 두 꼴로 온다.
    - 라이엇 문서 예시: 'Barracks_T2_R1' (T1 파랑·T2 빨강, L 위·C 가운데·R 아래)
    - 협곡 실제 판(winprob 작업 12-06 확인): 'Inhib_TChaos_L1_…' (TOrder/TChaos). 라인 숫자는 포탑 이름과 같다고
      보고 L2 위·L1 가운데·L0 아래로 읽는다(tests/check_winprob.py LANE). 억제기에서 이 숫자를 직접 본 기록은 아직 없다.
    """
    name = name or ""
    team = ("ORDER" if re.search(r"_T(Order|1)(_|$)", name) else
            "CHAOS" if re.search(r"_T(Chaos|2)(_|$)", name) else None)
    if name.startswith("Barracks_"):
        m = re.search(r"_([LCR])\d*(_|$)", name)
        lane = {"L": "top", "C": "mid", "R": "bot"}.get(m.group(1)) if m else None
    else:
        m = re.search(r"_L([012])(_|$)", name)
        lane = {"2": "top", "1": "mid", "0": "bot"}.get(m.group(1)) if m else None
    return (team, lane) if team and lane else None


def inhib_marks(data):
    """부서진 억제기마다 다시 설 때까지 m:ss. 'InhibRespawned' 사건이 오면 지운다."""
    now = liveclient.game_time(data)
    ev = liveclient.events(data)
    if now is None or ev is None:
        return []
    down = {}
    for e in sorted(ev, key=lambda e: e.get("EventTime") or 0):
        if e.get("EventName") == "InhibKilled":
            key = inhib_key(e.get("InhibKilled"))
            if key:
                down[key] = e.get("EventTime") or 0
        elif e.get("EventName") == "InhibRespawned":
            down.pop(inhib_key(e.get("InhibRespawned")), None)
    out = []
    for key, t in sorted(down.items()):
        left = t + INHIB_RESPAWN - now
        if left > 0:
            out.append({"key": "%s_%s" % key, "pos": world_to_minimap(*INHIBS[key]),
                        "text": buildlogic.mmss(left)})
    return out


def build(dd, data, view, snap=None):
    """곳곳 표시 층 자료 한 묶음. 내가 안 보이면 None."""
    player = liveclient.me(data)
    if player is None:
        return None
    team = player.get("team")
    nxt = [view["next_item"]] if view.get("next_item") else []
    nxt += view.get("then_items") or []
    snap = snap or {}
    return {
        "gold": gold_compare(dd, data, team),
        "heal": heal_info(dd, data, team),
        "stats": live_stats(dd, data, player),
        "wards": control_wards(dd, data, team),
        "skill_point": skill_point(data),
        "next_skill": view.get("next_skill"),
        "next_items": [i["id"] for i in nxt[:3]],
        "objectives": objective_marks(view.get("objectives")),
        "inhibs": inhib_marks(data),
        "anchors": snap.get("anchors"),
        "frame_size": snap.get("frame_size"),
    }
