"""백엔드 자료를 화면이 그리기 좋은 dict 로 바꾼다.

buildlogic 의 패널 함수는 글자 줄을 돌려준다(ui.py 용). 아이콘 화면은 id 가 있어야
그림을 붙일 수 있어서, 같은 백엔드 함수를 불러 구조만 다르게 담는다.
Qt 를 쓰지 않으므로 `python app.py --mock --dump` 로 어디서든 찍어 볼 수 있다.
"""
from __future__ import annotations

import time

import buildlogic
import champselect
import liveclient
from constants import POSITION_KO

try:
    import hudfuse
except ImportError:
    hudfuse = None

try:
    import winprob
except ImportError:
    winprob = None

try:
    import hudlayer
except ImportError:
    hudlayer = None

try:
    import decide
except ImportError:
    decide = None

try:
    import plan
except ImportError:
    plan = None

_WP = []   # 이길 확률 모델(처음 쓸 때 한 번 읽음). 파일이 없으면 [None] 이고 화면에서 그 줄만 빠진다.
WP_SOON_S = 60.0   # 이만큼 안에 나오는 목표물도 '잡으면 몇 %' 를 미리 보여 준다

TEAM_SIZE = 5

CLASS_KO = {
    "Fighter": "전사", "Tank": "탱커", "Mage": "마법사",
    "Assassin": "암살자", "Marksman": "원거리 딜러", "Support": "서포터",
}

OBJECTIVES = (
    ("dragon", "드래곤", "DragonKill",
     buildlogic.DRAGON_FIRST_SPAWN, buildlogic.DRAGON_RESPAWN),
    ("baron", "바론", "BaronKill",
     buildlogic.BARON_FIRST_SPAWN, buildlogic.BARON_RESPAWN),
)


def _champion(dd, champion_id, build):
    c = dd.champions.get(champion_id) or {}
    return {
        "champion_id": champion_id,
        "champion_name": dd.champion_name(champion_id) if champion_id else "모르는 챔피언",
        "role": (build or {}).get("role") or "",
        "class": CLASS_KO.get((c.get("tags") or [None])[0], ""),
    }


def _runes(dd, runes):
    if not runes:
        return None
    named = lambda rid: {"id": rid, "name": dd.rune_name(rid)}
    names = runes.get("shards") or []
    ids = runes.get("shard_ids") or []
    return {
        "primary_tree": named(runes["primary_tree"]),
        "keystone": named(runes["keystone"]),
        "primary_picks": [named(r) for r in runes.get("primary_picks") or []],
        "secondary_tree": named(runes["secondary_tree"]),
        "secondary_picks": [named(r) for r in runes.get("secondary_picks") or []],
        "shards": [{"id": ids[i] if i < len(ids) else None, "name": n}
                   for i, n in enumerate(names)],
    }


def _items(dd, build):
    return [{
        "id": e["id"],
        "name": dd.item_name(e["id"]),
        "cost": dd.item_cost(e["id"]),
        "note": e.get("note") or "",
        "warning": e.get("warning") or "",
    } for e in build.get("items") or []]


def _enemy(dd, threats, champion_id, build):
    tips = (build or {}).get("enemy_tips") or {}
    return {
        "champion_id": champion_id,
        "name": dd.champion_name(champion_id) if champion_id else "모르는 챔피언",
        "tip": tips.get(champion_id) or threats.get(champion_id) or threats["_default"],
    }


def _ago_ko(sec):
    sec = int(round(sec))
    if sec < 60:
        return "%d초 전" % sec
    return "%d분 %d초 전" % (sec // 60, sec % 60) if sec % 60 else "%d분 전" % (sec // 60)


def where_text(m):
    """미니맵 읽기 한 명 -> (글, 지금 보이나). 화면 읽기라 틀릴 수 있어 '마지막으로 본 곳'만 말한다."""
    if m.get("visible"):
        return "미니맵에 보임 · %s" % m.get("zone_ko"), True
    if m.get("ago") is None:
        return "미니맵에서 아직 못 봄", False
    return "%s %s" % (_ago_ko(m["ago"]), m.get("zone_ko")), False


def _names(player):
    out = set()
    for k in ("riotId", "riotIdGameName", "summonerName"):
        if player.get(k):
            out.add(player[k])
            out.add(player[k].split("#")[0])
    return out


def _last_death(event_list, player):
    """이 선수가 마지막으로 죽은 게임 시각(공식 API 사건). 모르면 None."""
    names = _names(player)
    times = [e["EventTime"] for e in event_list or []
             if e.get("EventName") == "ChampionKill" and e.get("VictimName") in names
             and isinstance(e.get("EventTime"), (int, float))]
    return max(times) if times else None


def _attach_minimap(enemies, snap, players=(), event_list=None):
    """상대 줄마다 어디 있는지 붙인다.

    죽음·부활은 공식 API 가 정확히 준다(isDead, respawnTimer, ChampionKill 사건). 그래서 API 가 화면 읽기를 이긴다:
    - 죽어 있으면 미니맵 자리 대신 '죽음 · N초 뒤 부활'
    - 미니맵에서 마지막으로 본 뒤에 죽었으면 그 자리는 이미 틀린 정보다(우물로 갔다). '부활 뒤 아직 못 봄'
    """
    seen = {m["champ"]: m for m in ((snap or {}).get("minimap_enemies") or [])}
    now = (snap or {}).get("game_time")
    for e, p in zip(enemies, players):
        if p.get("isDead"):
            left = p.get("respawnTimer")
            e["where"] = "죽음 · %d초 뒤 부활" % round(left) if isinstance(left, (int, float)) and left > 0 else "죽음"
            e["where_now"] = False
            continue
        m = seen.get(e.get("champion_id"))
        if m is None:
            continue
        died = _last_death(event_list, p)
        if (died is not None and not m.get("visible") and m.get("ago") is not None and now is not None
                and now - m["ago"] < died):
            e["where"], e["where_now"] = "부활 뒤 미니맵에서 아직 못 봄", False
            continue
        e["where"], e["where_now"] = where_text(m)


def roster_for_feed(dd, data):
    """공식 API -> 화면 읽기에 줄 명단 [(챔피언 id, 스킨 번호, 팀)], 내 팀. 내가 안 보이면 None."""
    player = liveclient.me(data)
    if player is None:
        return None
    roster = []
    for p in data.get("allPlayers") or []:
        cid = dd.champion_id_from_player(p)
        if cid and p.get("team"):
            try:
                skin = int(p.get("skinID") or 0)
            except (TypeError, ValueError):
                skin = 0
            roster.append((cid, skin, p["team"]))
    return roster, player.get("team")


def apply_status(applier, session, auto_apply):
    """룬·스펠·아이템 세트 적용 상태.

    none: 적용 기능 없음(연습 자료, lcuwrite 없음) / waiting: 아직 픽 확정 전
    applied: 클라이언트에 들어감 / failed: 여러 번 해도 안 됨 / manual: 자동이 꺼져 있음
    working: 적용하는 중
    """
    if applier is None:
        return "none"
    locked = champselect.my_locked_champion_key(session)
    if not locked:
        return "waiting"
    key = (locked, champselect.my_position(session))
    if getattr(applier, "_done_key", None) == key:
        return "applied"
    if getattr(applier, "_tries", 0) >= getattr(applier, "MAX_TRIES", 3):
        return "failed"
    return "working" if auto_apply else "manual"


def champ_select_view(dd, builds, threats, session, applier=None, auto_apply=True):
    my_key = champselect.my_champion_key(session)
    my_id = dd.champion_id_from_key(my_key) if my_key else None
    position = champselect.my_position(session)
    view = {
        "picked": bool(my_id),
        "position": POSITION_KO.get(position or "", ""),
    }
    enemy_keys = champselect.enemy_champion_keys(session)
    build = buildlogic.for_position(buildlogic.build_for(builds, my_id), position) if my_id else {}
    view["enemies"] = [_enemy(dd, threats, dd.champion_id_from_key(k), build)
                       for k in enemy_keys]
    view["hidden_enemies"] = max(0, TEAM_SIZE - len(enemy_keys))
    if not my_id:
        return view
    runes, spells = buildlogic.runes_for_position(build, position)
    view.update(_champion(dd, my_id, build))
    view.update({
        "has_build": my_id in builds,
        "runes": _runes(dd, runes),
        "spells": [{"id": s, "name": dd.spell_name(s)} for s in spells or []],
        "items": _items(dd, build),
        "skill_line": buildlogic.skill_order_line(build),
        "apply": apply_status(applier, session, auto_apply),
        # 상대 픽이 보이면: 그 조합 때문에 고수들이 평소보다 훨씬 많이 사는 아이템
        "situational": [{"id": p["id"], "name": dd.item_name(p["id"]), "why": p["why"]}
                        for p in buildlogic.situational_picks(
                            dd, builds.get("_itemplan"), my_id, position,
                            [dd.champion_id_from_key(k) for k in enemy_keys])],
    })
    return view


def _objectives(data):
    now = liveclient.game_time(data)
    event_list = liveclient.events(data)
    out = []
    for key, name, event_name, first, respawn in OBJECTIVES:
        row = {"key": key, "name": name, "state": "unknown"}
        if now is not None and event_list is not None:
            kills = [e for e in event_list
                     if e.get("EventName") == event_name and e.get("EventTime") is not None]
            if key == "dragon" and _soul_taken(data, kills):
                # 한 팀이 영혼을 얻으면 그 뒤로는 장로 드래곤만 나온다(6분 뒤, 잡혀도 다시 6분)
                row["name"] = "장로 드래곤"
                respawn = buildlogic.ELDER_RESPAWN
            spawn = max(e["EventTime"] for e in kills) + respawn if kills else first
            if now >= spawn:
                row["state"] = "up"
            else:
                row.update(state="wait", spawn_at=buildlogic.mmss(spawn), left_s=spawn - now,
                           remaining=buildlogic.remaining_ko(spawn - now))
        out.append(row)
    return out


def _wp_model():
    if not _WP:
        try:
            _WP.append(winprob.WinProb() if winprob else None)
        except (OSError, ValueError):
            _WP.append(None)
    return _WP[0]


def _pp(x):
    return "%+d%%p" % round(x * 100)


def _winprob(dd, data, my_team, objectives):
    """이길 확률과, 나와 있거나 곧 나올 목표물마다 '잡으면 / 뺏기면' 몇 %p 바뀌나(objectives 줄에 swing 을 붙임).
    모델이 없거나 특징을 못 만들면 None."""
    model = _wp_model()
    if model is None or my_team not in ("ORDER", "CHAOS"):
        return None
    f = winprob.features_from_live(data, dd.item_cost)
    if f is None or f["t"] < 2.0:      # 2분 전은 정보가 없어 반반이라 띄우지 않는다
        return None
    p = model.p(f, my_team)
    keys = []
    for obj in objectives:
        soon = obj["state"] == "up" or (
            obj["state"] == "wait" and obj.get("left_s") is not None and obj["left_s"] <= WP_SOON_S)
        if soon:
            keys.append("elder" if obj["name"] == "장로 드래곤" else obj["key"])
    swing = {k: (up, down) for k, up, down in model.what_if(f, my_team, keys)}
    for obj in objectives:
        k = "elder" if obj["name"] == "장로 드래곤" else obj["key"]
        if k in swing:
            up, down = swing[k]
            if max(abs(up), abs(down)) >= 0.01:      # 1%p 도 안 바뀌면 굳이 안 띄운다
                obj["swing"] = "잡으면 %s · 뺏기면 %s" % (_pp(up), _pp(down))
                obj["swing_up"], obj["swing_down"] = up, down     # 화면엔 안 띄움(12-06 사용자). 할 일 고르기 재료로 남김
    pct = round(p * 100)
    return {"p": p, "pct": pct, "text": "이길 확률 %d%%" % pct,
            "role": "ok" if pct >= 55 else ("warn" if pct <= 40 else "muted")}


def _soul_taken(data, dragon_kills):
    """한 팀이 원소 드래곤을 SOUL_AT 마리 잡았나. 잡은 사람 이름으로 팀을 가린다."""
    team_of = {}
    for p in data.get("allPlayers") or []:
        for k in ("riotId", "riotIdGameName", "summonerName"):
            if p.get(k):
                team_of[p[k]] = p.get("team")
                team_of[p[k].split("#")[0]] = p.get("team")
    count = {}
    elemental = 0
    for e in dragon_kills:
        if e.get("DragonType") == "Elder":
            return True
        elemental += 1
        side = team_of.get(e.get("KillerName") or "")
        if side:
            count[side] = count.get(side, 0) + 1
    # 이름을 못 맞춰도 3+3 다음 마리는 반드시 영혼
    return max(count.values(), default=0) >= buildlogic.SOUL_AT or elemental >= 2 * buildlogic.SOUL_AT - 1


def _dead_line(player, item):
    """내가 죽어 있을 때 맨 위 한 줄. 죽은 동안은 손이 비고 상점을 쓸 수 있어서 조언이 가장 잘 들어가는 때다.
    살아 있으면 None."""
    if not player.get("isDead"):
        return None
    left = player.get("respawnTimer")
    head = "부활까지 %d초" % round(left) if isinstance(left, (int, float)) and left > 0 else "죽음"
    if item is None:
        return head
    if item["short"] <= 0:
        return "%s · 지금 상점에서 %s 사기" % (head, item["name"])
    if item.get("part"):
        return "%s · 지금 상점에서 %s 사기" % (head, item["part"]["name"])
    return head


def _cooldowns(snap):
    """화면 읽기 쿨다운. 없으면 None (없을 때가 보통이다)."""
    if hudfuse is None or not snap or not snap.get("hud_ok"):
        return None
    out = []
    for key in ("abilities", "spells"):
        for slot, d in sorted((snap.get(key) or {}).items()):
            cd = d.get("cd")
            if cd is not None:
                out.append({"slot": hudfuse.SLOT_KO.get(slot, slot.upper()),
                            "text": hudfuse._fmt(cd), "ready": False})
            elif hudfuse.show_ship(d):
                out.append({"slot": hudfuse.SLOT_KO.get(slot, slot.upper()),
                            "text": "됨", "ready": True})
    return out or None


def ingame_view(dd, builds, threats, data, snap=None):
    player = liveclient.me(data)
    now = liveclient.game_time(data)
    view = {
        "clock": buildlogic.mmss(now) if now is not None else "",
        "found_me": player is not None,
    }
    if player is None:
        return view
    my_id = dd.champion_id_from_player(player)
    build = buildlogic.for_position(buildlogic.build_for(builds, my_id if my_id else "_default"),
                                    player.get("position"))
    view.update(_champion(dd, my_id, build))
    view["next_skill"] = buildlogic.next_skill(build, liveclient.my_level(data), liveclient.ability_ranks(data))
    view["skill_line"] = buildlogic.skill_order_line(build)
    view["has_build"] = my_id in builds
    gold = liveclient.current_gold(data)
    enemy_players = liveclient.enemies(data, player.get("team"))
    plan = buildlogic.plan_items(
        dd, build, liveclient.owned_item_ids(player), now,
        [dd.champion_id_from_player(e) for e in enemy_players], my_id, player.get("position"),
        builds.get("_itemplan"))
    view["gold"] = gold
    view["next_item"] = None
    view["then_items"] = []
    if plan:
        entry = plan[0]
        cost = dd.item_cost(entry["id"])
        left, part = buildlogic.purchase_status(dd, entry["id"], liveclient.owned_item_ids(player), gold)
        view["next_item"] = {
            "id": entry["id"], "name": dd.item_name(entry["id"]), "cost": cost, "left": left,
            "short": max(0, left - gold), "note": entry.get("note") or "",
            "why": entry.get("why") or "",
            "part": {"id": part[0], "name": dd.item_name(part[0]), "cost": part[1]} if part else None,
        }
        view["then_items"] = [{"id": e["id"], "name": dd.item_name(e["id"]), "cost": dd.item_cost(e["id"]),
                               "why": e.get("why") or ""} for e in plan[1:]]
    view["dead_line"] = _dead_line(player, view["next_item"])
    view["enemies"] = [
        _enemy(dd, threats, dd.champion_id_from_player(e), build)
        for e in enemy_players
    ]
    event_list = liveclient.events(data)
    if snap and now is not None:
        snap = dict(snap, game_time=now)
    _attach_minimap(view["enemies"], snap, enemy_players, event_list)
    view["objectives"] = _objectives(data)
    view["winprob"] = _winprob(dd, data, player.get("team"), view["objectives"])
    view["cooldowns"] = _cooldowns(snap)
    seen = len((snap or {}).get("enemy_bars") or [])
    view["enemies_on_screen"] = seen
    view["hud"] = _hud_layer(dd, data, view, snap)
    view["decide"] = _decide(dd, data, view, snap)
    view["plan"] = _plan(dd, data, view, snap)
    return view


def _hud_layer(dd, data, view, snap):
    """곳곳 표시 층 자료. 덤이라 여기서 무엇이 터져도 큰 창 자료는 그대로 나가야 한다."""
    if hudlayer is None:
        return None
    try:
        return hudlayer.build(dd, data, view, snap)
    except Exception:
        return None


def _decide(dd, data, view, snap):
    """'지금 할 일' 카드(decide.py). 덤이라 여기서 무엇이 터져도 나머지 자료는 그대로 나가야 한다."""
    if decide is None:
        return None
    try:
        return decide.tick(dd, data, view, snap)
    except Exception:
        return None


def _plan(dd, data, view, snap):
    """'이번 판 구도' 카드(plan.py). 덤이라 여기서 무엇이 터져도 나머지 자료는 그대로 나가야 한다.
    view['decide'] 를 본 뒤에 부른다(지금 할 일 카드가 떠 있으면 숨는다)."""
    if plan is None:
        return None
    try:
        return plan.build(dd, data, view, snap)
    except Exception:
        return None


def resolve_view(dd, builds, threats, live, cs, feed=None, applier=None, auto_apply=True,
                 before_champselect=None):
    """buildlogic.resolve_panel 과 같은 순서로 지금 상태를 고른다.

    before_champselect(session): 챔피언 선택 화면 자료를 만들기 직전에 불린다(자동 적용 자리).
    """
    data = live.fetch()
    snap = None
    if feed is not None:
        try:
            snap = feed.snapshot()
        except Exception:
            snap = None
    if data:
        rec = getattr(feed, "recorder", None)
        if rec is not None:
            rec.note_api(data, time.monotonic(), cs)
        if feed is not None and hasattr(feed, "set_roster"):
            try:
                r = roster_for_feed(dd, data)
                if r:
                    feed.set_roster(*r)
                if hasattr(feed, "set_clock"):
                    feed.set_clock(liveclient.game_time(data))   # 캠프 타이머는 게임 시각으로 센다
            except Exception:
                pass                  # 미니맵은 덤이다. 여기서 오버레이를 멈추면 안 된다
        return "ingame", ingame_view(dd, builds, threats, data, snap)
    phase = cs.phase()
    if phase == "ChampSelect":
        session = cs.session()
        if session:
            if before_champselect:
                before_champselect(session)
            return "champselect", champ_select_view(
                dd, builds, threats, session, applier, auto_apply)
    # 클라이언트는 켜져 있는데 방에 안 들어간 경우와 아예 꺼진 경우를 가른다.
    return "offline", {"client": phase is not None, "phase": phase}
