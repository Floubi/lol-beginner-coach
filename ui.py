import ctypes
import json
import os
import sys

from PyQt5.QtCore import QPoint, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

import wrapko

POLL_MS = 1000
HOTKEY_MS = 120
VK_F8 = 0x77
FOOTER = "F8: 클릭 켜기/끄기 (켜면 끌어서 옮길 수 있음)"

# 패널 폭(px)과 글자가 들어갈 칸 수. 17px 한글 한 글자 = 2칸 = 약 17px 이므로
# 68칸 ~= 578px, 좌우 여백 18+18 을 더해 614px. 여유를 두고 620 으로 잡았다.
PANEL_W = 620
WRAP_COLS = 68


class Poller(QThread):
    updated = pyqtSignal(object)

    def __init__(self, resolve):
        super().__init__()
        self.resolve = resolve
        self._running = True

    def run(self):
        while self._running:
            try:
                _state, lines = self.resolve()
            except Exception:
                lines = ["[오류]", "자료를 읽는 중 문제가 생김 — 잠시 뒤 다시 시도합니다"]
            self.updated.emit(lines)
            self.msleep(POLL_MS)

    def stop(self):
        self._running = False


class Overlay(QWidget):
    def __init__(self, config_path):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.config_path = config_path
        self.click_through = True
        self.drag_offset = None
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self.label = QLabel("불러오는 중")
        self.label.setTextFormat(Qt.PlainText)
        self.label.setStyleSheet(
            "QLabel { color: #f2f5f8;"
            " font-family: 'Malgun Gothic', 'Noto Sans KR', sans-serif;"
            " font-size: 17px; font-weight: 600; }"
        )
        self.footer = QLabel(FOOTER)
        self.footer.setTextFormat(Qt.PlainText)
        self.footer.setStyleSheet(
            "QLabel { color: #7d8893;"
            " font-family: 'Malgun Gothic', 'Noto Sans KR', sans-serif;"
            " font-size: 12px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(8)
        layout.addWidget(self.label)
        layout.addWidget(self.footer)

        self.setFixedWidth(PANEL_W)
        self._restore_position()
        self._apply_click_through()

        # Qt shortcuts never fire while the window is transparent for input, so the
        # toggle has to come from outside Qt's event stream. GetAsyncKeyState is the
        # cheapest global read on Windows; other platforms get no hotkey.
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        self._hotkey_down = False
        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.timeout.connect(self._poll_hotkey)
        self._hotkey_timer.start(HOTKEY_MS)

    def set_lines(self, lines):
        # 줄을 여기서 미리 접는다. Qt 의 setWordWrap 은 adjustSize() 가 높이를 잘못 재서
        # 아랫줄이 잘린다. 접지 않으면 상대 챔피언 설명이 오른쪽으로 787px 까지 나가 잘린다(실측).
        self.label.setText("\n".join(wrapko.wrap_lines(lines, WRAP_COLS)))
        self.adjustSize()
        self.setFixedWidth(PANEL_W)

    def _apply_click_through(self):
        self.setWindowFlag(Qt.WindowTransparentForInput, self.click_through)
        self.footer.setText(FOOTER if self.click_through else FOOTER + "  [지금 클릭 켜짐]")
        self.show()

    def _poll_hotkey(self):
        if self._user32 is None:
            return
        pressed = bool(self._user32.GetAsyncKeyState(VK_F8) & 0x8000)
        if pressed and not self._hotkey_down:
            self.click_through = not self.click_through
            self._apply_click_through()
        self._hotkey_down = pressed

    def _restore_position(self):
        x, y = 40, 40
        try:
            with open(self.config_path, encoding="utf-8") as f:
                saved = json.load(f)
            x, y = int(saved["x"]), int(saved["y"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.move(x, y)

    def _save_position(self):
        try:
            tmp = self.config_path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"x": self.x(), "y": self.y()}, f)
            os.replace(tmp, self.config_path)
        except OSError:
            pass

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor(8, 11, 16, 232))
        painter.setPen(QColor(70, 82, 96, 255))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 10, 10)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_offset = event.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if self.drag_offset is not None:
            self.drag_offset = None
            self._save_position()


def run(resolve, config_path):
    app = QApplication(sys.argv)
    overlay = Overlay(config_path)
    poller = Poller(resolve)
    poller.updated.connect(overlay.set_lines)
    app.aboutToQuit.connect(poller.stop)
    poller.start()
    overlay.show()
    return app.exec_()
