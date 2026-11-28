"""공식 API 자료와 화면 읽기를 합쳐 오버레이 패널에 붙일 줄을 만든다.

**누가 이기나 (이 규칙이 전부다)**

| 값 | 어디서 | 왜 |
|---|---|---|
| 골드, 아이템, 레벨, CS, 킬·오브젝트 사건, 상대 명단 | **API만** | API가 정확한 숫자를 준다. 화면 읽기로 덮을 이유가 없다 |
| 게임 시계 | API, 없으면 화면 | 둘 다 있으면 API |
| 체력·마나 | API(정확한 숫자), 화면은 안 씀 | 화면은 비율뿐이라 더 나쁘다 |
| **내 스킬·소환사 주문 쿨다운** | **화면만** | API에 쿨다운 항목이 아예 없다 |
| **화면 위 적 위치** | **화면만** | API의 `position` 은 좌표가 아니라 라인 이름이다 |

화면 자료가 없으면(없을 때가 보통이다) 아래 함수들은 **빈 목록**을 돌려준다.
오버레이는 그대로 API 줄만 띄우면 된다 — 빈 창이 되지 않는다.
"""

SLOT_KO = {"q": "Q", "w": "W", "e": "E", "r": "R", "d": "D", "f": "F"}
# 점멸 기본 쿨다운. 우주적 통찰력 룬과 신발로 줄어드는데 룬은 화면에 안 나오므로
# 이 숫자는 '그보다 짧을 수 있는 윗값'이다. 확정값처럼 보여 주면 안 된다.
FLASH_BASE_S = 300


def clock(api_seconds, snap):
    if api_seconds is not None:
        return api_seconds
    return (snap or {}).get("clock")


def _fmt(sec):
    sec = int(round(sec))
    return "%d:%02d" % (sec // 60, sec % 60) if sec >= 60 else "%d초" % sec


def my_cooldown_lines(snap, show_ready=True):
    """내 스킬·소환사 주문 쿨다운 줄. 화면 자료가 없으면 []."""
    if not snap or not snap.get("hud_ok"):
        return []
    parts, spells = [], []
    for key, slots in (("abilities", "QWER"), ("spells", "DF")):
        for slot, d in sorted((snap.get(key) or {}).items()):
            name = SLOT_KO.get(slot, slot.upper())
            cd = d.get("cd")
            if cd is not None:
                txt = "%s %s" % (name, _fmt(cd))
            elif show_ship(d):
                txt = "%s 됨" % name
            else:
                continue
            (spells if key == "spells" else parts).append(txt)
    out = []
    if parts:
        out.append("내 스킬  " + "  ".join(parts))
    if spells:
        out.append("내 주문  " + "  ".join(spells))
    return out


def show_ship(d):
    """숫자가 없고 아이콘이 밝으면 '됨'으로 본다. 밝기 문턱은 아직 못 믿으므로 보수적으로."""
    return d.get("cd") is None and d.get("ready") is True


def enemy_position_lines(snap, frame_w=1920):
    """화면에 보이는 적 수. API는 위치를 전혀 안 주므로 이건 화면만 할 수 있다.

    주의: 지금 체력바 거르기는 720p 유튜브 자료에서 미니언·몬스터와 잘 안 갈렸다
    (docs/FLASH-DETECT-KO.md). 그래서 '몇 명 보임' 수준으로만 쓰고 위치는 안 읽는다.
    """
    if not snap:
        return []
    bars = snap.get("enemy_bars") or []
    if not bars:
        return []
    return ["화면에 적 %d명 보임 (참고용, 미니언이 섞일 수 있음)" % len(bars)]


def flash_estimate_line(seen_at_s, now_s, haste_note=True):
    """사용자가 '적 점멸 봤다'고 찍은 시각에서 남은 시간을 **추정**으로 보여 준다.

    확정값처럼 쓰면 안 된다: 우주적 통찰력 룬은 점수판에 안 나와서(키스톤과 보조 계열만 나온다)
    실제 쿨다운이 더 짧을 수 있다. 신발은 아이템에 보이므로 그 몫은 따로 반영할 수 있다.
    """
    if seen_at_s is None or now_s is None:
        return []
    left = FLASH_BASE_S - (now_s - seen_at_s)
    if left <= 0:
        return ["적 점멸 돌아왔을 수 있음"]
    tail = " (룬에 따라 더 빠를 수 있음)" if haste_note else ""
    return ["적 점멸 약 %s 남음%s" % (_fmt(left), tail)]


def screen_lines(snap, api_clock=None):
    """오버레이 '게임 중' 패널 뒤에 그대로 붙이면 되는 줄 목록. 없으면 []."""
    if not snap:
        return []
    out = my_cooldown_lines(snap)
    out += enemy_position_lines(snap)
    if not out:
        return []
    return ["화면 읽기"] + ["  " + l for l in out]


def status_line(feed):
    """화면 읽기가 지금 되고 있는지 한 줄. 문제 있을 때만 쓴다."""
    if feed is None:
        return None
    if feed.available:
        return None
    return "  화면 읽기 꺼짐 — %s" % (feed.last_error or "아직 준비 중")
