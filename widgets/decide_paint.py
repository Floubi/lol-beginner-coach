"""'지금 할 일' 카드 그리기(decide.py 결과). 곳곳 표시 층(widgets/hud_overlay.py) 위에 얹는다.

자리(설계 4절): 오른쪽 끝, 아군 초상화 바로 위(1080p 기준 x≈1585~1905, y≈575~708). 미니맵·초상화와 한 줄로 읽힌다.
모양: OP.GG 식 어두운 둥근 판, 제목 띠, 갈래 2~3줄, ★ 줄만 파랑(#3b82f6), 맨 아래 이유 한 줄(길면 두 줄).
미니맵: ★ 갈래 목표 자리에 파란 고리만(내 자리는 아직 안 내보내서 화살표 없음).
싸움 중(card['dim'])엔 흐리게.

hud_overlay 를 import 하지 않는다(그쪽이 이 파일을 부를 것이라 돌고 도는 import 를 피함). 미리보기·시험용
paint_decide() 만 자리 계산 도구(resolve_anchors, frame_to_qt)를 그때 가져다 쓴다.
"""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication

CARD_W = 320          # 1080p 기준 너비(px)
HEAD_H, ROW_H, LINE_H = 26, 24, 16
GAP_ABOVE_PORTRAITS = 6

COL = {
    "panel": QColor(14, 16, 22, 196),      # hud_overlay 판보다 조금 진하게(글이 많다)
    "head": QColor(255, 255, 255, 12),
    "edge": QColor(255, 255, 255, 26),
    "text": QColor("#f1f3f7"), "label": QColor("#d4d8e0"), "muted": QColor("#a3aab6"),
    "key": QColor("#7b8290"),
    "blue": QColor("#3b82f6"), "blue_band": QColor(59, 130, 246, 70),
    "red": QColor("#e84057"), "purple": QColor("#8d6cf0"), "green": QColor("#2fd27a"), "gold": QColor("#e5b454"),
}
DOT = {"M9": "red", "M13": "red", "M7": "purple", "M14": "purple", "M15": "purple", "M8": "green"}


def _font(family, px, bold=False):
    f = QFont(family)
    f.setPixelSize(max(7, int(round(px))))
    f.setBold(bold)
    return f


def _wrap(fm, text, width, max_lines):
    """띄어쓰기 단위로 줄 바꿈(한 낱말이 너무 길면 글자 단위). (줄 목록, 잘렸나).
    한 줄에 안 들어가면 먼저 문장 끝(". ")에서 나눠 본다(낱말 하나만 다음 줄로 넘어가는 것 막기)."""
    if fm.horizontalAdvance(text) > width and ". " in text:
        sents = [x + "." for x in text.split(". ")[:-1]] + [text.split(". ")[-1]]
        if len(sents) <= max_lines and all(fm.horizontalAdvance(x) <= width for x in sents):
            return sents, False
    words = text.split(" ")
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w) if cur else w
        if fm.horizontalAdvance(trial) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = w
        while fm.horizontalAdvance(cur) > width:          # 낱말 하나가 줄보다 김
            n = len(cur)
            while n > 1 and fm.horizontalAdvance(cur[:n]) > width:
                n -= 1
            lines.append(cur[:n])
            cur = cur[n:]
    if cur:
        lines.append(cur)
    if len(lines) <= max_lines:
        return lines, False
    kept = lines[:max_lines]
    kept[-1] = fm.elidedText(" ".join(lines[max_lines - 1:]), Qt.ElideRight, width)
    return kept, True


def card_rect(W, H, s, anchor, n_lines=1, n_opts=3):
    """카드 상자: 오른쪽 끝을 초상화·미니맵 오른쪽 끝에 맞추고, 바닥을 초상화 바로 위에 둔다."""
    h = (HEAD_H + 4 + n_opts * ROW_H + 4 + n_lines * LINE_H + 8) * s
    w = CARD_W * s
    port, mm = anchor("portraits"), anchor("minimap")
    right = W - 10 * s
    bottom = H * 0.655
    if port is not None:
        right = port.right()
        bottom = port.top() - GAP_ABOVE_PORTRAITS * s
    if mm is not None:
        right = max(right, mm.right())
        if port is None:
            bottom = mm.top() - 100 * s
    right = min(right, W - 4 * s)
    return QRectF(right - w, bottom - h, w, h)


def draw(p, W, H, s, card, anchor, family=None):
    """카드와 미니맵 고리를 그린다. card 가 없으면 None.
    돌려주는 것: {'card': QRectF, 'ring': QRectF|None, 'clipped': [판 밖으로 넘친 글]}"""
    if not card or not card.get("options"):
        return None
    family = family or QApplication.font().family()
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    if card.get("dim"):
        p.setOpacity(0.45)
    clipped = []
    pad = 10 * s
    reason_f = _font(family, 12 * s)
    fm_r = QFontMetricsF(reason_f)
    lines, cut = _wrap(fm_r, card.get("reason") or "", CARD_W * s - 2 * pad, 2)
    if cut:
        clipped.append(card.get("reason"))
    opts = card["options"][:3]
    rect = card_rect(W, H, s, anchor, max(1, len(lines)), len(opts))

    # 판 + 제목 띠
    p.setPen(QPen(COL["edge"], 1))
    p.setBrush(COL["panel"])
    p.drawRoundedRect(rect, 7 * s, 7 * s)
    head = QRectF(rect.x(), rect.y(), rect.width(), HEAD_H * s)
    path = QPainterPath()
    path.addRoundedRect(head, 7 * s, 7 * s)
    p.fillPath(path, COL["head"])
    p.setPen(Qt.NoPen)
    p.setBrush(COL[DOT.get(card.get("moment"), "gold")])
    p.drawEllipse(QPointF(rect.x() + 13 * s, head.center().y()), 4.5 * s, 4.5 * s)
    title_f = _font(family, 13 * s, True)
    title_r = head.adjusted(23 * s, 0, -pad, 0)
    _text(p, title_r, card.get("title") or "", title_f, COL["text"], clipped)
    _text(p, title_r, "지금 할 일", _font(family, 10.5 * s), COL["muted"], None, Qt.AlignRight | Qt.AlignVCenter)

    # 갈래
    y = head.bottom() + 4 * s
    label_f = _font(family, 13 * s)
    star_f = _font(family, 13 * s, True)
    key_f = _font(family, 10.5 * s, True)
    for o in opts:
        row = QRectF(rect.x() + 5 * s, y, rect.width() - 10 * s, ROW_H * s - 2 * s)
        star = o.get("key") == card.get("star")
        badge = QRectF(row.x() + 6 * s, row.center().y() - 8 * s, 16 * s, 16 * s)
        if star:
            band = QPainterPath()
            band.addRoundedRect(row, 5 * s, 5 * s)
            p.fillPath(band, COL["blue_band"])
            p.setPen(Qt.NoPen)
            p.setBrush(COL["blue"])
            p.drawRoundedRect(badge, 4 * s, 4 * s)
            _text(p, badge, o.get("key", ""), key_f, COL["text"], None, Qt.AlignCenter)
        else:
            p.setPen(QPen(COL["key"], max(1.0, 1 * s)))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(badge.adjusted(0.5, 0.5, -0.5, -0.5), 4 * s, 4 * s)
            _text(p, badge, o.get("key", ""), key_f, COL["muted"], None, Qt.AlignCenter)
        star_w = 22 * s
        lab = QRectF(badge.right() + 8 * s, row.y(), row.right() - badge.right() - 8 * s - star_w, row.height())
        _text(p, lab, o.get("label", ""), star_f if star else label_f, COL["text"] if star else COL["label"], clipped)
        if star:
            _text(p, QRectF(row.right() - star_w - 4 * s, row.y(), star_w, row.height()), "★",
                  _font(family, 14 * s, True), COL["blue"].lighter(150), None, Qt.AlignCenter)
        y += ROW_H * s

    # 이유
    y += 4 * s
    p.setPen(QPen(COL["edge"], 1))
    p.drawLine(QPointF(rect.x() + pad, y - 2 * s), QPointF(rect.right() - pad, y - 2 * s))
    for ln in lines:
        _text(p, QRectF(rect.x() + pad, y, rect.width() - 2 * pad, LINE_H * s), ln, reason_f, COL["muted"], clipped)
        y += LINE_H * s

    ring = _ring(p, s, card, anchor)
    p.restore()
    return {"card": rect, "ring": ring, "clipped": clipped}


def _text(p, rect, text, font, color, clipped, align=Qt.AlignLeft | Qt.AlignVCenter):
    p.setFont(font)
    p.setPen(QPen(color))
    if clipped is not None and QFontMetricsF(font).horizontalAdvance(text) > rect.width() + 0.5:
        clipped.append(text)
        text = QFontMetricsF(font).elidedText(text, Qt.ElideRight, rect.width())
    p.drawText(rect, int(align), text)


def _ring(p, s, card, anchor):
    """★ 갈래 목표 자리에 파란 고리(검은 테두리로 지도 위에서도 보이게)."""
    mm = anchor("minimap")
    star = next((o for o in card["options"] if o.get("key") == card.get("star")), None)
    pos = (star or {}).get("target_pos")
    if mm is None or not pos:
        return None
    c = QPointF(mm.x() + pos[0] * mm.width(), mm.y() + pos[1] * mm.height())
    r = max(6.0, mm.width() * 0.055)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(0, 0, 0, 190), 4.5 * s))
    p.drawEllipse(c, r, r)
    p.setPen(QPen(COL["blue"], max(2.0, 2.2 * s)))
    p.drawEllipse(c, r, r)
    p.setPen(Qt.NoPen)
    p.setBrush(COL["blue"])
    p.drawEllipse(c, 2.2 * s, 2.2 * s)
    return QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)


def paint_decide(p, size, ratio, view, family=None, origin=(0.0, 0.0)):
    """창 없이 그리기(미리보기·시험): view['decide'] 카드를 view['hud'] 자리로 그린다.
    size = 논리 px, ratio = 화면 픽셀 / 논리 px. hud_overlay 와 같은 자리 계산을 쓴다."""
    card = (view or {}).get("decide")
    if not card:
        return None
    from widgets.hud_overlay import frame_to_qt, resolve_anchors
    W, H = float(size[0]), float(size[1])
    a, _fw, _fh = resolve_anchors((view or {}).get("hud"), W * ratio, H * ratio)
    anchor = lambda n: QRectF(*frame_to_qt(a[n], ratio, origin)) if n in a else None   # noqa: E731
    s = max(0.8, H / 1080.0)          # hud_overlay 와 같은 글자 배율
    return draw(p, W, H, s, card, anchor, family)
