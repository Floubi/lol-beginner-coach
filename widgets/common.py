"""여러 패널이 같이 쓰는 것: 색, 아이콘 그리기, 카드, 작은 부품."""
from __future__ import annotations

from PyQt5.QtCore import QRectF, QSize, Qt, QVariantAnimation, pyqtSignal
from PyQt5.QtGui import (QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap,
                         QPixmapCache)
from PyQt5.QtWidgets import (QAbstractButton, QApplication, QFrame, QHBoxLayout,
                             QLabel, QSizePolicy, QVBoxLayout, QWidget)

COLORS = {
    "bg": "#0a0e14", "card": "#111827", "border": "#1e293b", "line": "#334155",
    "text": "#f1f5f9", "muted": "#94a3b8", "faint": "#64748b",
    "blue": "#3b82f6", "red": "#ef4444", "yellow": "#eab308", "green": "#22c55e",
}

# 룬 계열마다 게임 안에서 쓰는 색. 아이콘 테두리에 써서 주 계열·보조 계열을 한눈에 가른다.
TREE_COLORS = {
    8000: "#c8aa6e",   # 정밀
    8100: "#dc4747",   # 지배
    8200: "#8b9cf7",   # 마법
    8300: "#49aab9",   # 영감
    8400: "#3fbf6f",   # 결의
}


def _dpr():
    app = QApplication.instance()
    return app.devicePixelRatio() if app else 1.0


def icon_pixmap(path, size, shape="rounded", ring=None, crop=0.0):
    """아이콘 파일을 size 픽셀 그림으로 만든다. 한 번 만든 것은 QPixmapCache 에 둔다.

    shape: rounded(모서리 둥근 네모) / circle(동그랗게 자름) / rune(어두운 원 위에 얹음)
    ring : 테두리 색. crop: 가장자리를 이 비율만큼 잘라 낸다(챔피언 그림의 검은 테).
    """
    dpr = _dpr()
    key = "lolcoach|%s|%d|%s|%s|%.2f|%.2f" % (path, size, shape, ring, crop, dpr)
    cached = QPixmapCache.find(key)
    if cached is not None and not cached.isNull():
        return cached
    px = int(round(size * dpr))
    src = QPixmap(path)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    full = QRectF(0, 0, px, px)
    pen_w = max(1.0, 1.5 * dpr) if ring else 0.0
    body = full.adjusted(pen_w / 2, pen_w / 2, -pen_w / 2, -pen_w / 2)
    clip = QPainterPath()
    if shape == "rounded":
        r = px * 0.19
        clip.addRoundedRect(body, r, r)
    else:
        clip.addEllipse(body)
    p.setClipPath(clip)
    if shape == "rune":
        p.fillRect(full, QColor(COLORS["bg"]))
        inset = px * 0.08
        target = full.adjusted(inset, inset, -inset, -inset)
    else:
        p.fillRect(full, QColor(COLORS["border"]))
        target = full
    if not src.isNull():
        cut = src.width() * crop
        source = QRectF(cut, cut, src.width() - 2 * cut, src.height() - 2 * cut)
        p.drawPixmap(target, src, source)
    p.setClipping(False)
    if ring:
        p.setPen(QPen(QColor(ring), pen_w))
        p.setBrush(Qt.NoBrush)
        p.drawPath(clip)
    p.end()
    out.setDevicePixelRatio(dpr)
    QPixmapCache.insert(key, out)
    return out


class IconLabel(QLabel):
    """크기가 고정된 아이콘 한 칸."""

    def __init__(self, path, size, shape="rounded", ring=None, crop=0.0, tip=None):
        super().__init__()
        self.setFixedSize(size, size)
        self.setPixmap(icon_pixmap(path, size, shape, ring, crop))
        if tip:
            self.setToolTip(tip)


def label(text="", role=None, wrap=False, align=None):
    """theme.qss 의 QLabel[role=...] 를 입힌 글자."""
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    if role:
        w.setProperty("role", role)
    if wrap:
        w.setWordWrap(True)
        w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
    if align is not None:
        w.setAlignment(align)
    return w


def pill(text, color="gray"):
    w = QLabel(text)
    w.setProperty("pill", color)
    w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return w


def restyle(widget, **props):
    """동적 속성을 바꾼 뒤 스타일을 다시 입힌다(QSS 는 속성이 바뀌어도 저절로 안 바뀐다)."""
    for name, value in props.items():
        widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def rule():
    line = QFrame()
    line.setProperty("rule", "true")
    line.setFixedHeight(1)
    return line


class Card(QFrame):
    """둥근 모서리 카드. 제목을 주면 맨 위에 작은 회색 제목이 붙는다."""

    def __init__(self, title=None, kind="true", margins=(14, 12, 14, 14), spacing=10):
        super().__init__()
        self.setProperty("card", kind)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)
        self.header = None
        if title:
            self.header = QHBoxLayout()
            self.header.setContentsMargins(0, 0, 0, 0)
            self.header.setSpacing(8)
            self.header.addWidget(label(title, "section"))
            self.header.addStretch(1)
            self.body.addLayout(self.header)

    def add(self, item, *args):
        if isinstance(item, QWidget):
            self.body.addWidget(item, *args)
        else:
            self.body.addLayout(item, *args)
        return item


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()        # 한 번만 꺼낸다: 부모를 떼면 Python 참조 없는 위젯은 바로 지워져 다시 꺼내면 None
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def hbox(spacing=8, margins=(0, 0, 0, 0)):
    box = QHBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return box


def vbox(spacing=4, margins=(0, 0, 0, 0)):
    box = QVBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return box


class Led(QWidget):
    """연결 상태 표시등. pulse 를 켜면 숨 쉬듯 밝기가 바뀐다(찾는 중이라는 뜻)."""

    def __init__(self, size=10, color=COLORS["red"]):
        super().__init__()
        self._d = size
        self._color = QColor(color)
        self._level = 1.0
        self.setFixedSize(size + 8, size + 8)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(1.0)
        self._anim.setKeyValueAt(0.5, 0.35)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1600)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_level)

    def _on_level(self, value):
        self._level = float(value)
        self.update()

    def set_state(self, color, pulse=False):
        self._color = QColor(color)
        if pulse and self._anim.state() != QVariantAnimation.Running:
            self._anim.start()
        elif not pulse:
            self._anim.stop()
            self._level = 1.0
        self.update()

    # 안 보일 때는 멈춘다. 게임 중에 뒤에서 계속 돌면 CPU 만 쓴다.
    def hideEvent(self, event):
        if self._anim.state() == QVariantAnimation.Running:
            self._anim.pause()

    def showEvent(self, event):
        if self._anim.state() == QVariantAnimation.Paused:
            self._anim.resume()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = self.rect().center()
        glow = QColor(self._color)
        glow.setAlphaF(0.22 * self._level)
        p.setBrush(glow)
        p.drawEllipse(c, self._d / 2 + 3, self._d / 2 + 3)
        core = QColor(self._color)
        core.setAlphaF(0.45 + 0.55 * self._level)
        p.setBrush(core)
        p.drawEllipse(c, self._d / 2, self._d / 2)


class Toggle(QAbstractButton):
    """켜고 끄는 스위치."""

    def __init__(self, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(38, 22)

    def sizeHint(self):
        return QSize(38, 22)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(COLORS["blue"] if self.isChecked() else COLORS["line"]))
        p.drawRoundedRect(QRectF(0, 0, 38, 22), 11, 11)
        p.setBrush(QColor("#ffffff"))
        x = 19 if self.isChecked() else 3
        p.drawEllipse(QRectF(x, 3, 16, 16))
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#93c5fd"), 1))
            p.drawRoundedRect(QRectF(0.5, 0.5, 37, 21), 10.5, 10.5)


class GlyphButton(QAbstractButton):
    """타이틀바용 작은 버튼. 글꼴에 기대지 않으려고 모양을 직접 그린다.

    glyph: minimize / close / settings / back
    """

    def __init__(self, glyph, tip, danger=False):
        super().__init__()
        self.glyph = glyph
        self.danger = danger
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setFixedSize(30, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse() and self.isEnabled()
        if hover or self.isDown():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(COLORS["red"] if self.danger else COLORS["border"]))
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        color = QColor("#ffffff" if hover else COLORS["muted"])
        p.setPen(QPen(color, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx, cy = self.width() / 2, self.height() / 2
        if self.glyph == "minimize":
            p.drawLine(int(cx - 5), int(cy + 4), int(cx + 5), int(cy + 4))
        elif self.glyph == "close":
            p.drawLine(int(cx - 4), int(cy - 4), int(cx + 4), int(cy + 4))
            p.drawLine(int(cx + 4), int(cy - 4), int(cx - 4), int(cy + 4))
        elif self.glyph == "back":
            path = QPainterPath()
            path.moveTo(cx + 2, cy - 5)
            path.lineTo(cx - 3, cy)
            path.lineTo(cx + 2, cy + 5)
            p.drawPath(path)
        elif self.glyph == "settings":
            # 조절 막대 세 줄
            for dy, knob in ((-5, 3), (0, -3), (5, 1)):
                y = cy + dy
                p.drawLine(int(cx - 6), int(y), int(cx + 6), int(y))
                p.setBrush(QColor(COLORS["bg"]))
                p.drawEllipse(QRectF(cx + knob - 2, y - 2, 4, 4))


def app_icon(size=64):
    """앱 아이콘: 파란 네모 위에 위로 올라가는 꺾은선(실력이 오른다는 뜻)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(COLORS["blue"]))
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
    s = size / 64.0
    p.setPen(QPen(QColor("#ffffff"), 7 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    path = QPainterPath()
    path.moveTo(14 * s, 44 * s)
    path.lineTo(27 * s, 30 * s)
    path.lineTo(36 * s, 38 * s)
    path.lineTo(50 * s, 20 * s)
    p.drawPath(path)
    p.end()
    return QIcon(pm)


class Panel(QWidget):
    """패널 공통: 같은 자료가 또 오면 다시 그리지 않는다."""

    resized = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._last = None

    def show_data(self, data):
        if data == self._last:
            return
        self._last = data
        self.populate(data)
        self.resized.emit()

    def refresh(self):
        """아이콘을 새로 받았을 때처럼, 자료는 같아도 다시 그려야 할 때."""
        last, self._last = self._last, None
        if last is not None:
            self.show_data(last)

    def populate(self, data):
        raise NotImplementedError

    def polish_all(self):
        """스타일을 지금 입힌다. 창이 뜨기 전에는 글꼴 크기가 아직 안 정해져서 높이를 잘못 잰다.

        떠 있는 창에 새로 넣은 위젯은 Qt 가 다음 차례에야 보이게 한다. 그 전에 재면 레이아웃이
        빈 것으로 보고 높이 -1 을 돌려줘서 창이 제목줄 높이로 굳는다(같은 화면 안에서 자료만 바뀔 때).
        그래서 Qt 가 나중에 할 일(숨기라고 한 적 없는 위젯 보이기)을 지금 한다.
        """
        self.ensurePolished()
        visible = self.isVisible()
        for child in self.findChildren(QWidget):
            child.ensurePolished()
            if visible and child.isHidden() and not child.testAttribute(Qt.WA_WState_ExplicitShowHide):
                child.show()

    def preferred_height(self, width):
        """이 폭일 때 내용이 다 보이는 높이. 줄바꿈되는 글자가 있어서 폭을 알아야 잴 수 있다."""
        self.polish_all()
        layout = self.layout()
        if layout is not None and layout.hasHeightForWidth():
            return max(layout.totalHeightForWidth(width), self.minimumHeight())
        return max(self.sizeHint().height(), self.minimumHeight())
