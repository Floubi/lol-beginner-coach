from __future__ import annotations

import collections
import json
import math
import os

import champselect
import liveclient
from constants import POSITION_KO

try:
    import hudfuse
except ImportError:          # 화면 읽기 조각이 없어도 오버레이는 그대로 돈다
    hudfuse = None

DRAGON_FIRST_SPAWN = 300.0
DRAGON_RESPAWN = 300.0
ELDER_RESPAWN = 360.0      # 영혼이 나온 뒤 장로 드래곤(첫 장로·다음 장로 모두 6분)
SOUL_AT = 4
BARON_FIRST_SPAWN = 1200.0
BARON_RESPAWN = 360.0

# Data Dragon records no recipe link for the support quest upgrades
# (세계 지도집 -> 룬 나침반 -> 세계의 결실 -> 완성형), so owning a later stage cannot be
# detected by walking `from`. Treat the whole chain as one build step.
SUPPORT_QUEST_ITEMS = {3865, 3866, 3867, 3869, 3870, 3871, 3876, 3877}


def load_builds(build_dir):
    builds = {}
    for name in os.listdir(build_dir):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(build_dir, name), encoding="utf-8") as f:
            data = json.load(f)
        builds[name[: -len(".json")]] = data
    return builds


def load_threats(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)




def runes_for_position(build, position):
    """자리가 정해졌고 그 자리 룬이 있으면 그걸 쓴다. 없으면 대표 룬.
    라이엇 공식 추천은 같은 챔피언도 라인마다 룬이 다르다(럭스 미드 vs 서폿)."""
    per = build.get("runes_by_position") or {}
    ko = POSITION_KO.get((position or "").upper())
    if ko and ko in per:
        entry = per[ko]
        return entry.get("runes") or build.get("runes"), entry.get("spells") or build.get("spells")
    return build.get("runes"), build.get("spells")


def for_position(build, position):
    """그 자리 아이템 순서(items_by_position)·스킬 순서(skill_order_by_position)가 있으면 그걸로 바꾼 사본.
    없으면 그대로. 같은 챔피언도 라인마다 사는 게 다르다(럭스 미드 vs 서폿)."""
    build = build or {}
    ko = POSITION_KO.get((position or "").upper())
    items = (build.get("items_by_position") or {}).get(ko) if ko else None
    sk = (build.get("skill_order_by_position") or {}).get(ko) if ko else None
    if not items and not (sk and sk.get("enough")):
        return build
    b = dict(build)
    if items:
        b["items"] = items
    if sk and sk.get("enough"):
        b["skill_order"] = sk
    return b


SKILL_LEVEL_UP_R = (6, 11, 16)
# 궁극기를 1레벨부터 찍거나(형태 바꾸는 챔피언) 기본 스킬처럼 올리는 챔피언은 '지금 찍을 스킬'을 안 낸다.
# 우디르는 R 도 기본 스킬이라 Q·W·E 순서가 틀리고, 아펠리오스는 스킬을 안 찍는다 → 순서 줄도 안 냄.
SKILL_NO_NEXT = {"Jayce", "Elise", "Nidalee", "Karma", "Udyr", "Aphelios"}
SKILL_NO_ORDER = {"Udyr", "Aphelios"}


def skill_keys(build):
    """먼저 올릴 순서(['Q','E','W'])와 1~3레벨 순서. 표본이 모자라면 (None, None)"""
    sk = (build or {}).get("skill_order") or {}
    if not sk.get("enough") or (build or {}).get("champion_id") in SKILL_NO_ORDER:
        return None, None
    return (sk.get("max") or {}).get("keys"), (sk.get("first3") or {}).get("keys")


def next_skill(build, champ_level, ranks):
    """지금 찍을 스킬. ranks = {'Q':1,'W':0,'E':1,'R':0}. 찍을 점수가 없거나 순서를 모르면 None.
    규칙: 기본 스킬 k+1랭크는 레벨 2k+1부터(최대 5), R 은 6·11·16. 1~3레벨은 많이 찍는 첫 세 순서대로."""
    order, first3 = skill_keys(build)
    if not order or not champ_level or build.get("champion_id") in SKILL_NO_NEXT:
        return None
    lv = int(champ_level)
    spent = sum(int(ranks.get(k) or 0) for k in "QWER")
    if spent >= lv:
        return None
    r_allowed = sum(1 for x in SKILL_LEVEL_UP_R if lv >= x)
    if int(ranks.get("R") or 0) < r_allowed:
        return "R"
    can = lambda k: int(ranks.get(k) or 0) < min(5, (lv + 1) // 2)       # noqa: E731
    if spent < 3 and first3 and len(first3) > spent and first3[spent] in "QWE" and can(first3[spent]):
        return first3[spent]
    for k in order:
        if can(k):
            return k
    return None


def skill_order_line(build):
    order, first3 = skill_keys(build)
    if not order:
        return None
    return "스킬: %s 먼저 올림 (1~3레벨 %s)" % (" > ".join(order), " → ".join(first3 or []))


def build_for(builds, champion_id):
    return builds.get(champion_id) or builds.get("_default") or {}


def threat_line(dd, threats, champion_id, build):
    name = dd.champion_name(champion_id) if champion_id else "모르는 챔피언"
    tips = (build or {}).get("enemy_tips") or {}
    text = tips.get(champion_id) or threats.get(champion_id) or threats["_default"]
    return "  %s — %s" % (name, text)


def is_starter(dd, item_id):
    """시작 아이템(도란 3종·수확의 낫·서폿템·정글 펫 등): 라인/정글 표시, 소모품 아님, 500골드 이하, 더 커지지 않음."""
    tags = dd.item_tags(item_id)
    return (("Lane" in tags or "Jungle" in tags) and "Consumable" not in tags
            and 0 < dd.item_cost(item_id) <= 500 and not dd.item_into(item_id))


def purchase_status(dd, item_id, owned_ids, gold):
    """(남은 값, 지금 살 부품) — 가진 부품은 상점처럼 빼고 센다.

    남은 값: 가진 부품을 뺀 실제로 더 내야 할 골드. 존야(3250)를 팔목 보호대·큰 지팡이와 함께 가졌으면 450.
    지금 살 부품: 남은 값이 지금 골드보다 크면, 아직 없는 부품 중 지금 살 수 있는 가장 비싼 것 (id, 값). 없으면 None.
    """
    pool = [int(i) for i in owned_ids or []]
    parts_left = []

    def walk(i, depth):
        if depth and i in pool:
            pool.remove(i)
            return 0
        parts = dd.item_components(i) if depth < 5 else []
        rest = dd.item_cost(i) - sum(dd.item_cost(p) for p in parts)
        left = rest + sum(walk(p, depth + 1) for p in parts)
        if depth:
            parts_left.append((left, i))
        return left

    left = walk(int(item_id), 0)
    part = None
    if left > gold:
        fit = [x for x in parts_left if 0 < x[0] <= gold]
        if fit:
            cost, pid = max(fit)
            part = (pid, cost)
    return left, part


def owns(dd, owned_ids, item_id):
    item_id = int(item_id)
    if item_id in SUPPORT_QUEST_ITEMS:
        return bool(SUPPORT_QUEST_ITEMS & set(owned_ids))
    for owned in owned_ids:
        if _contains(dd, owned, item_id, 0):
            return True
    return False


def _contains(dd, owned_id, item_id, depth):
    if owned_id == item_id:
        return True
    if depth > 4:
        return False
    return any(_contains(dd, part, item_id, depth + 1) for part in dd.item_components(owned_id))


# ---- 다음에 살 것: 그때그때 고르기 (12-03) ----
# 자료는 builds/_itemplan.json (lol-builds merge_overlay.py 가 만듦, 한국 에메랄드·다이아 솔로 랭크).
STARTER_UNTIL = 120.0   # 2분이 지나면 시작 아이템은 안 보여 준다. 판 뒤에도 '도란 사라'고 다시 뜨지 않게
PATH_MIN = 2            # 같은 코어 조합 경기가 이보다 적으면 조건을 줄여 다시 센다. 검증 경기로 고름(1:54.1% 2:53.2% 5:50.6%), 한 판짜리 이상한 빌드는 피하려고 2
SIT_MAX = 2             # 상대 조합 대응 아이템은 한 번에 2개까지만 끼워 넣는다
BASIC_BOOTS = 1001
STARTED_SHARE = 0.5     # 부품으로 이만큼(값의 비율) 이미 냈으면 '시작한 아이템'으로 보고 먼저 끝내게 한다


def _is_boots(dd, item_id):
    """2단계 신발만. 기본 장화(1001)는 신발 고른 걸로 치지 않는다."""
    return int(item_id) != BASIC_BOOTS and "Boots" in dd.item_tags(item_id)


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


def _odds(tg, me, enemies):
    """(이 판 상대일 때 살 확률, 보통 상대일 때 살 확률)"""
    base = tg["intercept"] + tg["me"][me]
    return (_sigmoid(base + sum(tg.get("enemy", {}).get(k, 0.0) for k in enemies)),
            _sigmoid(base + tg["avg_enemy"]))


def boots_odds(dd, plan, champ_id, position, enemy_ids):
    """2단계 신발(판금·헤르메스 등 상황 모델이 있는 것)마다 이 판 상대일 때 고수가 살 확률. {id: p}

    평소 신발이 이 중 하나면 확률이 높은 쪽으로 바꾼다. 규칙 문턱(0.4)을 못 넘어도 둘 중 고르기는 됨:
    lol-builds eval_boots.py 시험 경기 1,765명에서 평소 신발 71.0% → 높은 쪽 73.7% 적중.
    """
    sit = (plan or {}).get("situational") or {}
    if not champ_id or not position:
        return {}
    me = "%s|%s" % (champ_id.lower(), position.upper())
    enemies = [e.lower() for e in enemy_ids or [] if e]
    out = {}
    for k, tg in (sit.get("targets") or {}).items():
        if tg.get("boots") and me in tg.get("me", {}) and BASIC_BOOTS in dd.item_components(int(k)):
            out[int(k)] = _odds(tg, me, enemies)[0]
    return out


def situational_picks(dd, plan, champ_id, position, enemy_ids):
    """상대 조합 때문에 고수들이 평소보다 확실히 더 사는 아이템.

    situational.py 로 배운 계수: 이 판 확률 ≥ min_prob 이고 '보통 상대'일 때보다 min_gain 이상 높을 때만.
    돌려주는 것: [{id, label, why, boots, group, p_now, p_avg}] 차이 큰 순.
    """
    sit = (plan or {}).get("situational") or {}
    if not champ_id or not position:
        return []
    rule = sit.get("rule") or {}
    t, d = rule.get("min_prob", 0.4), rule.get("min_gain", 0.15)
    me = "%s|%s" % (champ_id.lower(), position.upper())
    enemies = {e.lower(): e for e in enemy_ids or [] if e}
    out = []
    for tg in (sit.get("targets") or {}).values():
        if me not in tg.get("me", {}):
            continue          # 이 챔피언+자리 경기가 학습에 없으면 모른다
        coef = {k: tg.get("enemy", {}).get(k, 0.0) for k in enemies}
        p_now, p_avg = _odds(tg, me, enemies)
        if p_now < t or p_now - p_avg < d:
            continue
        if tg["kind"] == "group":
            item = (tg.get("pick") or {}).get(me)
            group = set(tg.get("group_items") or []) | ({item} if item else set())
        else:
            item = tg["items"][0]
            group = set(tg["items"])
        if not item:
            continue
        top = [enemies[k] for k, v in sorted(coef.items(), key=lambda kv: -kv[1]) if v > 0.05][:2]
        names = "·".join(dd.champion_name(c) for c in top) or "조합"
        why = "상대에 %s 있으면 고수 %d%%가 삼 (보통 판 %d%%)" % (
            names, round(p_now * 100), round(p_avg * 100))
        out.append({"id": int(item), "label": tg["label"], "why": why, "boots": bool(tg.get("boots")),
                    "group": group, "p_now": p_now, "p_avg": p_avg})
    out.sort(key=lambda r: r["p_avg"] - r["p_now"])
    return out


def _next_core(paths, have, blocked):
    """내가 가진 코어 조합(have)과 같은 고수 경기에서 다음에 가장 많이 산 코어.

    1) 처음 산 코어 |have|개가 have 와 같은 경기 → 그다음 코어
    2) 모자라면 have 를 다 가진 경기 → have 밖에서 처음 산 코어
    경기 수가 PATH_MIN 미만이면 None.
    """
    k = len(have)
    for strict in (True, False):
        cnt = collections.Counter()
        for path, n in paths:
            if strict:
                if len(path) > k and set(path[:k]) == have:
                    cnt[path[k]] += n
            elif have <= set(path):
                nxt = next((i for i in path if i not in have), None)
                if nxt is not None:
                    cnt[nxt] += n
        for i in list(cnt):
            if i in blocked:
                del cnt[i]
        if sum(cnt.values()) >= PATH_MIN:
            return cnt.most_common(1)[0][0], sum(cnt.values())
    return None


def plan_items(dd, build, owned_ids, game_time=None, enemy_ids=(), champ_id=None, position=None,
               plan=None, count=3):
    """지금 상황에서 다음에 살 아이템 count 개. [{id, note, why, source}]

    - 산 것은 빠진다. 시작 아이템은 STARTER_UNTIL 전·안 가졌을 때만.
    - 코어 순서는 고수 경로를 따른다(내가 실제로 산 코어 조합 기준). 경로 자료가 없으면 빌드 순서.
    - 상대 조합 대응: 확실한 것만 끼워 넣거나, 같이 안 사는 아이템과 바꿔 넣는다.
    - 부품으로 값의 절반 이상을 이미 냈으면 그 아이템을 맨 앞에(시작한 것 먼저 끝내기).
    source: start / boots / path / base / situational / started
    """
    owned = [int(i) for i in owned_ids or []]
    owned_set = set(owned)
    base = build.get("items") or []
    pos_ko = POSITION_KO.get((position or "").upper())
    plan = plan or {}
    paths = ((plan.get("paths") or {}).get((champ_id or "").lower()) or {}).get(pos_ko) or []
    if build.get("provenance") != "official":
        paths = []        # 손으로 다듬은 빌드(가렌 등 6명)는 그 순서를 지킨다. 상대 조합 대응만 더한다
    universe = {i for p, _n in paths for i in p}
    excl = {frozenset(p) for p in plan.get("exclusive") or []}
    notes = plan.get("notes") or {}
    base_note = {int(e["id"]): e for e in base}
    has_boots = any(_is_boots(dd, i) for i in owned)

    def note(i):
        e = base_note.get(i)
        return (e.get("note") if e else "") or notes.get(str(i), "")

    def clashes(i, others):
        return any(frozenset((i, o)) in excl for o in others)

    def is_core(i):
        # 경로 자료가 있으면 거기 나온 전설템, 없으면 비싼 것(2000골드 이상)
        return i in universe if universe else dd.item_cost(i) >= 2000

    # 빌드 목록을 시작 아이템 / 신발 / 코어로 나눈다. 첫 코어·신발 앞에 있는 싼 것이 시작 아이템
    starters, boots, cores_base, boots_after = [], None, [], 0
    for e in base:
        i = int(e["id"])
        if _is_boots(dd, i) or i == BASIC_BOOTS:
            if boots is None:
                boots, boots_after = i, len(cores_base)
        elif not cores_base and boots is None and not is_core(i):
            starters.append(i)
        else:
            cores_base.append(i)

    out = []
    # 2분 전이고, 시작 아이템을 아직 하나도 안 가졌을 때만(도란의 검을 샀는데 도란의 방패를 또 권하지 않게)
    early = (game_time is None or game_time < STARTER_UNTIL) and not any(is_starter(dd, i) for i in owned)
    for i in starters:
        if early and not owns(dd, owned, i):
            out.append({"id": i, "note": note(i), "why": "", "source": "start"})

    # 이미 산 코어(완성템 그대로 가진 것만)
    have = {i for i in owned if i in universe or i in cores_base}
    picks = [p for p in situational_picks(dd, plan, champ_id, position, enemy_ids)
             if not (p["group"] & owned_set) and not clashes(p["id"], owned_set)]

    # 코어 순서 정하기: 가진 조합에서 출발해 한 개씩 늘려 간다
    cores, virtual = [], set(have)
    while len(cores) < count + SIT_MAX:
        blocked = {i for i in universe | set(cores_base)
                   if i in virtual or owns(dd, owned, i) or clashes(i, virtual)}
        got = _next_core(paths, virtual, blocked) if paths else None
        if got:
            i, src = got[0], "path"
        else:
            i = next((c for c in cores_base if c not in blocked), None)
            src = "base"
            if i is None and paths:
                # 늦은 판: 가진 조합과 같은 경기도, 빌드 목록도 다 떨어지면 이 챔피언+자리 고수가 가장 많이 산 남은 코어
                pop = collections.Counter()
                for path, n in paths:
                    pop.update({c: n for c in path if c not in blocked})
                i = pop.most_common(1)[0][0] if pop else None
                src = "path"
            if i is None:
                break
        cores.append({"id": i, "note": note(i), "why": "", "source": src})
        virtual.add(i)

    # 상대 조합 대응
    inserted, boots_pick = 0, None
    for p in picks:
        if p["boots"]:
            if not has_boots:
                boots = p["id"]
                boots_pick = p
            continue
        if inserted >= SIT_MAX:
            continue
        entry = {"id": p["id"], "note": note(p["id"]), "why": p["why"], "source": "situational"}
        at = 0 if have else min(1, len(cores))
        same = next((k for k, c in enumerate(cores) if c["id"] == p["id"]), None)
        if same is not None:
            cores.pop(same)
        else:
            clash = next((k for k, c in enumerate(cores) if frozenset((c["id"], p["id"])) in excl), None)
            if clash is not None:
                cores.pop(clash)
        cores.insert(min(at + inserted, len(cores)), entry)
        inserted += 1

    if boots is not None and boots_pick is None and not has_boots:
        odds = boots_odds(dd, plan, champ_id, position, enemy_ids)
        best = max(odds, key=odds.get) if boots in odds else boots
        if best != boots and odds[best] > odds[boots]:
            boots_pick = {"why": "이 상대면 고수가 %s보다 이걸 더 삼 (%d%% 대 %d%%)" % (
                dd.item_name(boots), round(odds[best] * 100), round(odds[boots] * 100))}
            boots = best
    if boots is not None and not has_boots and not owns(dd, owned, boots):
        bp = boots_pick
        b = {"id": boots, "note": note(boots), "why": bp["why"] if bp else "",
             "source": "situational" if bp else "boots"}
        cores.insert(max(0, min(boots_after - len(have), len(cores))), b)

    # 시작한 것 먼저 끝내기: 부품으로 값의 절반 이상을 이미 냈으면 그 아이템이 맨 앞(고수도 거의 그렇게 산다:
    # 12-03 재생 시험에서 아트록스가 갈라진 하늘 부품을 다 모았는데 쇼진의 창을 권했고, 실제로는 갈라진 하늘을 샀다)
    started = []
    for i in universe | set(cores_base) | {p["id"] for p in picks}:
        cost = dd.item_cost(i)
        if cost < 2000 or owns(dd, owned, i) or clashes(i, owned_set) or _is_boots(dd, i):
            continue
        left, _ = purchase_status(dd, i, owned, 0)
        if cost - left >= cost * STARTED_SHARE:
            started.append((left, i))
    if started:
        left, i = min(started)
        k = next((k for k, c in enumerate(cores) if c["id"] == i), None)
        entry = cores.pop(k) if k is not None else {"id": i, "note": note(i)}
        entry = dict(entry, source="started", why="부품을 이미 모았음. %dG만 더 내면 완성" % left)
        cores = [c for c in cores if frozenset((c["id"], i)) not in excl]
        cores.insert(0, entry)
    out += cores
    return out[:count]


def all_item_ids(builds):
    """아이콘을 미리 받아 둘 아이템 전부: 빌드 목록·자리별 목록·고수 경로·상대 대응 아이템."""
    ids = set()
    for b in builds.values():
        for e in b.get("items") or []:
            ids.add(int(e["id"]))
        for lst in (b.get("items_by_position") or {}).values():
            ids.update(int(e["id"]) for e in lst)
    plan = builds.get("_itemplan") or {}
    for per_pos in (plan.get("paths") or {}).values():
        for paths in per_pos.values():
            for path, _n in paths:
                ids.update(path)
    for t in ((plan.get("situational") or {}).get("targets") or {}).values():
        ids.update(t.get("items") or [])
        ids.update((t.get("pick") or {}).values())
    return sorted(ids)


def mmss(seconds):
    seconds = max(0, int(seconds))
    return "%d:%02d" % (seconds // 60, seconds % 60)


def remaining_ko(seconds):
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "%d초 남음" % seconds
    if seconds % 60 == 0:
        return "%d분 남음" % (seconds // 60)
    return "%d분 %d초 남음" % (seconds // 60, seconds % 60)


def rune_lines(dd, runes):
    if not runes:
        return ["  룬 정보 없음"]
    lines = [
        "  주 특성: %s — %s"
        % (dd.rune_name(runes["primary_tree"]), dd.rune_name(runes["keystone"]))
    ]
    picks = [dd.rune_name(r) for r in runes.get("primary_picks") or []]
    if picks:
        lines.append("    " + " / ".join(picks))
    second = [dd.rune_name(r) for r in runes.get("secondary_picks") or []]
    lines.append(
        "  보조 특성: %s — %s" % (dd.rune_name(runes["secondary_tree"]), " / ".join(second))
    )
    shards = runes.get("shards") or []
    if shards:
        lines.append("  능력치: " + " / ".join(shards))
    return lines


def item_order_lines(dd, build):
    lines = []
    for i, entry in enumerate(build.get("items") or [], 1):
        line = "  %d. %s %dG" % (i, dd.item_name(entry["id"]), dd.item_cost(entry["id"]))
        if entry.get("note"):
            line += " — " + entry["note"]
        lines.append(line)
        if entry.get("warning"):
            lines.append("    ⚠ " + entry["warning"])
    return lines or ["  추천 아이템 없음"]


def champ_select_panel(dd, builds, threats, session):
    my_key = champselect.my_champion_key(session)
    my_id = dd.champion_id_from_key(my_key) if my_key else None
    lines = ["[챔피언 선택]"]
    if not my_id:
        lines.append("아직 안 고름")
        lines.append("챔피언 고르면 룬이랑 아이템 순서 뜸")
        return lines
    build = build_for(builds, my_id)
    lines.append("내 챔피언: %s (%s)" % (dd.champion_name(my_id), build.get("role", "역할 미정")))
    if my_id not in builds:
        lines.append("저장된 빌드 없음 — 기본 조언만 보여 줌")
    position = champselect.my_position(session)
    build = for_position(build, position)
    runes, spells = runes_for_position(build, position)
    if position and POSITION_KO.get(position):
        lines.append("배정 라인: %s" % POSITION_KO[position])
    lines.append("룬")
    lines += rune_lines(dd, runes)
    if spells:
        lines.append("  스펠: " + " / ".join(dd.spell_name(i) for i in spells))
    lines.append("아이템 순서")
    lines += item_order_lines(dd, build)
    if skill_order_line(build):
        lines.append(skill_order_line(build))
    enemy_keys = champselect.enemy_champion_keys(session)
    lines.append("상대")
    if not enemy_keys:
        lines.append("  상대 픽 아직 안 보임")
    for key in enemy_keys:
        lines.append(threat_line(dd, threats, dd.champion_id_from_key(key), build))
    return lines


def objective_lines(data):
    now = liveclient.game_time(data)
    event_list = liveclient.events(data)
    if now is None or event_list is None:
        return ["  드래곤: 미확인", "  바론: 미확인"]
    return [
        _objective_line("드래곤", _last_event_time(event_list, "DragonKill"),
                        DRAGON_FIRST_SPAWN, DRAGON_RESPAWN, now),
        _objective_line("바론", _last_event_time(event_list, "BaronKill"),
                        BARON_FIRST_SPAWN, BARON_RESPAWN, now),
    ]


def _last_event_time(event_list, event_name):
    times = [
        e["EventTime"]
        for e in event_list
        if e.get("EventName") == event_name and e.get("EventTime") is not None
    ]
    return max(times) if times else None


def _objective_line(name, last_kill, first_spawn, respawn, now):
    spawn = first_spawn if last_kill is None else last_kill + respawn
    if now >= spawn:
        return "  %s: 지금 나와 있음" % name
    return "  %s: %s에 나옴 (%s)" % (name, mmss(spawn), remaining_ko(spawn - now))


def ingame_panel(dd, builds, threats, data, snap=None):
    player = liveclient.me(data)
    now = liveclient.game_time(data)
    lines = ["[게임 중] %s" % (mmss(now) if now is not None else "시간 미확인")]
    if player is None:
        lines.append("내 캐릭터를 못 찾음 — 관전 중이면 안 뜸")
        return lines
    my_id = dd.champion_id_from_player(player)
    build = build_for(builds, my_id) if my_id else (builds.get("_default") or {})
    build = for_position(build, player.get("position"))
    if my_id and my_id not in builds:
        lines.append("%s 빌드가 없어서 기본 조언만 보여 줌" % dd.champion_name(my_id))
    elif not my_id:
        lines.append("챔피언을 알 수 없어서 기본 조언만 보여 줌")
    gold = liveclient.current_gold(data)
    owned = liveclient.owned_item_ids(player)

    sk = next_skill(build, liveclient.my_level(data), liveclient.ability_ranks(data))
    if sk:
        lines.append("레벨업: %s 찍기" % sk)
    lines.append("다음에 살 것")
    enemy_list = liveclient.enemies(data, player.get("team"))
    plan = plan_items(dd, build, owned, now, [dd.champion_id_from_player(e) for e in enemy_list],
                      my_id, player.get("position"), builds.get("_itemplan"))
    entry = plan[0] if plan else None
    if entry is None:
        lines.append("  추천 아이템 다 샀음. 남는 돈은 제어 와드랑 물약에 쓸 것")
    else:
        cost = dd.item_cost(entry["id"])
        short = cost - gold
        progress = "살 수 있음" if short <= 0 else "%dG 더 모아야 함" % short
        lines.append(
            "  %s %dG — 지금 %dG, %s" % (dd.item_name(entry["id"]), cost, gold, progress)
        )
        if entry.get("why"):
            lines.append("  (%s)" % entry["why"])
        elif entry.get("note"):
            lines.append("  (%s)" % entry["note"])
        if len(plan) > 1:
            lines.append("  그다음: " + " → ".join(dd.item_name(e["id"]) for e in plan[1:]))

    lines.append("상대")
    if not enemy_list:
        lines.append("  상대 정보 없음")
    for enemy in enemy_list:
        lines.append(threat_line(dd, threats, dd.champion_id_from_player(enemy), build))

    lines.append("오브젝트")
    lines += objective_lines(data)
    # 화면 읽기는 **덧붙이기만** 한다. 없으면 빈 목록이라 패널이 그대로 뜬다.
    if hudfuse is not None and snap:
        try:
            lines += hudfuse.screen_lines(snap, now)
        except Exception:
            pass
    return lines


def offline_panel():
    return [
        "[대기]",
        "롤 클라이언트를 찾을 수 없음",
        "롤을 켜고 챔피언 선택이나 게임에 들어가면 자동으로 뜸",
    ]


# Phases where the client is connected but not in champselect or in-game
_LOBBY_PHASES = frozenset({
    "Lobby", "Matchmaking", "ReadyCheck", "GameStart",
    "InProgress", "WaitingForStats", "PreEndOfGame", "EndOfGame",
    "Reconnect",
})


def lobby_panel():
    return [
        "[대기]",
        "게임 준비 중...",
        "챔피언 선택에 들어가면 자동으로 뜸",
    ]


def resolve_panel(dd, builds, threats, live, cs, feed=None):
    data = live.fetch()
    # 화면 읽기가 터져도 패널은 떠야 한다. 초보가 빈 창이나 오류 창을 보면 안 된다.
    snap = None
    if feed is not None:
        try:
            snap = feed.snapshot()
        except Exception:
            snap = None
    if data:
        return "ingame", ingame_panel(dd, builds, threats, data, snap)
    phase = cs.phase()
    if phase == "ChampSelect":
        session = cs.session()
        if session:
            return "champselect", champ_select_panel(dd, builds, threats, session)
    if phase in _LOBBY_PHASES:
        return "lobby", lobby_panel()
    return "offline", offline_panel()
