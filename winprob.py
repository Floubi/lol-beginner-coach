"""지금 이길 확률과 '무엇을 잡으면 몇 % 오르나'.

왜: 초보는 지금 이기고 있는지, 드래곤과 바론 중 무엇이 더 큰지 모른다. 게임 AI 들이 쓰는
'가치 함수'(OpenAI Five 가 경기 중 띄우던 승률)를 실제 솔랭 타임라인으로 학습해 같은 걸 보여 준다.

특징은 공식 라이브 API(2999)에서 똑같이 계산할 수 있는 것만 쓴다. 골드 총액은 라이브에 적 정보가
없어서 쓰지 않고, 대신 양 팀 아이템 값(라이브에 보임)을 쓴다. 모델은 로지스틱 회귀라 넘파이도 필요 없다.
학습: ~/projects/lol-coach/winprob-20261206/train.py → winprob_model.json
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "data", "winprob_model.json")

BARON_BUFF_S = 180.0
ELDER_BUFF_S = 150.0
INHIB_RESPAWN_S = 300.0
SOUL_AT = 4

# 특징 이름(모두 ORDER(100) - CHAOS(200)). 순서는 모델 파일과 같아야 한다.
BASE = ["kills", "levels", "cs", "items_k", "towers", "inhibs_down", "dragons", "soul",
        "elder_on", "baron_on", "barons", "heralds", "grubs", "atakhan", "dead"]


def _vector(f):
    """기본 특징 + 시간에 따라 무게가 바뀌게 '특징 x 시간' 을 붙인다(20분 킬과 35분 킬은 값이 다르다)."""
    tn = f["t"] / 30.0
    v = [tn]
    for k in BASE:
        v.append(f[k])
        v.append(f[k] * tn)
    return v


def feature_names():
    names = ["t"]
    for k in BASE:
        names += [k, k + "*t"]
    return names


def _empty(t):
    f = {k: 0.0 for k in BASE}
    f["t"] = t / 60.0
    return f


def _objective_feats(f, objs, t):
    """objs: [(시각, 얻은 팀 +1/-1, 종류, 세부)] 에서 목표물 특징을 채운다."""
    drag = {1: 0, -1: 0}
    for te, side, kind, sub in objs:
        if te > t:
            continue
        if kind == "dragon":
            if sub == "ELDER":
                if t - te <= ELDER_BUFF_S:
                    f["elder_on"] += side
            else:
                drag[side] += 1
                f["dragons"] += side
        elif kind == "baron":
            f["barons"] += side
            if t - te <= BARON_BUFF_S:
                f["baron_on"] += side
        elif kind == "herald":
            f["heralds"] += side
        elif kind == "grub":
            f["grubs"] += side
        elif kind == "atakhan":
            f["atakhan"] += side
        elif kind == "tower":
            f["towers"] += side
        elif kind == "inhib":
            if t - te < INHIB_RESPAWN_S:
                f["inhibs_down"] += side
    f["soul"] = (1 if drag[1] >= SOUL_AT else 0) - (1 if drag[-1] >= SOUL_AT else 0)
    # 팀별 원소 드래곤 수(모델 입력은 아님): '이번 드래곤이 영혼인가' 를 가릴 때 쓴다
    f["drag_o"], f["drag_c"] = drag[1], drag[-1]
    return f


# ---------------------------------------------------------------- 라이브 API(2999)

_DRAGON_LIVE = {"Elder": "ELDER"}


def _building_owner(name):
    """건물 이름에서 주인 팀: ORDER +1, CHAOS -1, 모르면 0."""
    if "_TOrder" in name or "_T1_" in name or "Barracks_T1" in name:
        return 1
    if "_TChaos" in name or "_T2_" in name or "Barracks_T2" in name:
        return -1
    return 0


def features_from_live(data, item_cost):
    """data: /liveclientdata/allgamedata. item_cost(item_id)->골드. ORDER 기준 특징(dict) 또는 None."""
    gd = data.get("gameData") or {}
    t = gd.get("gameTime")
    players = data.get("allPlayers") or []
    # 양 팀 5명씩일 때만: 한쪽이 덜 보이면 합계 차이가 그대로 '크게 지는 중' 으로 읽힌다(연습 자료 2:5 에서 0%)
    sides = [p.get("team") for p in players]
    if t is None or sides.count("ORDER") != 5 or sides.count("CHAOS") != 5:
        return None
    f = _empty(t)
    team_of = {}
    for p in players:
        s = 1 if p.get("team") == "ORDER" else -1
        for k in ("riotId", "riotIdGameName", "summonerName"):
            if p.get(k):
                team_of[p[k]] = s
                team_of[p[k].split("#")[0]] = s
        sc = p.get("scores") or {}
        f["kills"] += s * (sc.get("kills") or 0)
        f["levels"] += s * (p.get("level") or 0)
        f["cs"] += s * (sc.get("creepScore") or 0) / 100.0
        f["items_k"] += s * sum(item_cost(it.get("itemID")) * (it.get("count") or 1)
                                for it in p.get("items") or []) / 1000.0
        f["dead"] += s * (1 if p.get("isDead") else 0)
    objs = []
    for e in (data.get("events") or {}).get("Events") or []:
        te, name = e.get("EventTime"), e.get("EventName")
        if te is None:
            continue
        side = team_of.get(e.get("KillerName") or "")
        if name in ("TurretKilled", "InhibKilled"):
            # 'Turret_TChaos_L1_P3_…'(협곡) / 'Turret_T2_L_03_A'(칼바람): 깨진 건물 주인의 반대 팀이 얻는다.
            # 죽인 게 미니언이어도 건물 이름으로 가린다.
            owner = _building_owner(e.get(name) or "")
            if owner:
                objs.append((te, -owner, "tower" if name == "TurretKilled" else "inhib", None))
        elif side is None:
            continue
        elif name == "DragonKill":
            objs.append((te, side, "dragon", _DRAGON_LIVE.get(e.get("DragonType"), "ELEMENTAL")))
        elif name == "BaronKill":
            objs.append((te, side, "baron", None))
        elif name == "HeraldKill":
            objs.append((te, side, "herald", None))
        elif name == "HordeKill":
            objs.append((te, side, "grub", None))
        elif name == "AtakhanKill":
            objs.append((te, side, "atakhan", None))
    return _objective_feats(f, objs, t)


# ---------------------------------------------------------------- 타임라인(학습용)

# 레벨별 기본 부활 시간(초). 라이브는 실제 respawnTimer 를 주므로 학습 쪽 근사에만 쓴다.
_BRW = [6, 6, 8, 8, 10, 12, 16, 21, 26, 32.5, 35, 37.5, 40, 42.5, 45, 47.5, 50, 52.5]


def _respawn(level, t):
    m = t / 60.0
    tif = 0.0 if m < 15 else min(0.5, (m - 15) * 0.0142)
    return _BRW[max(1, min(18, level)) - 1] * (1 + tif)


_MONSTER = {"DRAGON": "dragon", "BARON_NASHOR": "baron", "RIFTHERALD": "herald",
            "HORDE": "grub", "ATAKHAN": "atakhan"}


class TimelineGame:
    """fetch_timelines.py 가 줄인 경기 하나. at(t) 로 그 시각 특징을 낸다."""

    def __init__(self, g, item_cost):
        self.g = g
        self.frames = g["frames"]
        objs, deaths = [], []
        inv = {pid: [] for pid in range(1, 11)}
        self.inv_steps = []   # (시각, pid, 그때 아이템 값)
        for e in g["events"]:
            ty, te = e["ty"], e["t"]
            if ty == "ELITE_MONSTER_KILL" and e.get("monsterType") in _MONSTER:
                side = 1 if e.get("killerTeamId") == 100 else -1
                sub = "ELDER" if e.get("monsterSubType") == "ELDER_DRAGON" else None
                objs.append((te, side, _MONSTER[e["monsterType"]], sub))
            elif ty == "BUILDING_KILL":
                side = 1 if e.get("teamId") == 200 else -1   # teamId = 건물을 잃은 팀
                kind = "tower" if e.get("buildingType") == "TOWER_BUILDING" else "inhib"
                objs.append((te, side, kind, None))
            elif ty == "CHAMPION_KILL" and e.get("victimId"):
                deaths.append((te, e["victimId"], e.get("killerId") or 0))
            elif ty in ("ITEM_PURCHASED", "ITEM_SOLD", "ITEM_DESTROYED", "ITEM_UNDO"):
                pid = e.get("participantId")
                if pid not in inv:
                    continue
                if ty == "ITEM_PURCHASED":
                    inv[pid].append(e.get("itemId"))
                elif ty in ("ITEM_SOLD", "ITEM_DESTROYED"):
                    if e.get("itemId") in inv[pid]:
                        inv[pid].remove(e["itemId"])
                else:
                    if e.get("beforeId") in inv[pid]:
                        inv[pid].remove(e["beforeId"])
                    if e.get("afterId"):
                        inv[pid].append(e["afterId"])
                self.inv_steps.append((te, pid, sum(item_cost(i) for i in inv[pid])))
        self.objs = objs
        self.deaths = deaths

    def _frame(self, t):
        best = self.frames[0]
        for fr in self.frames:
            if fr["t"] <= t:
                best = fr
        return best

    def at(self, t):
        f = _empty(t)
        fr = self._frame(t)
        lv = {}
        for k, (level, cs, _gold) in fr["p"].items():
            pid = int(k)
            s = 1 if pid <= 5 else -1
            lv[pid] = level
            f["levels"] += s * level
            f["cs"] += s * (cs // 10 * 10) / 100.0     # 라이브 creepScore 는 10 단위로만 오른다
        val = {}
        for te, pid, v in self.inv_steps:
            if te <= t:
                val[pid] = v
        for pid, v in val.items():
            f["items_k"] += (1 if pid <= 5 else -1) * v / 1000.0
        for te, victim, killer in self.deaths:
            if te > t:
                continue
            s = 1 if victim > 5 else -1          # 상대가 죽으면 ORDER 킬
            f["kills"] += s
            if t - te < _respawn(lv.get(victim, 1), te):
                f["dead"] += -s                  # dead 는 ORDER 죽은 수 - CHAOS 죽은 수
        return _objective_feats(f, self.objs, t)


# ---------------------------------------------------------------- 예측

class WinProb:
    def __init__(self, path=MODEL_PATH):
        with open(path, encoding="utf-8") as fh:
            m = json.load(fh)
        if m["features"] != feature_names():
            raise ValueError("모델 특징 순서가 코드와 다름")
        self.w, self.b = m["coef"], m["intercept"]
        self.mu, self.sd = m["mean"], m["std"]
        self.meta = m.get("meta", {})

    def order_p(self, f):
        v = _vector(f)
        z = self.b + sum(w * (x - mu) / sd for w, x, mu, sd in zip(self.w, v, self.mu, self.sd))
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))

    def p(self, f, my_team):
        po = self.order_p(f)
        return po if my_team == "ORDER" else 1.0 - po

    def what_if(self, f, my_team, keys):
        """keys 의 목표물을 우리 팀이 잡으면 / 상대가 잡으면 확률이 몇 %p 바뀌나. [(key, +up, -down)]"""
        s = 1 if my_team == "ORDER" else -1
        base = self.p(f, my_team)
        out = []
        for key in keys:
            gain = _apply(f, key, s)
            loss = _apply(f, key, -s)
            if gain is None:
                continue
            out.append((key, self.p(gain, my_team) - base, self.p(loss, my_team) - base))
        return out


def _apply(f, key, side):
    g = dict(f)
    if key == "dragon":
        g["dragons"] += side
        mine = g.get("drag_o" if side > 0 else "drag_c", 0)
        if mine + 1 == SOUL_AT:          # 이번이 그 팀 4번째면 영혼까지 얻는다
            g["soul"] += side
    elif key == "elder":
        g["elder_on"] += side
    elif key == "baron":
        g["barons"] += side
        g["baron_on"] += side
    elif key == "herald":
        g["heralds"] += side
    elif key == "grubs":
        g["grubs"] += 3 * side
    elif key == "atakhan":
        g["atakhan"] += side
    elif key == "tower":
        g["towers"] += side
    elif key == "kill":
        g["kills"] += side
        g["dead"] -= side
    else:
        return None
    return g
