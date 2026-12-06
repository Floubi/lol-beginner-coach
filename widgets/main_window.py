"""본 창: 타이틀바 + 패널 넷(대기, 챔피언 선택, 게임 중, 설정)과 배경 스레드 둘."""
from __future__ import annotations

import ctypes
import sys

from PyQt5.QtCore import QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmapCache
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from . import titlebar
from .champselect_panel import ChampSelectPanel
from .common import COLORS, app_icon, rule, vbox
from .ingame_panel import IngamePanel
from .offline_panel import OfflinePanel
from .settings_panel import SettingsPanel

POLL_MS = 1000
HOTKEY_MS = 120
VK_F8 = 0x77
WIDTHS = {"offline": 360, "champselect": 400, "ingame": 380, "settings": 400}
MAX_HEIGHT_RATIO = 0.8


class Poller(QThread):
    updated = pyqtSignal(str, object)

    def __init__(self, poll):
        super().__init__()
        self.poll = poll
        self._running = True

    def run(self):
        while self._running:
            try:
                state, view = self.poll()
            except Exception as exc:      # 오버레이가 죽어도 게임은 그대로여야 한다
                state, view = "offline", {"error": str(exc)}
            self.updated.emit(state, view)
            self.msleep(POLL_MS)

    def stop(self):
        self._running = False

class ImageLoader(QThread):
    progress = pyqtSignal(int, int)
    finished_with = pyqtSignal(int, int)      # (받은 수, 실패한 수)

    def __init__(self, dd, item_ids):
        super().__init__()
        self.dd = dd
        self.item_ids = item_ids

    def run(self):
        try:
            got, failed = self.dd.ensure_images(
                item_ids=self.item_ids, progress=self.progress.emit)
        except Exception:
            got, failed = 0, 1
        self.finished_with.emit(got, failed)

class MainWindow(QWidget):
    def __init__(self, backend, settings, save_settings, limit_height=True):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.backend = backend
        self.settings = settings
        self.save_settings = save_settings
        self.limit_height = limit_height
        self.tray = None                  # app.py 가 트레이를 만들면 넣어 준다
        self.hud_layer = None             # app.py 가 곳곳 표시 층(widgets/hud_overlay.py)을 만들면 넣어 준다
        self._hud_hide = False            # 곳곳 표시 층 때문에 이 창을 숨겨 둔 상태인가
        self.state = "offline"            # 백엔드가 알려 준 상태
        self.settings_open = False
        self.click_through = True         # 게임 중에만 뜻이 있다
        self._drag = None
        self._loader = None
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("롤 코치")
        self.setWindowIcon(app_icon())

        self.bar = titlebar.TitleBar()
        self.bar.settings_clicked.connect(lambda: self.open_settings(True))
        self.bar.back_clicked.connect(lambda: self.open_settings(False))
        self.bar.minimize_clicked.connect(self.minimize)
        self.bar.close_clicked.connect(QApplication.instance().quit)
        self.bar.moved.connect(self._save_position)
        self.bar_rule = rule()

        dd = backend.dd
        can_apply = backend.applier is not None
        backend.auto_apply = settings["auto_apply"]
        self.panels = {
            "offline": OfflinePanel(),
            "champselect": ChampSelectPanel(dd),
            "ingame": IngamePanel(dd),
            "settings": SettingsPanel(settings, {
                "version": dd.version,
                "builds": len([k for k in backend.builds if not k.startswith("_")]),
                "can_apply": can_apply,
            }),
        }
        self.panels["champselect"].apply_requested.connect(backend.request_apply)
        self.panels["ingame"].set_font_size(settings["font_size"])
        self.panels["settings"].changed.connect(self._on_setting)
        self.panels["settings"].refresh_icons.connect(self.load_icons)

        box = vbox(0, (1, 1, 1, 1))
        box.addWidget(self.bar)
        box.addWidget(self.bar_rule)
        for panel in self.panels.values():
            box.addWidget(panel, 1)
            panel.resized.connect(self._fit)
            panel.hide()
        self.setLayout(box)
        self.panels["offline"].show_data({"client": False, "phase": None})

        self._restore_position()
        self._show_page()

        # 클릭이 지나가게 해 둔 창에는 Qt 단축키가 안 온다. 그래서 키 상태를 직접 읽는다.
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        self._hotkey_down = False
        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.timeout.connect(self._poll_hotkey)
        self._hotkey_timer.start(HOTKEY_MS)

    # -- 상태 --------------------------------------------------------------
    @property
    def page(self):
        return "settings" if self.settings_open else self.state

    def set_state(self, state, data):
        if self.hud_layer is not None:    # 먼저 알려야 아래에서 '층이 떠 있나'를 바로 안다
            self.hud_layer.set_state(state, data)
        self.panels[state].show_data(data)
        if state != self.state:
            self.state = state
            self._show_page()
            if (state != "offline" and not self.settings_open and not self.isVisible()
                    and not self._hud_hide):
                self.show()       # 트레이에 숨어 있어도 방에 들어가면 다시 나온다
        self._sync_hud_hide()
        self._update_status(state, data)

    def _sync_hud_hide(self):
        """게임 중 곳곳 표시 층이 떠 있으면 큰 창은 기본으로 숨긴다(같은 정보를 두 번 띄우지 않으려고).
        설정 '게임 중 큰 창도 띄우기'를 켜거나 F8 로 클릭을 켜면 다시 나온다. 조건이 바뀔 때만 움직여서
        트레이 '열기'로 손수 띄운 창을 다음 갱신이 곧바로 다시 숨기지 않는다."""
        want = bool(self.page == "ingame" and self.hud_layer is not None and self.hud_layer.active
                    and not self.settings.get("classic_panel") and self.click_through)
        if want == self._hud_hide:
            return
        self._hud_hide = want
        if want:
            self.hide()
        else:
            self.show()

    def open_settings(self, on):
        self.settings_open = on
        self._show_page()
        if on:
            self.show()
            self.raise_()
            self.activateWindow()

    def _update_status(self, state, data):
        if state == "champselect":
            self.bar.set_status("챔피언 선택", COLORS["blue"])
        elif state == "ingame":
            self.bar.set_status("게임 중", COLORS["green"])
        elif data.get("client"):
            self.bar.set_status("연결됨", COLORS["green"])
        else:
            self.bar.set_status("")       # 대기 화면 한가운데에 같은 표시등이 있다

    def _show_page(self):
        page = self.page
        overlay = page == "ingame"
        for name, panel in self.panels.items():
            panel.setVisible(name == page)
        self.bar.setVisible(not overlay)
        self.bar_rule.setVisible(not overlay)
        self.bar.set_page("설정" if page == "settings" else "롤 코치",
                          sub_page=page == "settings")
        self._apply_window_mode()
        self._fit()
        self.update()
        self._sync_hud_hide()

    def _apply_window_mode(self):
        """게임 중에는 작업 표시줄에서 빠지고 클릭이 지나가는 오버레이가 된다."""
        overlay = self.page == "ingame"
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        if overlay:
            flags |= Qt.Tool
            if self.click_through:
                flags |= Qt.WindowTransparentForInput
        self.panels["ingame"].set_click_through(self.click_through)
        if flags != self.windowFlags():
            visible = self.isVisible()
            self.setWindowFlags(flags)    # 플래그를 바꾸면 창이 숨는다
            if visible:
                self.show()

    def _fit(self):
        page = self.page
        width = WIDTHS[page]
        height = self.panels[page].preferred_height(width - 2) + 2
        if page != "ingame":
            height += titlebar.HEIGHT + 1
        screen = QApplication.screenAt(self.geometry().center()) \
            or QApplication.primaryScreen()
        if screen is not None and self.limit_height:
            height = min(height, int(screen.availableGeometry().height()
                                     * MAX_HEIGHT_RATIO))
        if (width, height) != (self.width(), self.height()):
            self.setFixedSize(width, height)

    # -- 설정 --------------------------------------------------------------
    def _on_setting(self, name, value):
        self.settings[name] = value
        if name == "auto_apply":
            self.backend.auto_apply = value
        elif name == "font_size":
            self.panels["ingame"].set_font_size(value)
        elif name == "opacity":
            self.update()
        elif name == "classic_panel":
            self._sync_hud_hide()
        self._save_position()

    def load_icons(self):
        if self._loader is not None and self._loader.isRunning():
            return
        self._loader = ImageLoader(self.backend.dd, self.backend.build_item_ids())
        self._loader.progress.connect(self._on_icon_progress)
        self._loader.finished_with.connect(self._on_icons_done)
        self.panels["settings"].set_icon_state("아이콘 확인하는 중", busy=True)
        self._loader.start()

    def _on_icon_progress(self, done, total):
        text = "아이콘 받는 중 %d/%d" % (done, total)
        self.panels["offline"].set_note(text)
        self.panels["settings"].set_icon_state(text, busy=True)

    def _on_icons_done(self, got, failed):
        if failed:
            text = "아이콘 %d개를 못 받음. 인터넷 연결을 확인할 것" % failed
        else:
            text = "아이콘이 다 준비됨"
        self.panels["offline"].set_note(text if failed else "")
        self.panels["settings"].set_icon_state(text)
        if got:
            QPixmapCache.clear()
            for panel in self.panels.values():
                panel.refresh()

    # -- 창 ----------------------------------------------------------------
    def minimize(self):
        if self.tray is not None:
            self.hide()
            if not self.settings.get("tray_hint_shown"):
                self.settings["tray_hint_shown"] = True
                self._save_position()
                self.tray.showMessage("롤 코치", "트레이에 숨겨 둠. 챔피언 선택에 들어가면 다시 나옴",
                                 QSystemTrayIcon.Information, 4000)
        else:
            self.showMinimized()

    def _poll_hotkey(self):
        if self._user32 is None:
            return
        pressed = bool(self._user32.GetAsyncKeyState(VK_F8) & 0x8000)
        if pressed and not self._hotkey_down and self.page == "ingame":
            self.click_through = not self.click_through
            self._apply_window_mode()
            self._sync_hud_hide()
        self._hotkey_down = pressed

    def _restore_position(self):
        x, y = self.settings.get("x"), self.settings.get("y")
        screen = QApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else None
        if not isinstance(x, int) or not isinstance(y, int) or (
                area is not None and not area.adjusted(-200, 0, 0, -60).contains(x, y)):
            # 처음엔 화면 오른쪽 위
            x = area.right() - WIDTHS["champselect"] - 24 if area is not None else 40
            y = area.top() + 24 if area is not None else 40
        self.move(x, y)

    def _save_position(self):
        self.settings["x"], self.settings["y"] = self.x(), self.y()
        self.save_settings(self.settings)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        fill = QColor(COLORS["bg"])
        if self.page == "ingame":
            fill.setAlphaF(self.settings["opacity"] / 100.0)
        painter.setBrush(fill)
        painter.setPen(QPen(QColor(COLORS["border"]), 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

    # 게임 중에는 타이틀바가 없으니 창 아무 데나 잡고 끈다(F8 로 클릭을 켰을 때).
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.page == "ingame":
            self._drag = event.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag)

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            self._save_position()
