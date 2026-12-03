from __future__ import annotations

import json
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


def next_purchase(dd, build, owned_ids):
    for entry in build.get("items") or []:
        if not owns(dd, owned_ids, entry["id"]):
            return entry
    return None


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
    entry = next_purchase(dd, build, owned)
    if entry is None:
        lines.append("  추천 아이템 다 샀음. 남는 돈은 제어 와드랑 물약에 쓸 것")
    else:
        cost = dd.item_cost(entry["id"])
        short = cost - gold
        progress = "살 수 있음" if short <= 0 else "%dG 더 모아야 함" % short
        lines.append(
            "  %s %dG — 지금 %dG, %s" % (dd.item_name(entry["id"]), cost, gold, progress)
        )
        if entry.get("note"):
            lines.append("  (%s)" % entry["note"])

    lines.append("상대")
    enemy_list = liveclient.enemies(data, player.get("team"))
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
