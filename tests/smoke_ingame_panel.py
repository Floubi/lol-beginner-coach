"""게임 중 패널을 화면 없이(offscreen) 그려 본다. CI(Windows)에서 exe 를 굽기 전에 돈다.

보는 것: 상대 줄의 '미니맵에서 마지막으로 본 곳' 글이
1) 처음 그릴 때 붙고, 2) 1초 뒤 글만 바뀔 때 줄을 다시 만들지 않고 바뀌고, 3) 화면 읽기가 없으면 숨는다.
그림은 out/smoke_ingame.png 로 남긴다(CI 산출물).
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from PyQt5.QtWidgets import QApplication  # noqa: E402


class StubDD:
    """패널은 그림 경로만 묻는다. 없는 그림이면 빈 칸으로 그린다."""

    def champion_icon_path(self, cid):
        return os.path.join(HERE, "cache", "img", "champion", "%s.png" % cid)

    def item_icon_path(self, iid):
        return os.path.join(HERE, "cache", "img", "item", "%s.png" % iid)


def view(where):
    names = [("Sett", "세트"), ("Sylas", "사일러스"), ("Yasuo", "야스오"), ("Sivir", "시비르"), ("Yuumi", "유미")]
    enemies = []
    for (cid, ko), w in zip(names, where):
        e = {"champion_id": cid, "name": ko, "tip": "스킬을 피하고 싸울 것"}
        if w:
            e["where"], e["where_now"] = w
        enemies.append(e)
    return {
        "clock": "12:34", "found_me": True, "champion_name": "헤카림", "has_build": True,
        "gold": 1200, "next_item": {"id": 3071, "name": "칠흑의 양날 도끼", "cost": 3000,
                                    "short": 1800, "note": "", "left": 3000,
                                    "part": {"id": 3133, "name": "콜필드의 전투 망치", "cost": 1050}},
        "objectives": [{"key": "dragon", "name": "드래곤", "state": "wait",
                        "spawn_at": "15:00", "remaining": "2:26"}],
        "enemies": enemies, "cooldowns": None, "enemies_on_screen": 0,
    }


def main():
    from PyQt5.QtGui import QFont, QFontDatabase
    app = QApplication(sys.argv)
    # 앱(app.py run_gui)과 같은 글꼴·테마. 이게 없으면 그림이 실제와 달라 눈 확인이 쓸모없다.
    fams = set(QFontDatabase().families())
    fam = next((f for f in ("Malgun Gothic", "맑은 고딕", "Noto Sans KR", "Noto Sans CJK KR") if f in fams), None)
    if fam:
        f = QFont(fam)
        f.setPixelSize(14)
        app.setFont(f)
    with open(os.path.join(HERE, "theme.qss"), encoding="utf-8") as fh:
        app.setStyleSheet(fh.read())
    print("platform", app.platformName(), "font", fam, "families", len(fams))
    from widgets.ingame_panel import IngamePanel
    p = IngamePanel(StubDD())
    p.resize(360, 640)
    first = [("3초 전 탑 라인", False), ("12초 전 상대 정글", False), ("미니맵에 보임 · 미드 라인", True),
             ("1초 전 바텀 라인", False), ("미니맵에서 아직 못 봄", False)]
    p.populate(view(first))
    p.show()
    app.processEvents()
    labels = list(p._where)
    assert len(labels) == 5, len(labels)
    assert labels[2].text() == "미니맵에 보임 · 미드 라인", labels[2].text()
    assert labels[2].property("role") == "warn"

    second = [(t.replace("3초", "4초"), now) for t, now in first]
    p.populate(view(second))
    app.processEvents()
    assert p._where == labels, "글만 바뀌어야 하는데 줄을 다시 만들었음"
    assert labels[0].text() == "4초 전 탑 라인", labels[0].text()

    p.populate(view([None] * 5))
    app.processEvents()
    assert all(not w.isVisible() for w in p._where), "화면 읽기가 없으면 위치 줄은 숨어야 함"

    v = view(first)
    v["next_skill"] = "Q"
    p.populate(v)
    app.processEvents()
    assert p.skill_hint.isVisible() and p.skill_hint.text() == "레벨업: Q 찍기", p.skill_hint.text()
    p.populate(view(first))
    app.processEvents()
    assert not p.skill_hint.isVisible(), "찍을 스킬이 없으면 숨어야 함"

    # 다음 아이템 이유 줄과 '그다음' 줄: 있으면 보이고, 산 뒤 목록이 바뀌면 다시 그린다
    v["next_item"] = dict(v["next_item"], why="상대에 소라카 있으면 고수 52%가 삼 (보통 판 20%)")
    v["then_items"] = [{"id": 3157, "name": "존야의 모래시계", "cost": 3250, "why": ""},
                       {"id": 3089, "name": "라바돈의 죽음모자", "cost": 3600, "why": ""}]
    p.populate(v)
    app.processEvents()
    assert p.item_why.isVisible() and "소라카" in p.item_why.text(), p.item_why.text()
    assert p._then_key == (3157, 3089), p._then_key
    names = [p.then_box.itemAt(k).widget().text() for k in range(p.then_box.count())
             if p.then_box.itemAt(k).widget() is not None and p.then_box.itemAt(k).widget().text()]
    assert names == ["그다음", "존야의 모래시계", "라바돈의 죽음모자"], names
    shot = dict(v)
    v2 = dict(v, next_item=dict(v["next_item"], why=""), then_items=v["then_items"][1:])
    p.populate(v2)
    app.processEvents()
    assert not p.item_why.isVisible(), "이유가 없으면 숨어야 함"
    assert p._then_key == (3089,), p._then_key

    p.populate(shot)
    app.processEvents()
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    p.grab().save(os.path.join(HERE, "out", "smoke_ingame.png"))
    print("PASS")


if __name__ == "__main__":
    main()
