"""상대 위치 줄: 죽음·부활은 공식 API 가 화면(미니맵) 읽기를 이긴다. 내가 죽었을 때 맨 위 한 줄."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import viewmodel  # noqa: E402

fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name, got if not ok else "")


def where(player, mm, kills=(), now=600.0):
    enemies = [{"champion_id": 7}]
    snap = {"minimap_enemies": [dict(mm, champ=7)] if mm else [], "game_time": now}
    ev = [{"EventName": "ChampionKill", "EventTime": t, "VictimName": v} for t, v in kills]
    viewmodel._attach_minimap(enemies, snap, [player], ev)
    return enemies[0].get("where"), enemies[0].get("where_now")


P = {"riotId": "Foe#KR1", "riotIdGameName": "Foe", "isDead": False, "respawnTimer": 0.0}
SEEN_90 = {"visible": False, "ago": 90.0, "zone_ko": "바텀"}

check("죽었으면 부활까지 초", where(dict(P, isDead=True, respawnTimer=12.4), SEEN_90), ("죽음 · 12초 뒤 부활", False))
check("미니맵 없어도 죽음은 보임", where(dict(P, isDead=True, respawnTimer=30), None), ("죽음 · 30초 뒤 부활", False))
check("마지막 본 뒤 죽었다 살아남", where(P, SEEN_90, [(550.0, "Foe")]), ("부활 뒤 미니맵에서 아직 못 봄", False))
check("태그 붙은 이름도", where(P, SEEN_90, [(550.0, "Foe#KR1")]), ("부활 뒤 미니맵에서 아직 못 봄", False))
check("본 것보다 먼저 죽은 건 무관", where(P, SEEN_90, [(400.0, "Foe")]), ("1분 30초 전 바텀", False))
check("다른 사람 죽음은 무관", where(P, SEEN_90, [(550.0, "Other")]), ("1분 30초 전 바텀", False))
check("지금 보이면 그대로", where(P, {"visible": True, "ago": 0.0, "zone_ko": "미드"}, [(550.0, "Foe")]),
      ("미니맵에 보임 · 미드", True))
check("화면 읽기 없고 살아 있으면 비움", where(P, None), (None, None))
ITEM = {"name": "무한의 대검", "short": 0, "part": None}
check("내가 살아 있으면 없음", viewmodel._dead_line({"isDead": False}, ITEM), None)
check("죽었고 살 수 있음", viewmodel._dead_line({"isDead": True, "respawnTimer": 21.7}, ITEM),
      "부활까지 22초 · 지금 상점에서 무한의 대검 사기")
check("모자라면 부품", viewmodel._dead_line({"isDead": True, "respawnTimer": 9},
                                       dict(ITEM, short=800, part={"name": "B.F. 대검", "cost": 1300})),
      "부활까지 9초 · 지금 상점에서 B.F. 대검 사기")
check("살 게 없으면 시간만", viewmodel._dead_line({"isDead": True, "respawnTimer": 9}, dict(ITEM, short=50)),
      "부활까지 9초")
check("추천 다 샀으면 시간만", viewmodel._dead_line({"isDead": True, "respawnTimer": 9}, None), "부활까지 9초")
print("PASS" if not fails else "FAIL %d" % fails)
sys.exit(1 if fails else 0)
