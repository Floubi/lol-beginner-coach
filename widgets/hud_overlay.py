"""곳곳 표시 층: 게임 화면 전체를 덮는 투명 창에 정보를 관련 HUD 옆에 뿌린다(OP.GG 데스크톱 오버레이 배치).

왜 창 하나로 다 덮나: 조각마다 창을 띄우면 창마다 맨 위·클릭 통과·위치 맞추기를 따로 해야 한다.
화면 크기 투명 창 하나에 다 그리면 HUD 자리(화면 읽기 anchors)만 알면 된다.
- 클릭은 전부 게임으로 지나간다(Qt.WindowTransparentForInput). 게임에 키·클릭을 보내지 않는다.
- 단축키는 GetAsyncKeyState 로 읽기만 한다(F8 과 같은 방식). Shift+Tab = 집중 모드(미니맵 타이머·이길 확률만).
- 자리는 찍은 화면 픽셀(anchors)로 오고, Qt 논리 좌표 = 픽셀 / devicePixelRatio(Windows 화면 배율 125% 등).
- 상대 소환사 주문·궁극기 쿨다운은 라이엇 정책으로 금지라 그리지 않는다.

배치(OP.GG 기본 배치를 영상에서 잰 값, ~/projects/lol-coach/opgg-overlay-20261207/video/FACTS-video.md):
  왼쪽 위 아이템 골드 비교 + 그 아래 회복 아이템 정보 / 위 가운데 왼쪽 실시간 스탯 + 이길 확률 /
  오른쪽 위 점수줄 아래 제어 와드 수 / 스킬 레벨업 버튼 보라 테두리 / 아이템 칸 위 다음 아이템 /
  미니맵 위 목표물·억제기 타이머 / 왼쪽 아래 배지.
"""
from __future__ import annotations

import ctypes
import sys
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt5.QtWidgets import QApplication, QWidget

from hud.layout import Layout, anchors as layout_anchors
from . import decide_paint, plan_paint
from .common import icon_pixmap

HOTKEY_MS = 80
VK_SHIFT, VK_TAB = 0x10, 0x09

# 롤이 이미 보여 주는 것(제어 와드·적 부활 시간은 TAB 점수판, 큰 목표물 타이머는 미니맵)은 띄우지 않는다.
# plan 은 heal 판 바로 밑에 붙으므로 heal 다음. decide 는 미니맵 고리가 억제기 글자 밑에 깔리게 minimap 앞.
PIECES = ("gold", "heal", "plan", "stats", "skill", "items", "decide", "minimap", "badge")
FOCUS_PIECES = ("minimap",)      # 집중 모드에서도 남기는 것
# 게임 HUD 칸에 붙는 조각. 실제 창에서는 화면 읽기가 HUD 크기를 재기 전엔 안 그린다
# (100% 기본 배치로 짐작해 그리면 HUD 크기를 바꾼 사람에겐 칸과 어긋난다, 12-07 사용자).
HUD_BOUND = ("skill", "items", "minimap", "decide")
CALIB_NOTE_S = 6.0               # 맞춤 끝난 뒤 배지 옆에 결과를 띄워 두는 시간
CAMP_TEXT = 0.047                # 정글 캠프 타이머 글자 높이(미니맵 한 변 비율). 블루·두꺼비가 가로 0.10 간격이라 억제기(0.07)보다 작게

C = {
    "panel": QColor(14, 16, 22, 178),      # 약 70% 불투명. 영상에서 눈으로 본 OP.GG 바탕(60~80%)
    "head": QColor(255, 255, 255, 10),
    "edge": QColor(255, 255, 255, 22),
    "text": QColor("#f1f3f7"), "muted": QColor("#9aa0ac"), "faint": QColor("#6b7280"),
    "blue": QColor("#5383e8"), "red": QColor("#e84057"),
    "purple": QColor("#8d6cf0"), "purple_hi": QColor("#cdb6ff"),
    "green": QColor("#2fd27a"), "gold": QColor("#e5b454"),
    "ward": QColor("#e24a5b"),
}


# ── 좌표 ─────────────────────────────────────────────────────────────────
def frame_to_qt(box, ratio, origin=(0.0, 0.0)):
    """찍은 화면 픽셀 상자 (x, y, w, h) -> Qt 논리 좌표 상자. ratio = devicePixelRatio."""
    x, y, w, h = box
    r = float(ratio) or 1.0
    return (origin[0] + x / r, origin[1] + y / r, w / r, h / r)


def resolve_anchors(hud, phys_w, phys_h):
    """(anchors, 화면 픽셀 너비, 높이). 화면 읽기가 못 쟀으면 HUD 크기 100% 기본 배치로 셈한다."""
    a = (hud or {}).get("anchors")
    size = (hud or {}).get("frame_size")
    if a and size:
        return a, size[0], size[1]
    return layout_anchors(Layout.for_frame(int(phys_w), int(phys_h))), int(phys_w), int(phys_h)


def _gold(n):
    return "{:,}G".format(int(n))


# ── 그리기 ───────────────────────────────────────────────────────────────
class HudPainter:
    """창 없이도 그릴 수 있게 그리기만 따로 둔다(미리보기 그림·시험이 같은 코드를 쓴다)."""

    def __init__(self, dd, family=None):
        self.dd = dd
        self.family = family or QApplication.font().family()
        self.drawn = {}        # 이번에 그린 조각 -> QRectF (시험·겹침 확인용)
        self.strict = False    # 실제 창: HUD 를 재기 전엔 HUD 칸에 붙는 조각을 안 그림. 미리보기·시험은 기본 배치로 그림

    # 작은 도구 ---------------------------------------------------------
    def _font(self, px, bold=False):
        f = QFont(self.family)
        f.setPixelSize(max(7, int(round(px))))
        f.setBold(bold)
        return f

    def _text(self, p, rect, text, px, color, align=Qt.AlignLeft | Qt.AlignVCenter, bold=False):
        p.setFont(self._font(px, bold))
        p.setPen(QPen(color))
        p.drawText(rect, int(align), text)

    def _panel(self, p, rect, title, icon_color, s):
        """OP.GG 식 판: 둥근 어두운 바탕, 위에 살짝 밝은 제목 띠, 왼쪽 작은 색 점 + 흰 굵은 제목."""
        p.setPen(QPen(C["edge"], 1))
        p.setBrush(C["panel"])
        p.drawRoundedRect(rect, 6 * s, 6 * s)
        head = QRectF(rect.x(), rect.y(), rect.width(), 26 * s)
        path = QPainterPath()
        path.addRoundedRect(head, 6 * s, 6 * s)
        p.fillPath(path, C["head"])
        p.setPen(Qt.NoPen)
        p.setBrush(icon_color)
        p.drawEllipse(QPointF(rect.x() + 13 * s, head.center().y()), 4.5 * s, 4.5 * s)
        self._text(p, head.adjusted(23 * s, 0, -8 * s, 0), title, 12 * s, C["text"], bold=True)
        return head.bottom()

    def _icon(self, p, kind, key, rect, shape="rounded"):
        if key is None:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(40, 44, 52, 200))
            p.drawRoundedRect(rect, 3, 3)
            return
        path = self.dd.champion_icon_path(key) if kind == "champ" else self.dd.item_icon_path(key)
        px = icon_pixmap(path, max(8, int(round(rect.width()))), shape,
                         crop=0.07 if kind == "champ" else 0.0)
        p.drawPixmap(rect.toRect(), px)

    def _outlined(self, p, center, text, px, fill, bold=True):
        """미니맵 위 글자: 흰 굵은 글자에 검은 테. 바탕 판 없이 지도 위에 바로 쓴다(OP.GG 정글 타이머 모양)."""
        f = self._font(px, bold)
        path = QPainterPath()
        path.addText(0, 0, f, text)
        br = path.boundingRect()
        path.translate(center.x() - br.center().x(), center.y() - br.center().y())
        p.setPen(QPen(QColor(0, 0, 0, 220), max(2.0, px * 0.22), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.fillPath(path, fill)
        return path.boundingRect()

    # 조각 --------------------------------------------------------------
    def paint(self, p, size, ratio, view, focus=False, origin=(0.0, 0.0)):
        """size = 창 크기(논리 px). ratio = 화면 픽셀 / 논리 px. 그린 조각 이름 목록을 돌려준다."""
        self.drawn = {}
        hud = (view or {}).get("hud")
        if not hud:
            return []
        W, H = float(size[0]), float(size[1])
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        a, fw, fh = resolve_anchors(hud, W * ratio, H * ratio)
        anchor = lambda n: QRectF(*frame_to_qt(a[n], ratio, origin)) if n in a else None   # noqa: E731
        # 글자 크기 기준: 1080p 에서 1. 너무 작아지지 않게 0.8 아래로는 안 줄인다(720p 에서도 읽히게)
        s = max(0.8, H / 1080.0)
        wanted = FOCUS_PIECES if focus else PIECES
        self.measured = bool(hud.get("anchors") and hud.get("frame_size"))
        if self.strict and not self.measured:
            wanted = [n for n in wanted if n not in HUD_BOUND]
        for name in wanted:
            rect = getattr(self, "_draw_" + name)(p, W, H, s, hud, view, anchor)
            if rect is not None:
                self.drawn[name] = rect
        return list(self.drawn)

    def _draw_gold(self, p, W, H, s, hud, view, anchor):
        g = hud.get("gold")
        if not g:
            return None
        rows = g["lanes"][:5]
        rect = QRectF(round(W * 0.008), round(H * 0.018), 196 * s, (26 + 42 + 24 * len(rows) + 8) * s)
        y = self._panel(p, rect, "아이템 골드 비교", C["gold"], s)
        ally_c = C["blue"] if g["ally_side"] == "blue" else C["red"]
        enemy_c = C["red"] if g["ally_side"] == "blue" else C["blue"]
        lead_c = ally_c if g["diff"] >= 0 else enemy_c
        cx, third = rect.center().x(), rect.width() / 3
        col = lambda i, yy, h: QRectF(rect.x() + third * i, yy, third, h)          # noqa: E731
        y += 3 * s
        self._text(p, col(0, y, 18 * s), "블루팀" if g["ally_side"] == "blue" else "레드팀", 11 * s, ally_c, Qt.AlignCenter, True)
        self._text(p, col(1, y, 18 * s), "◀" if g["diff"] > 0 else ("▶" if g["diff"] < 0 else "="), 9 * s, lead_c, Qt.AlignCenter)
        self._text(p, col(2, y, 18 * s), "레드팀" if g["ally_side"] == "blue" else "블루팀", 11 * s, enemy_c, Qt.AlignCenter, True)
        y += 18 * s
        self._text(p, col(0, y, 18 * s), _gold(g["ally"]), 11 * s, C["text"], Qt.AlignCenter, True)
        self._text(p, col(1, y, 18 * s), _gold(abs(g["diff"])), 11 * s, lead_c, Qt.AlignCenter, True)
        self._text(p, col(2, y, 18 * s), _gold(g["enemy"]), 11 * s, C["text"], Qt.AlignCenter, True)
        y += 21 * s
        ic = 19 * s
        for lane in rows:
            ag, eg = lane["ally"]["gold"], lane["enemy"]["gold"]
            self._icon(p, "champ", lane["ally"]["champ"], QRectF(rect.x() + 9 * s, y + 2.5 * s, ic, ic))
            self._icon(p, "champ", lane["enemy"]["champ"], QRectF(rect.right() - 9 * s - ic, y + 2.5 * s, ic, ic))
            self._text(p, QRectF(rect.x() + 30 * s, y, cx - 10 * s - rect.x() - 30 * s, 24 * s), _gold(ag),
                       11 * s, C["text"], Qt.AlignRight | Qt.AlignVCenter, True)
            arrow, ac = ("◀", ally_c) if ag > eg else (("▶", enemy_c) if eg > ag else ("·", C["muted"]))
            self._text(p, QRectF(cx - 8 * s, y, 16 * s, 24 * s), arrow, 8 * s, ac, Qt.AlignCenter)
            self._text(p, QRectF(cx + 10 * s, y, rect.right() - 30 * s - cx - 10 * s, 24 * s), _gold(eg),
                       11 * s, C["text"], Qt.AlignLeft | Qt.AlignVCenter, True)
            y += 24 * s
        return rect

    def _draw_heal(self, p, W, H, s, hud, view, anchor):
        h = hud.get("heal")
        if not h:
            return None
        top = self.drawn["gold"].bottom() + 6 * s if "gold" in self.drawn else round(H * 0.018)
        rect = QRectF(round(W * 0.008), top, 196 * s, (26 + 2 * 22 + 8) * s)
        y = self._panel(p, rect, "회복 아이템 정보", C["green"], s) + 4 * s
        for arrow, color, text, n in (("↑", C["red"], "적군 회복 아이템", h["enemy_heal"]),
                                      ("↓", C["blue"], "아군 치감 아이템", h["ally_antiheal"])):
            row = QRectF(rect.x() + 10 * s, y, rect.width() - 22 * s, 22 * s)
            self._text(p, QRectF(row.x(), y, 12 * s, 22 * s), arrow, 12 * s, color, Qt.AlignCenter, True)
            self._text(p, row.adjusted(16 * s, 0, 0, 0), text, 11 * s, C["text"])
            self._text(p, row, str(n), 12 * s, C["text"], Qt.AlignRight | Qt.AlignVCenter, True)
            y += 22 * s
        return rect

    def _stats_rect(self, W, H, s):
        return QRectF(round(W * 0.361), round(H * 0.037), 178 * s, (26 + 20 + 2 * 22 + 8) * s)

    def _draw_stats(self, p, W, H, s, hud, view, anchor):
        st = hud.get("stats")
        if not st:
            return None
        rect = self._stats_rect(W, H, s)
        y = self._panel(p, rect, st["vs"], C["purple"], s)
        self._text(p, QRectF(rect.x(), rect.y(), rect.width() - 10 * s, 26 * s), "~%d분" % st["minute"],
                   10 * s, C["muted"], Qt.AlignRight | Qt.AlignVCenter)
        cols = (rect.x() + 10 * s, rect.x() + 58 * s, rect.x() + 104 * s)
        widths = (46 * s, 46 * s, rect.right() - 10 * s - cols[2])
        y += 3 * s
        for i, t in enumerate(("Your", "Avg.", "")):
            self._text(p, QRectF(cols[i], y, widths[i], 18 * s), t, 10 * s, C["muted"], Qt.AlignCenter)
        y += 18 * s
        fmt = lambda v, f: "–" if v is None else f % v        # noqa: E731
        for mine, avg, f, name in ((st["cs_min"], st["avg_cs_min"], "%.1f", "CS/Min"),
                                   (st["gold_min"], st["avg_gold_min"], "%.0f", "Gold/Min")):
            good = avg is not None and mine >= avg
            self._text(p, QRectF(cols[0], y, widths[0], 22 * s), fmt(mine, f), 12 * s,
                       C["green"] if good else C["text"], Qt.AlignCenter, True)
            self._text(p, QRectF(cols[1], y, widths[1], 22 * s), fmt(avg, f), 12 * s, C["muted"], Qt.AlignCenter)
            self._text(p, QRectF(cols[2], y, widths[2], 22 * s), name, 10 * s, C["muted"],
                       Qt.AlignRight | Qt.AlignVCenter)
            y += 22 * s
        return rect

    def _draw_skill(self, p, W, H, s, hud, view, anchor):
        k = hud.get("next_skill")
        icon = anchor("ability_" + (k or "").lower()) if k in ("Q", "W", "E", "R") else None
        if not hud.get("skill_point") or icon is None:
            return None
        # 스킬 아이콘 자체를 감싼다. 레벨업 + 버튼은 HUD 크기·패치마다 크기가 달라 그 자리를 짐작하면
        # 아이콘과 어긋나 보인다(12-07 사용자). 아이콘 상자는 화면 읽기가 잰 HUD 배율을 따르므로 늘 맞는다.
        pad = 2 * s
        btn = icon.adjusted(-pad, -pad, pad, pad)
        for width, alpha in ((7, 40), (4.5, 80)):          # 바깥 번짐 두 겹 + 선
            p.setPen(QPen(QColor(141, 108, 240, alpha), width * s))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(btn, 3 * s, 3 * s)
        p.setPen(QPen(C["purple_hi"], 2 * s))
        p.drawRoundedRect(btn, 3 * s, 3 * s)
        tri_w = max(8.0, btn.width() * 0.36)
        tip_y = btn.y() - 3 * s
        tri = QPolygonF([QPointF(btn.center().x() - tri_w / 2, tip_y - tri_w * 0.75),
                         QPointF(btn.center().x() + tri_w / 2, tip_y - tri_w * 0.75),
                         QPointF(btn.center().x(), tip_y)])
        p.setPen(Qt.NoPen)
        p.setBrush(C["purple_hi"])
        p.drawPolygon(tri)
        return btn.united(tri.boundingRect())

    def _draw_items(self, p, W, H, s, hud, view, anchor):
        ids = hud.get("next_items") or []
        box = anchor("items")
        if not ids or box is None:
            return None
        # 아이템 칸 바로 위 작은 판 하나: [다음 아이콘 | 줄임말 이름 / 원래 가격] · 그 뒤 두 개는 작고 흐리게.
        # 모자란 골드 대신 원래 가격, "다음" 대신 나무위키 약칭(블클·닌탑) — 12-07 사용자.
        lab = hud.get("next_label") or {}
        title = lab.get("name") or ""
        price = "{:,}G".format(int(lab["cost"])) if lab.get("cost") else ""
        ic = max(18.0, box.width() * 0.25)
        sm = ic * 0.62
        pad = 4 * s
        tx = 10.5 * s
        p.setFont(self._font(tx, True))
        tw = max(p.fontMetrics().horizontalAdvance(title), p.fontMetrics().horizontalAdvance(price)) + 2 * s
        rest = ids[1:3]
        w = pad + ic + 6 * s + tw + (pad + len(rest) * (sm + 3 * s) if rest else 0) + pad
        h = ic + 2 * pad
        rect = QRectF(box.x(), box.y() - 4 * s - h, w, h)
        p.setPen(QPen(C["edge"], 1))
        p.setBrush(C["panel"])
        p.drawRoundedRect(rect, 5 * s, 5 * s)
        r = QRectF(rect.x() + pad, rect.y() + pad, ic, ic)
        self._icon(p, "item", ids[0], r)
        x = r.right() + 6 * s
        self._text(p, QRectF(x, rect.y() + pad, tw, ic / 2), title, tx, C["text"], bold=True)
        self._text(p, QRectF(x, rect.y() + pad + ic / 2, tw, ic / 2), price, 9.5 * s, C["gold"])
        x += tw + pad
        if rest:
            p.setPen(QPen(C["edge"], 1))
            p.drawLine(QPointF(x - pad / 2, rect.y() + pad + 2 * s), QPointF(x - pad / 2, rect.bottom() - pad - 2 * s))
            p.setOpacity(0.6)
            for item_id in rest:
                self._icon(p, "item", item_id, QRectF(x, rect.center().y() - sm / 2, sm, sm))
                x += sm + 3 * s
            p.setOpacity(1.0)
        return rect

    def _draw_decide(self, p, W, H, s, hud, view, anchor):
        """지금 할 일 카드(갈래 2~3개 + ★ 하나 + 까닭). 오른쪽 아군 초상화 위."""
        r = decide_paint.draw(p, W, H, s, (view or {}).get("decide"), anchor, self.family)
        return r and r["card"]

    def _draw_plan(self, p, W, H, s, hud, view, anchor):
        """이번 판 구도 카드(시작 90초·죽은 동안·첫 포탑). 왼쪽 회복 아이템 판 밑."""
        r = plan_paint.draw(p, W, H, s, (view or {}).get("plan"),
                            self.drawn.get("heal") or self.drawn.get("gold"), self.family)
        return r and r["card"]

    def _draw_minimap(self, p, W, H, s, hud, view, anchor):
        mm = anchor("minimap")
        # 억제기(본진 모서리)와 정글 캠프(정글 안)는 자리가 겹치지 않는다. 캠프는 촘촘해서 글자를 조금 작게 쓴다.
        marks = ([(m, 0.07, 10.0) for m in hud.get("inhibs") or []]
                 + [(m, CAMP_TEXT, 9.0) for m in hud.get("camps") or []])
        if mm is None or not marks:
            return None
        out = None
        for m, rel, least in marks:
            if not m.get("text"):
                continue
            c = QPointF(mm.x() + m["pos"][0] * mm.width(), mm.y() + m["pos"][1] * mm.height())
            r = self._outlined(p, c, m["text"], max(least, mm.width() * rel), C["text"])
            out = r if out is None else out.united(r)
        return out

    def _draw_badge(self, p, W, H, s, hud, view, anchor):
        side = 26 * s
        rect = QRectF(round(W * 0.010), round(H * 0.944), side, side)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(93, 54, 214, 150))
        p.drawRoundedRect(rect, 6 * s, 6 * s)
        self._text(p, rect, "코치", 9 * s, C["text"], Qt.AlignCenter, True)
        note = None
        cal = hud.get("calib") or {}
        if self.strict and not self.measured:
            note, col = "화면 맞추는 중", C["muted"]
        elif cal.get("at") is not None and time.monotonic() - cal["at"] < CALIB_NOTE_S:
            note, col = "화면 맞춤 {}×{} · HUD {}%".format(cal["w"], cal["h"], cal["hud_pct"]), C["green"]
        if note:
            r = QRectF(rect.right() + 6 * s, rect.y(), 220 * s, side)
            self._text(p, r, note, 10 * s, col, bold=True)
            rect = rect.united(QRectF(r.x(), r.y(), p.fontMetrics().horizontalAdvance(note), side))
        return rect


# ── 창 ──────────────────────────────────────────────────────────────────
class HudOverlay(QWidget):
    """게임 화면을 덮는 클릭 통과 투명 창. 게임 중이고 자료가 있을 때만 뜬다."""

    def __init__(self, dd, screen=None):
        flags = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                 | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("롤 코치 화면 표시")
        self.painter = HudPainter(dd)
        self.painter.strict = True
        self.screen_ = screen
        self.view = None
        self.focus = False
        self.ratio_override = None       # 시험에서 화면 배율을 바꿔 볼 때
        # 클릭이 지나가는 창에는 키가 안 온다. F8 처럼 키 상태를 직접 읽는다(게임에 아무것도 안 보냄).
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        self._tab_down = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_hotkey)
        if self._user32 is not None:
            self._timer.start(HOTKEY_MS)

    @property
    def active(self):
        """게임 중 자료가 있어 이 층이 떠 있어야 하나. 큰 창은 이걸 보고 숨는다."""
        return bool(self.view and self.view.get("hud"))

    def ratio(self):
        if self.ratio_override:
            return self.ratio_override
        scr = self.screen_ or QApplication.primaryScreen()
        return scr.devicePixelRatio() if scr is not None else 1.0

    def set_state(self, state, view):
        self.view = view if state == "ingame" else None
        if not self.active:
            self.hide()
            return
        scr = self.screen_ or QApplication.primaryScreen()
        if scr is not None and self.geometry() != scr.geometry():
            self.setGeometry(scr.geometry())
        if not self.isVisible():
            self.show()
        self.update()

    def toggle_focus(self):
        self.focus = not self.focus
        self.update()

    def visible_pieces(self):
        return list(self.painter.drawn)

    def _poll_hotkey(self):
        shift = bool(self._user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
        tab = bool(self._user32.GetAsyncKeyState(VK_TAB) & 0x8000)
        if tab and shift and not self._tab_down and self.active:
            self.toggle_focus()
        self._tab_down = tab

    def paintEvent(self, event):
        p = QPainter(self)
        self.painter.paint(p, (self.width(), self.height()), self.ratio(), self.view, self.focus)
        p.end()
