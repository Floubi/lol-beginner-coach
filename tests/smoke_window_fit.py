"""창이 떠 있는 동안 화면이 바뀌면 창 높이가 내용에 맞게 늘어나는가.

실제 앱 흐름(창을 먼저 띄우고, 배경 스레드 자료가 오면 set_state)을 그대로 따른다.
--shot 은 창을 띄운 뒤 _fit() 을 손으로 한 번 더 불러서 이 문제를 못 본다.
offscreen 에선 이 버그가 안 드러난다(고치기 전에도 PASS). Xvfb(xcb)나 실제 화면에서 돌릴 것:
  Xvfb :78 &  DISPLAY=:78 QT_QPA_PLATFORM=xcb python3 tests/smoke_window_fit.py
12-03 재생 시험에서 챔피언 선택 창이 제목줄 높이(45px)로 굳은 것을 잡으려고 만듦:
떠 있는 창에 새 카드를 넣으면 Qt 는 카드를 다음 차례에 보이게 하는데, 그 전에 높이를 재면 -1 이 나온다.
"""
import argparse
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")       # Windows CI 콘솔(cp1252)은 한글을 못 찍음
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

from PyQt5.QtWidgets import QApplication  # noqa: E402


def main():
    app = QApplication(sys.argv)
    with open(os.path.join(HERE, "theme.qss"), encoding="utf-8") as fh:
        app.setStyleSheet(fh.read())
    import app as A
    from widgets.main_window import MainWindow
    import ddragon
    try:
        ddragon.DataDragon(os.path.join(HERE, "cache"), offline=True)
    except ddragon.DataDragonError:          # CI 처럼 캐시가 빈 곳: 한 번 받아 둔다(연습 모드는 인터넷을 안 씀)
        ddragon.DataDragon(os.path.join(HERE, "cache"), offline=False)
    backend = A.Backend(argparse.Namespace(mock=True, state=None, no_screen=True, no_auto_rune=True,
                                           dump=False, shot=None))
    win = MainWindow(backend, dict(A.DEFAULT_SETTINGS), lambda s: None, limit_height=False)
    win.show()
    for _ in range(3):
        app.processEvents()
    bad = 0
    cs = backend._mock_view("champselect")
    steps = [("offline", {"client": True, "phase": "ChampSelect"}),
             ("champselect", dict(cs, picked=False)),     # 아직 안 고름
             ("champselect", cs),                         # 같은 화면에서 고름: 12-03 버그 자리
             ("ingame", backend._mock_view("ingame")),
             ("champselect", cs), ("offline", {"client": False, "phase": None})]
    for state, data in steps:
        win.set_state(state, data)
        for _ in range(5):
            app.processEvents()
        need = win.panels[state].preferred_height(win.width() - 2)
        ok = need > 150 and win.height() >= need
        bad += not ok
        print("%-12s 창 %dx%d, 내용 높이 %d  %s" % (state, win.width(), win.height(), need,
                                              "PASS" if ok else "FAIL"))
    print("FAIL %d" % bad if bad else "PASS")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
