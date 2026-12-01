"""프레임 없는 창에 붙이는 타이틀바: 아이콘, 이름, 상태, 설정·최소화·닫기."""
from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QLabel, QWidget

from .common import COLORS, GlyphButton, Led, app_icon, hbox

HEIGHT = 40


class TitleBar(QWidget):
    settings_clicked = pyqtSignal()
    back_clicked = pyqtSignal()
    minimize_clicked = pyqtSignal()
    close_clicked = pyqtSignal()
    moved = pyqtSignal()          # 끌어서 옮기기가 끝났을 때(자리 저장용)

    def __init__(self, title="롤 코치"):
        super().__init__()
        self.setObjectName("titleBar")
        self.setFixedHeight(HEIGHT)
        self._drag = None

        self.back = GlyphButton("back", "돌아가기")
        self.back.clicked.connect(self.back_clicked)
        self.back.hide()

        self.logo = QLabel()
        self.logo.setPixmap(app_icon(64).pixmap(18, 18))
        self.logo.setFixedSize(18, 18)

        self.title = QLabel(title)
        self.title.setObjectName("titleText")

        self.led = Led(8)
        self.status = QLabel("")
        self.status.setObjectName("statusText")

        self.settings = GlyphButton("settings", "설정")
        self.settings.clicked.connect(self.settings_clicked)
        minimize = GlyphButton("minimize", "최소화")
        minimize.clicked.connect(self.minimize_clicked)
        close = GlyphButton("close", "닫기", danger=True)
        close.clicked.connect(self.close_clicked)

        row = hbox(6, (12, 0, 6, 0))
        row.addWidget(self.back)
        row.addWidget(self.logo)
        row.addWidget(self.title)
        row.addSpacing(6)
        row.addWidget(self.led)
        row.addWidget(self.status)
        row.addStretch(1)
        row.addWidget(self.settings)
        row.addWidget(minimize)
        row.addWidget(close)
        self.setLayout(row)

    def set_status(self, text, color=COLORS["muted"], pulse=False):
        self.status.setText(text)
        self.led.set_state(color, pulse)
        self.led.setVisible(bool(text))

    def set_page(self, title, sub_page=False):
        """sub_page 면 로고 대신 돌아가기 화살표를 보여 준다(설정 화면)."""
        self.title.setText(title)
        self.back.setVisible(sub_page)
        self.logo.setVisible(not sub_page)
        self.settings.setVisible(not sub_page)
        self.led.setVisible(not sub_page and bool(self.status.text()))
        self.status.setVisible(not sub_page)

    # -- 끌어서 창 옮기기 -----------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPos() - self.window().frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.window().move(event.globalPos() - self._drag)

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            self.moved.emit()
