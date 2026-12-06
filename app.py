"""롤 코치 데스크톱 화면 (ui.py 의 글자 오버레이를 대신하는 아이콘 화면).

    python app.py                 실제로 돌림 (Windows)
    python app.py --mock          fixtures/ 연습 자료로 화면만 확인
    python app.py --mock --dump   창 없이 화면에 들어갈 자료를 JSON 으로 찍음
    python app.py --mock --state champselect --shot out.png   한 장 그려서 저장

상태는 넷이다: offline(대기) → champselect(챔피언 선택) → ingame(게임 중), 그리고 settings(설정).
백엔드 모듈은 그대로 쓰고, 화면에 맞는 모양으로 바꾸는 일은 viewmodel.py 가 한다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import buildlogic
import ddragon
import viewmodel

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "overlay_config.json")
STATES = ("offline", "champselect", "ingame")
# classic_panel: 게임 중에도 예전 큰 창을 띄울까. 기본은 곳곳 표시 층(widgets/hud_overlay.py)만 띄운다.
DEFAULT_SETTINGS = {"auto_apply": True, "font_size": "normal", "opacity": 90, "classic_panel": False}

FONT_FAMILIES = ("Malgun Gothic", "Noto Sans KR", "Noto Sans CJK KR", "Pretendard",
                 "NanumGothic")


def parse_args():
    p = argparse.ArgumentParser(description="롤 초보 코치")
    p.add_argument("--mock", action="store_true", help="fixtures/ 연습 자료로 돌림")
    p.add_argument("--dump", action="store_true", help="창 없이 화면 자료만 찍음")
    p.add_argument("--state", choices=STATES + ("settings",),
                   help="--mock 일 때 보여 줄 화면을 고름")
    p.add_argument("--shot", metavar="PNG", help="화면을 한 장 그려 저장하고 끝냄")
    p.add_argument("--no-screen", action="store_true", help="화면 읽기를 끔")
    p.add_argument("--no-auto-rune", action="store_true", help="룬 자동 적용 기능을 뺌")
    p.add_argument("--record", nargs="?", const="", metavar="DIR",
                   help="미니맵 정답 기록(매 분 미니맵 조각). 폴더를 안 주면 앱 옆 records/")
    return p.parse_args()


# ── 백엔드 묶음 (Qt 없음) ────────────────────────────────────────────────────
class Backend:
    """자료를 읽어 (상태, 화면 자료)로 돌려준다. poll() 은 배경 스레드에서 불린다."""

    def __init__(self, args):
        import main as legacy    # 연결 만들기와 RuneApplier 를 그대로 빌려 쓴다
        self.mock = args.mock
        self.forced_state = args.state if args.mock and args.state in STATES else None
        self.dd = ddragon.DataDragon(os.path.join(HERE, "cache"), offline=args.mock)
        self.builds = buildlogic.load_builds(os.path.join(HERE, "builds"))
        self.threats = buildlogic.load_threats(os.path.join(HERE, "champion_threats.json"))
        self.live, self.cs = legacy.make_sources(args.mock)
        self.auto_apply = True
        self._apply_once = False
        self._prev_state = None

        self.applier = None
        if not args.mock and not args.no_auto_rune:
            try:
                lcuwrite = legacy._try_import_lcuwrite()
                if lcuwrite:
                    self.applier = legacy.RuneApplier(self.dd, self.builds, lcuwrite)
            except Exception:
                self.applier = None

        self.feed = None
        if not args.mock and not args.no_screen:
            try:
                import screenfeed
                self.feed = screenfeed.ScreenFeed(
                    icon_cache=os.path.join(HERE, "cache", "minimap_icons")).start()
            except Exception:
                self.feed = None
        if self.feed is not None and args.record is not None:
            import minimaprec
            root = args.record or os.path.join(os.path.dirname(HERE), "records")
            self.feed.recorder = minimaprec.MinimapRecorder(root, item_cost=self.dd.item_cost)

    def build_item_ids(self):
        return buildlogic.all_item_ids(self.builds)

    def request_apply(self):
        self._apply_once = True

    def _on_champselect(self, session):
        """화면 자료를 만들기 직전에 불린다. 여기서 적용해야 상태 표시가 한 박자 안 늦는다."""
        if self.applier is None:
            return
        once, self._apply_once = self._apply_once, False
        if not (self.auto_apply or once):
            return
        if once and viewmodel.apply_status(self.applier, session, True) == "failed":
            self.applier.reset()
        try:
            self.applier.on_session(session, cs_lock=self.cs.lock,
                                    queue_id=self.cs.queue_id())
        except Exception:
            pass

    def poll(self):
        if self.forced_state:
            return self.forced_state, self._mock_view(self.forced_state)
        state, view = viewmodel.resolve_view(
            self.dd, self.builds, self.threats, self.live, self.cs, self.feed,
            self.applier, self.auto_apply, before_champselect=self._on_champselect)
        # main.py 와 같은 규칙: 챔피언 선택이 끝나 게임이나 로비로 넘어갔을 때만 지운다.
        # 연결이 잠깐 끊긴 것(client 없음)으로 지우면 돌아왔을 때 룬을 또 덮어쓴다.
        left = state == "ingame" or (state == "offline" and view.get("client"))
        if self.applier and self._prev_state == "champselect" and left:
            self.applier.reset()
        self._prev_state = state
        return state, view

    def _mock_view(self, state):
        if state == "champselect":
            return viewmodel.champ_select_view(
                self.dd, self.builds, self.threats, self.cs.session())
        if state == "ingame":
            return viewmodel.ingame_view(
                self.dd, self.builds, self.threats, self.live.fetch())
        return {"client": False, "phase": None}


def dump(backend):
    print("데이터 드래곤 버전: %s" % backend.dd.version)
    states = [backend.forced_state] if backend.forced_state else (
        STATES if backend.mock else [None])
    for state in states:
        if state is None:
            state, view = backend.poll()
        else:
            view = backend._mock_view(state)
        print("\n=== %s ===" % state)
        print(json.dumps(view, ensure_ascii=False, indent=2))
    return 0


def load_settings():
    settings = dict(DEFAULT_SETTINGS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return settings
    if isinstance(saved, dict):
        settings.update(saved)
    if settings["font_size"] not in ("small", "normal", "large"):
        settings["font_size"] = DEFAULT_SETTINGS["font_size"]
    try:
        settings["opacity"] = min(100, max(50, int(settings["opacity"])))
    except (TypeError, ValueError):
        settings["opacity"] = DEFAULT_SETTINGS["opacity"]
    return settings


def save_settings(settings):
    try:
        tmp = CONFIG_PATH + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)
    except OSError:
        pass


# ── 화면 ─────────────────────────────────────────────────────────────────────
def run_gui(backend, args):
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QFont, QFontDatabase, QPixmapCache
    from PyQt5.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from widgets.common import app_icon
    from widgets.main_window import MainWindow, Poller

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("롤 코치")
    app.setWindowIcon(app_icon())
    available = set(QFontDatabase().families())
    family = next((f for f in FONT_FAMILIES if f in available), None)
    if family:
        font = QFont(family)
        font.setPixelSize(14)
        app.setFont(font)
    with open(os.path.join(HERE, "theme.qss"), encoding="utf-8") as f:
        app.setStyleSheet(f.read())
    QPixmapCache.setCacheLimit(20480)

    tray = None
    if not args.shot and QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(app_icon(), app)
        tray.setToolTip("롤 코치")

    window = MainWindow(backend, load_settings(), save_settings, limit_height=not args.shot)
    window.tray = tray
    if not args.shot:          # --shot 은 큰 창 한 장만 찍는다(시험이 그 그림을 본다)
        from widgets.hud_overlay import HudOverlay
        window.hud_layer = HudOverlay(backend.dd)

    if args.shot:
        state, view = backend.poll()
        window.set_state(state, view)
        if args.state == "settings":
            window.open_settings(True)
        window.show()
        app.processEvents()
        window._fit()
        app.processEvents()
        ok = window.grab().save(args.shot)
        print("%s %s (%dx%d)" % ("저장함" if ok else "저장 실패", args.shot,
                                 window.width(), window.height()))
        return 0 if ok else 1

    if tray is not None:
        menu = QMenu()
        menu.addAction("열기", lambda: (window.show(), window.raise_()))
        menu.addAction("설정", lambda: window.open_settings(True))
        menu.addSeparator()
        menu.addAction("끝내기", app.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: (window.show(), window.raise_())
            if reason == QSystemTrayIcon.Trigger else None)
        tray.show()

    if args.state == "settings":
        window.open_settings(True)
    poller = Poller(backend.poll)
    poller.updated.connect(window.set_state)
    app.aboutToQuit.connect(poller.stop)
    poller.start()
    window.show()
    window.load_icons()
    code = app.exec_()
    poller.wait(3000)
    return code


def main():
    args = parse_args()
    try:
        backend = Backend(args)
    except ddragon.DataDragonError as exc:
        print(exc)
        return 1
    if args.dump:
        return dump(backend)
    try:
        import PyQt5  # noqa: F401
    except ImportError:
        print("PyQt5가 없음. `pip install -r requirements.txt` 하거나 --dump로 확인할 것.")
        return 1
    return run_gui(backend, args)


if __name__ == "__main__":
    sys.exit(main())
