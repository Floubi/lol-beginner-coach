"""곳곳 표시 층(hudlayer.py 자료 + widgets/hud_overlay.py 그리기) 시험. 서버·Windows CI 둘 다에서 돈다.

cv2 를 안 쓰고(화면 읽기 없이 자리값을 손으로 줌), 데이터 드래곤 대신 작은 가짜 아이템 표를 쓴다(CI 엔 cache/ 가 없다).
보는 것
1) 찍은 화면 픽셀 -> Qt 논리 좌표: 화면 배율 1.0 / 1.25, 자리값이 없을 때 기본 배치로 대신 셈
2) 아이템 골드 비교: 팀 합, 차이, 라인 짝(자리 이름이 있을 때·없을 때)
3) 회복·치유 감소 아이템 세기(data/hud_heal_rules.json 규칙)
4) 남은 스킬 점수 알아보기
5) 집중 모드(Shift+Tab)에서 미니맵 타이머·이길 확률만 남고 나머지는 숨음
쓰기: python tests/check_hud_overlay.py
"""
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")       # Windows CI 콘솔(cp1252)은 한글을 못 찍음
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from PyQt5.QtGui import QImage, QPainter  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

import hudlayer  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or got is None else "  got=%r" % (got,)))
    if not ok:
        fails.append(name)


class FakeDD:
    """hudlayer·그리기가 묻는 것만. 아이템 값·태그·설명은 데이터 드래곤 16.23 의 실제 값을 옮겼다."""
    items = {
        "3072": {"gold": {"total": 3400}, "tags": ["Damage", "LifeSteal"], "description": "피바라기"},
        "1055": {"gold": {"total": 450}, "tags": ["Health", "Damage", "LifeSteal", "SpellVamp", "Lane"],
                 "description": "도란의 검"},
        "3065": {"gold": {"total": 2700}, "tags": ["Health", "SpellBlock"], "description": "정령의 형상"},
        "3075": {"gold": {"total": 2450}, "tags": ["Armor", "Health"],
                 "description": "<passive>가시</passive> 대상이 챔피언일 경우 3초 동안 40%의 상처를 남깁니다."},
        "3165": {"gold": {"total": 2850}, "tags": ["SpellDamage"],
                 "description": "<passive>고통스러운 상처</passive>마법 피해를 입히면 40%의 상처를 남깁니다."},
        "3031": {"gold": {"total": 3500}, "tags": ["CriticalStrike", "Damage"], "description": "무한의 대검"},
        "2055": {"gold": {"total": 75}, "tags": ["Consumable", "Lane", "Vision"], "description": "제어 와드"},
        "3340": {"gold": {"total": 0}, "tags": ["Trinket"], "description": "투명 와드"},
    }

    def item_cost(self, item_id):
        it = self.items.get(str(item_id))
        return it["gold"]["total"] if it else 0

    def item_name(self, item_id):
        return {"3004": "마나무네"}.get(str(item_id), "아이템 %s" % item_id)

    def champion_id_from_player(self, p):
        return p.get("championName")

    def champion_icon_path(self, cid):
        return os.path.join(HERE, "cache", "img", "champion", "%s.png" % cid)   # 없으면 빈 칸으로 그린다

    def item_icon_path(self, iid):
        return os.path.join(HERE, "cache", "img", "item", "%s.png" % iid)


def pl(name, team, pos, items, champ=None, dead=0.0, cs=0):
    return {"riotId": name, "summonerName": name, "championName": champ or name, "team": team,
            "position": pos, "isDead": dead > 0, "respawnTimer": dead,
            "items": [{"itemID": i, "count": c} for i, c in items], "scores": {"creepScore": cs}}


def game(positions=True):
    P = ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY") if positions else ("",) * 5
    order = [pl("A%d" % i, "ORDER", P[i], [(3031, 1)] if i == 2 else [(3340, 1)]) for i in range(5)]
    order[0]["items"].append({"itemID": 3075, "count": 1})          # 가시 갑옷: '상처를 남깁' 꼴
    order[4]["items"].append({"itemID": 3165, "count": 1})          # 모렐로: '고통스러운 상처' 꼴
    order[2]["scores"]["creepScore"] = 170
    chaos = [pl("B%d" % i, "CHAOS", P[i], [(2055, i % 3)] if i % 3 else []) for i in range(5)]
    chaos[1]["items"] += [{"itemID": 3072, "count": 1}, {"itemID": 1055, "count": 1}]   # 회복 1(도란은 뺌)
    chaos[3]["items"].append({"itemID": 3065, "count": 1})          # 정령의 형상: 태그 없어도 회복(규칙 extra)
    chaos[3].update(isDead=True, respawnTimer=23.4)
    if positions:
        chaos = chaos[::-1]        # 목록 순서가 달라도 자리 이름으로 짝지어야 한다
    return {"activePlayer": {"riotId": "A2", "level": 12, "currentGold": 850.0,
                             "abilities": {"Q": {"abilityLevel": 5}, "W": {"abilityLevel": 1},
                                           "E": {"abilityLevel": 3}, "R": {"abilityLevel": 2}}},
            "allPlayers": order + chaos,
            "events": {"Events": [{"EventName": "InhibKilled", "InhibKilled": "Barracks_T2_R1", "EventTime": 1080.0}]},
            "gameData": {"gameTime": 1210.0}}


def main():
    app = QApplication(sys.argv[:1])
    from widgets.hud_overlay import HUD_BOUND, PIECES, HudOverlay, HudPainter, frame_to_qt, resolve_anchors
    dd = FakeDD()

    # 1) 좌표 ---------------------------------------------------------
    check("배율 1.0 은 그대로", frame_to_qt((100, 200, 30, 40), 1.0) == (100, 200, 30, 40))
    got = frame_to_qt((1250, 500, 125, 250), 1.25)
    check("배율 1.25: 픽셀 / 1.25", all(abs(a - b) < 1e-9 for a, b in zip(got, (1000, 400, 100, 200))), got)
    got = frame_to_qt((1250, 500, 125, 250), 1.25, origin=(1920, 0))
    check("둘째 화면 시작점을 더함", abs(got[0] - 2920) < 1e-9, got)
    a, fw, fh = resolve_anchors({"anchors": {"minimap": [1, 2, 3, 4]}, "frame_size": [1280, 720]}, 1920, 1080)
    check("화면 읽기 자리값을 그대로 씀", (a["minimap"], fw, fh) == ([1, 2, 3, 4], 1280, 720), (a["minimap"], fw, fh))
    a, fw, fh = resolve_anchors({"anchors": None}, 1920, 1080)
    # layout.REGIONS minimap (1105,551,162,162) 은 1280x720 기준, 오른쪽 아래 고정 -> 1080p 에선 1.5 배
    # x = 1920 - 175*1.5 = 1657.5, y = 1080 - 169*1.5 = 826.5 (파이썬 round 는 짝수 쪽: 1658, 826)
    check("자리값 없으면 기본 배치(1080p 미니맵)", a["minimap"] == [1658, 826, 243, 243], a["minimap"])

    # 2) 아이템 골드 -----------------------------------------------------
    data = game()
    g = hudlayer.gold_compare(dd, data, "ORDER")
    ally = 4 * 0 + 3500 + 2450 + 2850              # 장신구 0G, 무한의 대검, 가시 갑옷, 모렐로
    enemy = 75 * (1 + 2 + 1) + 3400 + 450 + 2700   # 제어 와드 B1·B2·B4 에 1·2·1개, 피바라기, 도란의 검, 정령의 형상
    check("우리 팀 아이템 골드 합", g["ally"] == ally, g["ally"])
    check("상대 팀 아이템 골드 합", g["enemy"] == enemy, g["enemy"])
    check("차이 = 우리 - 상대", g["diff"] == ally - enemy, g["diff"])
    pairs = [(x["ally"]["champ"], x["enemy"]["champ"]) for x in g["lanes"]]
    check("자리 이름으로 짝(목록 순서 무시)", pairs == [("A%d" % i, "B%d" % i) for i in range(5)], pairs)
    g2 = hudlayer.gold_compare(dd, game(positions=False), "ORDER")
    pairs = [(x["ally"]["champ"], x["enemy"]["champ"]) for x in g2["lanes"]]
    check("자리 이름 없으면 목록 순서로 짝", pairs == [("A%d" % i, "B%d" % i) for i in range(5)], pairs)

    # 3) 회복·치유 감소 ----------------------------------------------------
    rules = json.load(open(os.path.join(HERE, "data", "hud_heal_rules.json"), encoding="utf-8"))
    h = hudlayer.heal_info(dd, data, "ORDER", rules)
    check("상대 회복 아이템 2(피바라기+정령의 형상, 도란 뺌)", h["enemy_heal"] == 2, h)
    check("우리 치유 감소 아이템 2(가시 갑옷+모렐로)", h["ally_antiheal"] == 2, h)
    check("도란의 검은 회복으로 안 셈", hudlayer.item_kind(dd, 1055, rules) is None)
    check("CHAOS 시점이면 뒤바뀜(상대 회복 0)", hudlayer.heal_info(dd, data, "CHAOS", rules)["enemy_heal"] == 0)

    # 4) 스킬 점수 --------------------------------------------------------
    check("12레벨, 찍은 11 -> 점수 남음", hudlayer.skill_point(data) is True)
    data2 = json.loads(json.dumps(data))
    data2["activePlayer"]["abilities"]["W"]["abilityLevel"] = 2
    check("12레벨, 찍은 12 -> 없음", hudlayer.skill_point(data2) is False)
    data2["activePlayer"]["level"] = 0
    check("레벨 모름 -> 없음", hudlayer.skill_point(data2) is False)

    # 롤이 이미 보여 주는 것·이길 확률은 안 씀
    built = hudlayer.build(dd, data, {}, None)
    check("제어 와드·목표물 확률 조각 없음", "wards" not in built and "objectives" not in built, sorted(built))
    inh = hudlayer.inhib_marks(data)
    check("부서진 억제기 2:50 남음", [m["text"] for m in inh] == ["2:50"], inh)
    check("협곡 실제 이름 꼴도 읽음", hudlayer.inhib_key("Inhib_TChaos_L0_P1_9") == ("CHAOS", "bot"))

    # 5) 그리기·집중 모드 --------------------------------------------------
    view = {"next_skill": "W", "next_item": {"id": 3031}, "then_items": [{"id": 3072}, {"id": 3065}],
            "objectives": [{"key": "dragon", "state": "up", "swing_up": 0.05},
                           {"key": "baron", "state": "wait", "left_s": 90.0}],
            "winprob": {"pct": 54, "role": "muted"}}
    view["hud"] = hudlayer.build(dd, data, view, {"anchors": None})
    check("층 자료 만들어짐", view["hud"] is not None and view["hud"]["next_items"] == [3031, 3072, 3065])
    check("다음 아이템은 약칭 + 원래 가격", view["hud"]["next_label"] == {"name": "인피", "cost": dd.item_cost(3031)},
          view["hud"]["next_label"])
    check("약칭 없는 아이템은 원래 이름", hudlayer.item_short(dd, 3004) == "마나무네", hudlayer.item_short(dd, 3004))
    check("블클·닌탑", (hudlayer.item_short(dd, 3071), hudlayer.item_short(dd, 3047)) == ("블클", "닌탑"))
    hp = HudPainter(dd)
    img = QImage(1920, 1080, QImage.Format_ARGB32)
    p = QPainter(img)
    full = set(hp.paint(p, (1920, 1080), 1.0, view, focus=False))
    focus = set(hp.paint(p, (1920, 1080), 1.0, view, focus=True))
    p.end()
    cards = {"decide", "plan"}          # 카드는 그때그때 생길 때만
    check("평소엔 조각 다 그림(카드 빼고)", full == set(PIECES) - cards, sorted(set(PIECES) - full))
    # 카드가 있으면 그림: 할 일은 진짜 그리기, 구도는 heal 판 아래에 붙도록 넘기는지만 본다(그리기 자체는 check_plan)
    import widgets.plan_paint as pp
    from PyQt5.QtCore import QRectF
    seen = {}
    keep_draw = pp.draw
    pp.draw = lambda p_, W_, H_, s_, card, under, fam: (seen.update(card=card, under=under) or
                                                         {"card": QRectF(0, under.bottom(), 10, 10)})
    try:
        vc = dict(view, decide={"moment": "M1", "title": "귀환 타이밍", "star": "A", "reason": "골드가 쌓였어",
                                "options": [{"key": "A", "label": "지금 귀환"}, {"key": "B", "label": "한 웨이브 더"}]},
                  plan={"title": "이번 판 구도", "rows": [{"tag": "라인"}]})
        p = QPainter(img)
        got = set(hp.paint(p, (1920, 1080), 1.0, vc))
        p.end()
    finally:
        pp.draw = keep_draw
    check("카드 있으면 할 일·구도도 그림", cards <= got, sorted(got))
    check("구도 카드는 회복 아이템 판 밑", seen.get("under") == hp.drawn.get("heal"), seen.get("under"))
    check("집중 모드는 미니맵만", focus == {"minimap"}, sorted(focus))

    # 배율 1.25 화면: 같은 픽셀 자리에 놓이는가(논리 좌표 × 1.25 = 픽셀)
    hp2 = HudPainter(dd)
    img2 = QImage(1920, 1080, QImage.Format_ARGB32)
    p = QPainter(img2)
    p.scale(1.25, 1.25)
    hp2.paint(p, (1536, 864), 1.25, view)
    p.end()
    hp1 = HudPainter(dd)
    p = QPainter(img)
    hp1.paint(p, (1920, 1080), 1.0, view)
    p.end()
    mm1, mm2 = hp1.drawn["skill"], hp2.drawn["skill"]
    check("배율 1.25 에서 스킬 테두리가 같은 픽셀", abs(mm2.x() * 1.25 - mm1.x()) < 0.5 and abs(mm2.y() * 1.25 - mm1.y()) < 0.5,
          (mm1.getRect(), mm2.getRect()))

    # 실제 창(strict): HUD 를 재기 전엔 HUD 칸에 붙는 조각을 안 그림, 잰 뒤엔 그림 + 맞춤 결과 잠깐
    hs = HudPainter(dd)
    hs.strict = True
    p = QPainter(img)
    got = set(hs.paint(p, (1920, 1080), 1.0, view))
    p.end()
    check("재기 전엔 스킬·아이템·미니맵 안 그림", not (got & set(HUD_BOUND)) and "badge" in got, sorted(got))
    import time as _t
    from hud.layout import Layout, anchors as _anchors
    measured = dict(view, hud=dict(view["hud"], anchors=_anchors(Layout.for_frame(1920, 1080, player=0.87)),
                                   frame_size=[1920, 1080],
                                   calib={"hud_pct": 87, "w": 1920, "h": 1080, "at": _t.monotonic()}))
    p = QPainter(img)
    got = set(hs.paint(p, (1920, 1080), 1.0, measured))
    badge_w = hs.drawn["badge"].width()
    p.end()
    check("잰 뒤엔 스킬·아이템·미니맵 그림", {"skill", "items", "minimap"} <= got, sorted(got))
    check("맞춤 직후 배지 옆에 결과 글", badge_w > 60, badge_w)
    old_cal = dict(measured["hud"], calib=dict(measured["hud"]["calib"], at=_t.monotonic() - 60))
    p = QPainter(img)
    hs.paint(p, (1920, 1080), 1.0, dict(measured, hud=old_cal))
    p.end()
    check("시간 지나면 결과 글 사라짐", hs.drawn["badge"].width() < 40, hs.drawn["badge"].width())

    # 화면 읽기: 10초마다 다시 재서 HUD 크기·해상도가 바뀌면 다시 맞춤
    import screenfeed
    sf = screenfeed.ScreenFeed(offline=True)
    sf._raw = (1.0, 0.0)
    fake = type("R", (), {"lay": type("L", (), {"w": 1920, "h": 1080})()})()
    try:
        import hud.calibrate as hc
    except ImportError:                       # cv2 없는 시험 환경: 재는 함수만 바꿔 끼우므로 빈 모듈로 충분
        import types
        hc = sys.modules["hud.calibrate"] = types.ModuleType("hud.calibrate")
        hc.measure_frame = None
    keep = hc.measure_frame
    try:
        shaped = lambda h, w: type("F", (), {"shape": (h, w, 3)})()      # noqa: E731  _moved 은 shape 만 본다
        frm = shaped(1080, 1920)
        hc.measure_frame = lambda f: (1.0, 1.0)
        check("그대로면 다시 맞추지 않음", sf._moved(fake, frm) is False)
        hc.measure_frame = lambda f: (0.9, 0.0)
        check("HUD 크기 바뀌면 다시 맞춤", sf._moved(fake, frm) is True)
        hc.measure_frame = lambda f: None
        check("체력바 안 보이는 순간은 그대로", sf._moved(fake, frm) is False)
        check("해상도 바뀌면 다시 맞춤", sf._moved(fake, shaped(720, 1280)) is True)
    finally:
        hc.measure_frame = keep

    # 창: 게임 중일 때만 뜨고, 집중 모드 전환이 다음 그리기에 반영
    view = measured
    win = HudOverlay(dd)
    win.set_state("ingame", view)
    check("게임 중 자료가 있으면 뜸", win.isVisible() and win.active)
    win.toggle_focus()
    win.grab()
    check("창도 집중 모드면 미니맵만", set(win.visible_pieces()) == {"minimap"}, win.visible_pieces())
    win.set_state("offline", {})
    check("게임이 끝나면 숨음", not win.isVisible() and not win.active)

    print("\n".join(["", "FAIL %d" % len(fails)] + fails) if fails else "\nALL PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
