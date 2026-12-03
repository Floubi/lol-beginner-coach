"""챔피언 선택 화면: 내 챔피언, 룬, 스펠, 아이템 순서, 상대."""
from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QFrame, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .common import (COLORS, TREE_COLORS, Card, IconLabel, Panel, clear_layout, hbox,
                     label, pill, vbox)

APPLY_TIP = "룬, 스펠, 아이템 세트를 롤 클라이언트에 넣어 줌"


class ChampSelectPanel(Panel):
    apply_requested = pyqtSignal()

    def __init__(self, dd):
        super().__init__()
        self.dd = dd
        self.content = QWidget()
        self.stack = QVBoxLayout(self.content)
        self.stack.setContentsMargins(12, 4, 12, 12)
        self.stack.setSpacing(10)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.content)

        outer = vbox(0)
        outer.addWidget(self.scroll)
        self.setLayout(outer)

    def preferred_height(self, width):
        self.polish_all()
        return self.stack.totalHeightForWidth(width)

    def populate(self, data):
        clear_layout(self.stack)
        if data.get("picked"):
            self.stack.addWidget(self._header(data))
            if data.get("runes"):
                self.stack.addWidget(self._rune_card(data["runes"]))
            if data.get("spells"):
                self.stack.addWidget(self._spell_card(data["spells"]))
            self.stack.addWidget(self._item_card(data.get("items") or []))
            if data.get("situational"):
                self.stack.addWidget(self._situational_card(data["situational"]))
            if data.get("skill_line"):
                card = Card("스킬 순서", spacing=6)
                card.add(label(data["skill_line"].replace("스킬: ", "", 1), "strong", wrap=True))
                self.stack.addWidget(card)
        else:
            self.stack.addWidget(self._empty_card(data))
        self.stack.addWidget(self._enemy_card(data))
        self.stack.addStretch(1)

    # -- 내 챔피언 ------------------------------------------------------------
    def _header(self, data):
        card = Card(margins=(14, 14, 14, 14))
        row = hbox(14)
        row.addWidget(IconLabel(self.dd.champion_icon_path(data["champion_id"]), 64,
                                ring=COLORS["blue"], crop=0.07))
        text = vbox(6)
        text.addStretch(1)
        text.addWidget(label(data["champion_name"], "h1"))
        tags = hbox(6)
        if data.get("position"):
            tags.addWidget(pill("배정 %s" % data["position"], "blue"))
        elif data.get("role"):
            tags.addWidget(pill(data["role"], "blue"))
        if data.get("class"):
            tags.addWidget(label(data["class"], "muted"))
        tags.addStretch(1)
        text.addLayout(tags)
        text.addStretch(1)
        row.addLayout(text, 1)
        status = self._apply_status(data.get("apply"))
        if status is not None:
            row.addLayout(status)
        card.add(row)
        if not data.get("has_build", True):
            card.add(label("저장된 빌드가 없어서 기본 조언만 보여 줌", "warn", wrap=True))
        return card

    def _apply_status(self, state):
        """오른쪽 위의 적용 상태. 자동으로 들어갔으면 표시만, 아니면 누르는 버튼."""
        if not state or state == "none":
            return None
        box = vbox(6)
        box.addStretch(1)
        if state == "applied":
            w = pill("자동 적용됨 ✓", "green")
        elif state == "working":
            w = pill("적용하는 중", "gray")
        elif state == "waiting":
            w = pill("픽 확정 뒤 적용", "gray")
        else:
            if state == "failed":
                box.addWidget(pill("적용 안 됨", "red"), 0, Qt.AlignRight)
            w = QPushButton("다시 적용 ▶" if state == "failed" else "적용 ▶")
            w.setProperty("kind", "primary")
            w.setCursor(Qt.PointingHandCursor)
            w.clicked.connect(self.apply_requested)
        w.setToolTip(APPLY_TIP)
        box.addWidget(w, 0, Qt.AlignRight)
        box.addStretch(1)
        return box

    def _empty_card(self, data):
        card = Card(margins=(18, 22, 18, 22), spacing=6)
        card.add(label("챔피언을 고르는 중", "h2", align=Qt.AlignCenter))
        card.add(label("챔피언을 고르면 룬과 아이템 순서가 여기 뜸", "muted", wrap=True,
                       align=Qt.AlignCenter))
        if data.get("position"):
            tag = hbox()
            tag.addStretch(1)
            tag.addWidget(pill("배정 %s" % data["position"], "blue"))
            tag.addStretch(1)
            card.body.addSpacing(6)
            card.add(tag)
        return card

    # -- 룬 -------------------------------------------------------------------
    # 롤 클라이언트의 룬 화면과 같은 배치(왼쪽 주 계열, 오른쪽 보조 계열과 능력치 조각)로 둔다.
    # 자동 적용이 안 됐을 때 보고 그대로 따라 찍을 수 있어야 하기 때문이다.
    def _rune_card(self, runes):
        card = Card("룬")
        primary_color = TREE_COLORS.get(runes["primary_tree"]["id"], COLORS["muted"])
        second_color = TREE_COLORS.get(runes["secondary_tree"]["id"], COLORS["muted"])

        left = vbox(8)
        left.addLayout(self._tree_title(runes["primary_tree"], primary_color))
        left.addLayout(self._rune_row(runes["keystone"], 48, primary_color, "h2"))
        for rune in runes["primary_picks"]:
            left.addLayout(self._rune_row(rune, 32, primary_color))
        left.addStretch(1)

        right = vbox(8)
        right.addLayout(self._tree_title(runes["secondary_tree"], second_color))
        for rune in runes["secondary_picks"]:
            right.addLayout(self._rune_row(rune, 32, second_color))
        if runes.get("shards"):
            right.addSpacing(4)
            for shard in runes["shards"]:
                right.addLayout(self._rune_row(shard, 24, COLORS["line"], "muted"))
        right.addStretch(1)

        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background: %s;" % COLORS["border"])

        columns = hbox(12)
        columns.addLayout(left, 1)
        columns.addWidget(divider)
        columns.addLayout(right, 1)
        card.add(columns)
        return card

    def _tree_title(self, tree, color):
        row = hbox(6)
        row.addWidget(IconLabel(self.dd.rune_icon_path(tree["id"]), 18, shape="circle"))
        name = label(tree["name"], "strong")
        name.setStyleSheet("color: %s; font-size: 13px;" % color)
        row.addWidget(name)
        row.addStretch(1)
        return row

    def _rune_row(self, rune, size, ring, role=None):
        row = hbox(8)
        slot = hbox(0)
        slot.addWidget(IconLabel(self.dd.rune_icon_path(rune["id"]), size, shape="rune",
                                 ring=ring), 0, Qt.AlignCenter)
        # 키스톤(48)과 작은 룬(32)의 글자 시작 자리를 맞추지 않는다: 키스톤이 한 단 위라는 게 보여야 한다.
        row.addLayout(slot)
        row.addWidget(label(rune["name"], role, wrap=True), 1)
        return row

    # -- 스펠 -----------------------------------------------------------------
    def _spell_card(self, spells):
        card = Card("스펠")
        row = hbox(18)
        for spell in spells:
            one = hbox(8)
            one.addWidget(IconLabel(self.dd.spell_icon_path(spell["id"]), 40))
            one.addWidget(label(spell["name"], "strong"))
            row.addLayout(one)
        row.addStretch(1)
        card.add(row)
        return card

    # -- 아이템 ---------------------------------------------------------------
    def _item_card(self, items):
        card = Card("아이템 순서", spacing=12)
        if not items:
            card.add(label("추천 아이템 없음", "muted"))
        for i, item in enumerate(items, 1):
            row = hbox(10)
            step = label(str(i), "step", align=Qt.AlignCenter)
            row.addWidget(step, 0, Qt.AlignTop)
            row.addWidget(IconLabel(self.dd.item_icon_path(item["id"]), 32), 0, Qt.AlignTop)
            text = vbox(2)
            head = hbox(8)
            head.addWidget(label(item["name"], "strong"), 1)
            head.addWidget(label("%dG" % item["cost"], "gold"))
            text.addLayout(head)
            if item["note"]:
                text.addWidget(label(item["note"], "muted", wrap=True))
            if item["warning"]:
                text.addWidget(label("⚠ " + item["warning"], "warn", wrap=True))
            row.addLayout(text, 1)
            card.add(row)
        return card

    def _situational_card(self, picks):
        """상대 픽을 보고 고수들이 평소보다 훨씬 많이 사는 것. 게임 중에도 같은 기준으로 순서에 끼워 넣는다."""
        card = Card("상대 보고 챙길 것", spacing=10)
        for p in picks:
            row = hbox(10)
            row.addWidget(IconLabel(self.dd.item_icon_path(p["id"]), 28), 0, Qt.AlignTop)
            text = vbox(2)
            text.addWidget(label(p["name"], "strong"))
            text.addWidget(label(p["why"], "warn", wrap=True))
            row.addLayout(text, 1)
            card.add(row)
        return card

    # -- 상대 -----------------------------------------------------------------
    def _enemy_card(self, data):
        card = Card("상대", spacing=12)
        enemies = data.get("enemies") or []
        for enemy in enemies:
            row = hbox(10)
            row.addWidget(IconLabel(self.dd.champion_icon_path(enemy["champion_id"]), 32,
                                    shape="circle", ring=COLORS["red"], crop=0.07),
                          0, Qt.AlignTop)
            text = vbox(2)
            text.addWidget(label(enemy["name"], "strong"))
            text.addWidget(label(enemy["tip"], "muted", wrap=True))
            row.addLayout(text, 1)
            card.add(row)
        hidden = data.get("hidden_enemies", 0)
        if not enemies:
            card.add(label("상대 픽이 아직 안 보임", "muted"))
        elif hidden:
            card.add(label("아직 안 보인 상대 %d명" % hidden, "faint"))
        return card
