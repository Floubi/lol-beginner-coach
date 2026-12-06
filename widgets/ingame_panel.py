"""게임 중 오버레이: 다음 아이템, 오브젝트, 상대, (있으면) 쿨다운.

1초마다 자료가 오므로 통째로 다시 만들지 않는다. 틀은 한 번 짜 두고 글자만 바꾼다.
상대 목록처럼 줄 수가 바뀌는 곳만 내용이 달라졌을 때 다시 만든다.
"""
from __future__ import annotations

from html import escape

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QLabel

from .common import (COLORS, Card, IconLabel, Led, Panel, clear_layout, hbox,
                     icon_pixmap, label, restyle, vbox)

HINT = "F8: 클릭 켜기/끄기"
HINT_ON = "F8: 클릭 끄기 · 지금은 끌어서 옮길 수 있음"
FONT_PX = {"small": 14, "normal": 16, "large": 18}
BADGES = {"dragon": ("용", "#f97316"), "baron": ("바", "#a855f7")}


class IngamePanel(Panel):
    def __init__(self, dd):
        super().__init__()
        self.dd = dd
        self.setObjectName("ingamePanel")
        self._enemies = None
        self._where = []
        self._cooldowns = None
        self._item_id = None
        self._then_key = None

        # 머리줄
        self.led = Led(8, COLORS["green"])
        self.clock = label("", "h2")
        self.me = label("", "muted")
        head = hbox(6)
        head.addWidget(self.led)
        head.addWidget(label("게임 중", "h2"))
        head.addWidget(self.clock)
        head.addStretch(1)
        head.addWidget(self.me)

        self.notice = label("", "warn", wrap=True)
        self.skill_hint = label("", "ok", wrap=True)
        self.skill_hint.hide()
        # 내가 죽어 있을 때만: 부활 시간과 지금 상점에서 살 것
        self.dead_line = label("", "ok", wrap=True)
        self.dead_line.hide()

        # 다음 아이템
        self.item_card = Card("다음에 살 것", kind="overlay", margins=(12, 10, 12, 12),
                              spacing=8)
        self.item_icon = QLabel()
        self.item_icon.setFixedSize(36, 36)
        self.item_name = label("", "strong")
        self.item_cost = label("", "gold")
        self.item_progress = label("", "ok")
        # 돈이 모자랄 때 이번에 상점에서 살 부품(초보는 '뭘 사야 하나'를 여기서 본다)
        self.item_part = label("", "ok", wrap=True)
        self.item_part.hide()
        self.item_note = label("", "muted", wrap=True)
        # 상대 조합 때문에 앞으로 당긴 아이템이면 그 이유(경기 자료 수치)
        self.item_why = label("", "warn", wrap=True)
        self.item_why.hide()
        # 그다음에 살 것 1~2개(작은 아이콘+이름). 산 것은 빠지고 다음 것이 올라온다
        self.then_box = hbox(6)
        name_row = hbox(8)
        name_row.addWidget(self.item_name, 1)
        name_row.addWidget(self.item_cost)
        text = vbox(2)
        text.addLayout(name_row)
        text.addWidget(self.item_progress)
        text.addWidget(self.item_part)
        row = hbox(10)
        row.addWidget(self.item_icon, 0, Qt.AlignTop)
        row.addLayout(text, 1)
        self.item_card.add(row)
        self.item_card.add(self.item_note)
        self.item_card.add(self.item_why)
        self.item_card.add(self.then_box)

        # 오브젝트
        self.objective_card = Card("오브젝트", kind="overlay", margins=(12, 10, 12, 12),
                                   spacing=6)
        self.objective_rows = {}
        self.objective_swing = {}
        # 이길 확률(실제 솔랭 타임라인으로 학습한 모델). 모델이 없으면 숨김
        self.wp_line = label("", "muted")
        self.wp_line.hide()
        self.objective_card.add(self.wp_line)
        for key, (mark, color) in BADGES.items():
            badge = QLabel(mark)
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedSize(22, 22)
            badge.setStyleSheet(
                "background: %s; color: #0a0e14; border-radius: 11px;"
                " font-size: 12px; font-weight: 700;" % color)
            name = label("", "strong")
            when = label("", "muted")
            line = hbox(8)
            line.addWidget(badge)
            line.addWidget(name)
            line.addStretch(1)
            line.addWidget(when)
            self.objective_card.add(line)
            self.objective_rows[key] = (name, when)
            # 나와 있거나 곧 나올 때만: 잡으면 / 뺏기면 이길 확률이 몇 %p 바뀌나
            swing = label("", "faint")
            swing.hide()
            self.objective_card.add(swing)
            self.objective_swing[key] = swing

        # 상대
        self.enemy_card = Card("상대", kind="overlay", margins=(12, 10, 12, 12), spacing=8)
        self.enemy_box = vbox(8)
        self.enemy_card.add(self.enemy_box)

        # 화면 읽기(있을 때만)
        self.cooldown_card = Card("내 쿨다운", kind="overlay", margins=(12, 10, 12, 12),
                                  spacing=8)
        self.cooldown_box = hbox(6)
        self.cooldown_card.add(self.cooldown_box)
        self.screen_note = label("", "faint", wrap=True)
        self.cooldown_card.add(self.screen_note)

        self.hint = label(HINT, "faint")

        box = vbox(8, (12, 12, 12, 10))
        box.addLayout(head)
        box.addWidget(self.notice)
        box.addWidget(self.dead_line)
        box.addWidget(self.skill_hint)
        box.addWidget(self.item_card)
        box.addWidget(self.objective_card)
        box.addWidget(self.enemy_card)
        box.addWidget(self.cooldown_card)
        box.addWidget(self.hint)
        box.addStretch(1)
        self.setLayout(box)
        self.set_font_size("normal")

    def set_font_size(self, name):
        """초보가 싸우는 중에 한눈에 봐야 해서 본문이 다른 화면보다 크다(기본 16px)."""
        px = FONT_PX.get(name, FONT_PX["normal"])
        # 패널이 아직 한 번도 안 그려졌으면 두 번째 스타일시트가 안쪽 글자에 안 내려간다(실측).
        self.ensurePolished()
        self.setStyleSheet(
            "#ingamePanel QLabel { font-size: %dpx; }"
            "#ingamePanel QLabel[role=\"h2\"] { font-size: %dpx; }"
            "#ingamePanel QLabel[role=\"section\"] { font-size: %dpx; }"
            "#ingamePanel QLabel[role=\"muted\"] { font-size: %dpx; }"
            "#ingamePanel QLabel[role=\"faint\"] { font-size: 12px; }"
            % (px, px + 1, px - 3, px - 2))
        self.resized.emit()

    def set_click_through(self, on):
        self.hint.setText(HINT if on else HINT_ON)

    def populate(self, data):
        self.clock.setText(data.get("clock", ""))
        if not data.get("found_me"):
            self._show_notice("내 캐릭터를 못 찾음. 관전 중이면 안 뜸")
            for card in (self.item_card, self.objective_card, self.enemy_card,
                         self.cooldown_card, self.skill_hint, self.dead_line):
                card.hide()
            return
        self.me.setText(data.get("champion_name", ""))
        if data.get("has_build", True):
            self._show_notice("")
        else:
            self._show_notice("%s 빌드가 없어서 기본 조언만 보여 줌" % data["champion_name"])
        dead = data.get("dead_line")
        self.dead_line.setText(dead or "")
        self.dead_line.setVisible(bool(dead))
        self._render_skill(data)
        self._render_item(data)
        self._render_objectives(data.get("objectives") or [])
        self._render_winprob(data.get("winprob"))
        self._render_enemies(data.get("enemies") or [])
        self._render_cooldowns(data)

    def _show_notice(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def _render_skill(self, data):
        # 찍을 점수가 남았을 때만 보인다(레벨업 순간 알림)
        key = data.get("next_skill")
        self.skill_hint.setText("레벨업: %s 찍기" % key if key else "")
        self.skill_hint.setVisible(bool(key))

    def _render_item(self, data):
        self.item_card.show()
        item = data.get("next_item")
        if item is None:
            self._item_id = None
            self.item_icon.hide()
            self.item_cost.setText("")
            self.item_name.setText("추천 아이템을 다 샀음")
            self.item_progress.hide()
            self.item_part.hide()
            self.item_note.setText("남는 돈은 제어 와드랑 물약에 쓸 것")
            self.item_note.show()
            self.item_why.hide()
            self._render_then([])
            return
        if item["id"] != self._item_id:
            self._item_id = item["id"]
            self.item_icon.setPixmap(icon_pixmap(self.dd.item_icon_path(item["id"]), 36))
        self.item_icon.show()
        self.item_name.setText(item["name"])
        left = item.get("left", item["cost"])
        # 부품을 이미 가졌으면 실제로 더 낼 값을 보인다(상점도 그만큼만 받는다)
        self.item_cost.setText("%dG" % item["cost"] if left >= item["cost"] else "남은 %dG" % left)
        gold = data.get("gold", 0)
        if item["short"] <= 0:
            text, role = "지금 %dG — 살 수 있음" % gold, "ok"
        else:
            text, role = "지금 %dG — %dG 더 모아야 함" % (gold, item["short"]), "bad"
        self.item_progress.setText(text)
        if self.item_progress.property("role") != role:
            restyle(self.item_progress, role=role)
        self.item_progress.show()
        part = item.get("part")
        if part:
            self.item_part.setText("지금 살 것: %s (%dG)" % (part["name"], part["cost"]))
        self.item_part.setVisible(bool(part))
        self.item_note.setText(item["note"])
        self.item_note.setVisible(bool(item["note"]))
        self.item_why.setText(item.get("why") or "")
        self.item_why.setVisible(bool(item.get("why")))
        self._render_then(data.get("then_items") or [])

    def _render_then(self, items):
        key = tuple(i["id"] for i in items)
        if key == self._then_key:
            return
        self._then_key = key
        clear_layout(self.then_box)
        if not items:
            return
        self.then_box.addWidget(label("그다음", "muted"))
        for it in items:
            tip = it["name"] + (" — " + it["why"] if it.get("why") else "")
            self.then_box.addWidget(IconLabel(self.dd.item_icon_path(it["id"]), 22, tip=tip))
            self.then_box.addWidget(label(it["name"], "muted"))
        self.then_box.addStretch(1)

    def _render_objectives(self, objectives):
        self.objective_card.setVisible(bool(objectives))
        for obj in objectives:
            if obj["key"] not in self.objective_rows:
                continue
            name, when = self.objective_rows[obj["key"]]
            name.setText(obj["name"])
            if obj["state"] == "up":
                text, role = "지금 나와 있음", "ok"
            elif obj["state"] == "wait":
                text, role = "%s에 나옴 (%s)" % (obj["spawn_at"], obj["remaining"]), "muted"
            else:
                text, role = "미확인", "muted"
            when.setText(text)
            if when.property("role") != role:
                restyle(when, role=role)
            swing = self.objective_swing.get(obj["key"])
            if swing is not None:
                swing.setText(obj.get("swing") or "")
                swing.setVisible(bool(obj.get("swing")))

    def _render_winprob(self, wp):
        if not wp:
            self.wp_line.hide()
            return
        self.wp_line.setText(wp["text"])
        if self.wp_line.property("role") != wp["role"]:
            restyle(self.wp_line, role=wp["role"])
        self.wp_line.show()

    def _render_enemies(self, enemies):
        self.enemy_card.show()
        # '마지막으로 본 곳'은 1초마다 바뀌므로 줄을 다시 만들지 않고 글자만 바꾼다
        key = [{k: v for k, v in e.items() if k not in ("where", "where_now")} for e in enemies]
        if key != self._enemies:
            self._enemies = key
            self._where = []
            clear_layout(self.enemy_box)
            if not enemies:
                self.enemy_box.addWidget(label("상대 정보 없음", "muted"))
            for enemy in enemies:
                row = hbox(8)
                row.addWidget(IconLabel(self.dd.champion_icon_path(enemy["champion_id"]), 26,
                                        shape="circle", ring=COLORS["red"], crop=0.07,
                                        tip=enemy["name"]), 0, Qt.AlignTop)
                # 이름은 희게, 설명은 한 단 낮춰서. 싸우는 중엔 이름부터 눈에 들어와야 한다.
                tip = label("", "muted", wrap=True)
                tip.setTextFormat(Qt.RichText)
                tip.setText("<span style=\"color:%s; font-weight:600;\">%s</span>&nbsp; %s"
                            % (COLORS["text"], escape(enemy["name"]), escape(enemy["tip"])))
                where = label("", "muted")
                col = vbox(2)
                col.addWidget(tip)
                col.addWidget(where)
                row.addLayout(col, 1)
                self.enemy_box.addLayout(row)
                self._where.append(where)
        for enemy, where in zip(enemies, self._where):
            text = enemy.get("where") or ""
            where.setText(text)
            where.setVisible(bool(text))
            role = "warn" if enemy.get("where_now") else "muted"
            if where.property("role") != role:
                restyle(where, role=role)

    def _render_cooldowns(self, data):
        cooldowns = data.get("cooldowns")
        seen = data.get("enemies_on_screen", 0)
        self.cooldown_card.setVisible(bool(cooldowns) or bool(seen))
        if seen:
            self.screen_note.setText(
                "화면에 적 %d명 보임 (참고용, 미니언이 섞일 수 있음)" % seen)
        self.screen_note.setVisible(bool(seen))
        if cooldowns == self._cooldowns:
            return
        self._cooldowns = cooldowns
        clear_layout(self.cooldown_box)
        for cd in cooldowns or []:
            chip = QLabel("%s %s" % (cd["slot"], cd["text"]))
            chip.setAlignment(Qt.AlignCenter)
            color = COLORS["green"] if cd["ready"] else COLORS["muted"]
            chip.setStyleSheet(
                "border: 1px solid %s; color: %s; border-radius: 6px;"
                " padding: 2px 6px; font-size: 13px; font-weight: 600;"
                % (color if cd["ready"] else COLORS["line"], color))
            self.cooldown_box.addWidget(chip)
        self.cooldown_box.addStretch(1)

    def refresh(self):
        self._enemies = self._cooldowns = self._item_id = None
        super().refresh()
