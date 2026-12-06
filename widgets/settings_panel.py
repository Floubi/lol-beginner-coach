"""설정 화면. 고른 값은 바로 적용되고 overlay_config.json 에 남는다."""
from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QButtonGroup, QPushButton, QSlider

from .common import Card, Panel, Toggle, hbox, label, pill, vbox

FONT_CHOICES = (("small", "작게"), ("normal", "보통"), ("large", "크게"))
OPACITY_RANGE = (50, 100)


class SettingsPanel(Panel):
    changed = pyqtSignal(str, object)     # (설정 이름, 값)
    refresh_icons = pyqtSignal()

    def __init__(self, settings, facts):
        """facts: 화면에 보여 줄 사실들 {version, builds, can_apply}."""
        super().__init__()
        box = vbox(10, (12, 4, 12, 12))
        box.addWidget(self._apply_card(settings, facts))
        box.addWidget(self._overlay_card(settings))
        box.addWidget(self._hotkey_card())
        box.addWidget(self._data_card(facts))
        box.addStretch(1)
        self.setLayout(box)

    def populate(self, data):
        pass

    def _apply_card(self, settings, facts):
        card = Card("자동 적용", spacing=6)
        row = hbox(10)
        row.addWidget(label("룬, 스펠, 아이템 세트 자동 적용", "strong"), 1)
        self.auto = Toggle(settings["auto_apply"] and facts["can_apply"])
        self.auto.setEnabled(facts["can_apply"])
        self.auto.setAccessibleName("룬, 스펠, 아이템 세트 자동 적용")
        self.auto.toggled.connect(lambda on: self.changed.emit("auto_apply", on))
        row.addWidget(self.auto)
        card.add(row)
        if facts["can_apply"]:
            note = "챔피언을 확정하면 롤 클라이언트에 바로 넣어 줌. 끄면 [적용 ▶] 버튼을 눌러야 들어감"
        else:
            note = "지금은 쓸 수 없음. 연습 자료로 돌리는 중이거나 자동 적용 기능을 빼고 켰음"
        card.add(label(note, "muted", wrap=True))
        return card

    def _overlay_card(self, settings):
        card = Card("게임 중 오버레이", spacing=12)

        size_row = hbox(0)
        size_row.addWidget(label("글자 크기"), 1)
        group = QButtonGroup(self)
        for i, (key, text) in enumerate(FONT_CHOICES):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setProperty("kind", "seg")
            button.setProperty("pos", ("first", "mid", "last")[i])
            button.setCursor(Qt.PointingHandCursor)
            button.setChecked(key == settings["font_size"])
            button.clicked.connect(lambda _on, k=key: self.changed.emit("font_size", k))
            group.addButton(button)
            size_row.addWidget(button)
        card.add(size_row)

        opacity_row = hbox(12)
        opacity_row.addWidget(label("바탕 진하기"))
        slider = QSlider(Qt.Horizontal)
        slider.setRange(*OPACITY_RANGE)
        slider.setValue(settings["opacity"])
        slider.setAccessibleName("오버레이 바탕 진하기")
        self.opacity_text = label("%d%%" % settings["opacity"], "muted",
                                  align=Qt.AlignRight | Qt.AlignVCenter)
        self.opacity_text.setFixedWidth(40)
        slider.valueChanged.connect(self._on_opacity)
        opacity_row.addWidget(slider, 1)
        opacity_row.addWidget(self.opacity_text)
        card.add(opacity_row)

        # 게임 중엔 정보를 HUD 옆에 뿌리는 층이 따로 뜬다. 예전 큰 창이 필요한 사람을 위해 남겨 둔 스위치.
        classic_row = hbox(10)
        classic_row.addWidget(label("게임 중 큰 창도 띄우기"), 1)
        classic = Toggle(bool(settings.get("classic_panel")))
        classic.setAccessibleName("게임 중 큰 창도 띄우기")
        classic.toggled.connect(lambda on: self.changed.emit("classic_panel", on))
        classic_row.addWidget(classic)
        card.add(classic_row)
        return card

    def _on_opacity(self, value):
        self.opacity_text.setText("%d%%" % value)
        self.changed.emit("opacity", value)

    def _hotkey_card(self):
        card = Card("단축키", spacing=6)
        row = hbox(10)
        row.addWidget(label("게임 중 클릭 켜기/끄기"), 1)
        row.addWidget(pill("F8", "gray"))
        card.add(row)
        card.add(label("평소엔 클릭이 오버레이를 그냥 지나감. 켜면 끌어서 옮길 수 있음",
                       "muted", wrap=True))
        focus_row = hbox(10)
        focus_row.addWidget(label("게임 화면 표시 줄이기"), 1)
        focus_row.addWidget(pill("Shift+Tab", "gray"))
        card.add(focus_row)
        card.add(label("미니맵 타이머와 이길 확률만 남김. 한 번 더 누르면 다 보임",
                       "muted", wrap=True))
        return card

    def _data_card(self, facts):
        card = Card("데이터", spacing=6)
        for name, value in (("패치", facts["version"]),
                            ("빌드", "챔피언 %d명" % facts["builds"])):
            row = hbox(10)
            row.addWidget(label(name, "muted"))
            row.addStretch(1)
            row.addWidget(label(value))
            card.add(row)
        row = hbox(10)
        self.icon_state = label("", "muted", wrap=True)
        row.addWidget(self.icon_state, 1)
        self.icon_button = QPushButton("빠진 아이콘 받기")
        self.icon_button.setCursor(Qt.PointingHandCursor)
        self.icon_button.clicked.connect(self.refresh_icons)
        row.addWidget(self.icon_button)
        card.body.addSpacing(4)
        card.add(row)
        return card

    def set_icon_state(self, text, busy=False):
        self.icon_state.setText(text)
        self.icon_button.setEnabled(not busy)
