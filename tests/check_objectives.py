"""드래곤 시계: 영혼 전에는 5분 뒤 드래곤, 한 팀이 4마리(영혼)면 6분 뒤 '장로 드래곤'."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import viewmodel  # noqa: E402

PLAYERS = [{"riotId": "A#KR1", "riotIdGameName": "A", "team": "ORDER"},
           {"riotId": "B#KR1", "riotIdGameName": "B", "team": "CHAOS"}]


def dragon(kills, now):
    ev = [{"EventName": "DragonKill", "EventTime": t, "KillerName": who, "DragonType": kind}
          for t, who, kind in kills]
    data = {"gameData": {"gameTime": now}, "allPlayers": PLAYERS, "events": {"Events": ev}}
    return next(r for r in viewmodel._objectives(data) if r["key"] == "dragon")


fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name, got if not ok else "")


r = dragon([(600, "A", "Fire"), (900, "A", "Water"), (1200, "B", "Air")], 1300)
check("영혼 전 5분", (r["name"], r["spawn_at"]), ("드래곤", "25:00"))
r = dragon([(600, "A", "Fire"), (900, "A", "Water"), (1200, "A", "Air"), (1500, "A", "Air")], 1600)
check("4마리 뒤 장로 6분", (r["name"], r["spawn_at"]), ("장로 드래곤", "31:00"))
r = dragon([(600, "A#KR1", "Fire"), (900, "A#KR1", "Water"), (1200, "A#KR1", "Air"), (1500, "A#KR1", "Air")], 1600)
check("태그 붙은 이름도", r["name"], "장로 드래곤")
r = dragon([(600, "x", "Fire"), (900, "x", "Water"), (1200, "x", "Air"), (1500, "x", "Air")], 1600)
check("이름 모르면 4마리로 단정 안 함", r["name"], "드래곤")
r = dragon([(t, "x", "Fire") for t in (600, 900, 1200, 1500, 1800, 2100, 2400)], 2500)
check("3+3 다음은 반드시 영혼", (r["name"], r["spawn_at"]), ("장로 드래곤", "46:00"))
r = dragon([(600, "A", "Fire"), (900, "A", "Water"), (1200, "A", "Air"), (1500, "A", "Air"), (1900, "B", "Elder")], 2000)
check("장로 잡힌 뒤 다시 6분", (r["name"], r["spawn_at"]), ("장로 드래곤", "37:40"))
print("PASS" if not fails else "FAIL %d" % fails)
sys.exit(1 if fails else 0)
