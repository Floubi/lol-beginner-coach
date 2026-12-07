"""'이번 판 구도' 카드 그리기(plan.py 결과). 곳곳 표시 층(widgets/hud_overlay.py) 위에 얹는다.

자리: 왼쪽, '회복 아이템 정보' 판 바로 아래(hud_overlay 가 그린 heal·gold 판 상자를 below 로 받는다).
'지금 할 일' 카드(decide_paint)는 오른쪽 초상화 위라 자리가 안 겹친다. 왼쪽 가운데는 게임 HUD 가 없는 곳이다
(채팅은 그보다 아래).
모양: decide_paint 와 같은 어두운 둥근 판, 제목 띠(왼쪽 색 점 + 제목, 오른쪽 흐린 부제), 줄마다 왼쪽 작은 꼬리표
(라인·조심·이기는 길), 이기는 길은 갈래 알약 3개 중 ★ 하나만 파랑, 그 아래 흐린 이유 한 줄.

hud_overlay 를 import 하지 않는다(그쪽이 이 파일을 부를 것). 미리보기·시험용 paint_plan() 만 자리 계산 도구를 쓴다.
"""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication

CARD_W = 372          # 1080p 기준 너비(px)
HEAD_H, LINE_H, CHIP_H, TAG_W = 26, 17, 21, 52
PAD, GAP = 10, 5
LEFT_FRAC, TOP_FRAC = 0.008, 0.018     # hud_overlay 왼쪽 판과 같은 왼쪽 끝
HUD_LEFT_PANELS_H = 196 + 6 + 78 + 6   # below 가 없을 때: 골드 비교(196) + 틈 + 회복 아이템(78) + 틈, 1080p 기준
CHAT_TOP_FRAC = 0.5   # 게임 채팅창 기본 자리 윗끝(720p 화면에서 잰 값 0.51H). 카드는 이 위에서 끝나야 한다

COL = {
    "panel": QColor(14, 16, 22, 196),
    "head": QColor(255, 255, 255, 12),
    "edge": QColor(255, 255, 255, 26),
    "text": QColor("#f1f3f7"), "label": QColor("#d4d8e0"), "muted": QColor("#a3aab6"),
    "key": QColor("#7b8290"),
    "blue": QColor("#3b82f6"), "red": QColor("#e84057"), "green": QColor("#2fd27a"),
    "gold": QColor("#e5b454"), "purple": QColor("#8d6cf0"),
}
DOT = {"start": "gold", "dead": "red", "turret": "blue"}


def _font(family, px, bold=False):
    f = QFont(family)
    f.setPixelSize(max(7, int(round(px))))
    f.setBold(bold)
    return f


def _wrap(fm, text, width, max_lines):
    """띄어쓰기 단위 줄 바꿈. 먼저 문장 끝('. ')에서 나눠 본다. (줄 목록, 잘렸나)."""
    if fm.horizontalAdvance(text) > width and ". " in text:
        parts = text.split(". ")
        sents = [x + "." for x in parts[:-1]] + [parts[-1]]
        if all(fm.horizontalAdvance(x) <= width for x in sents):
            packed = []                       # 문장을 줄에 채워 넣는다(문장 가운데서 안 끊는다)
            for x in sents:
                if packed and fm.horizontalAdvance(packed[-1] + " " + x) <= width:
                    packed[-1] += " " + x
                else:
                    packed.append(x)
            if len(packed) <= max_lines:
                return packed, False
    lines, cur = [], ""
    for w in text.split(" "):
        trial = (cur + " " + w) if cur else w
        if fm.horizontalAdvance(trial) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = w
        while fm.horizontalAdvance(cur) > width:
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


def _chip_fit(family, s, options, star, avail):
    """알약 글자 크기와 너비 목록. 다 들어갈 때까지 글자를 조금씩 줄인다(10px 밑으로는 안 줄임)."""
    px = 12.0 * s
    while True:
        f = _font(family, px)
        fb = _font(family, px, True)
        widths = []
        for o in options:
            on = o.get("key") == star
            label = ("★ " if on else "") + (o.get("label") or "")
            fm = QFontMetricsF(fb if on else f)
            widths.append(fm.horizontalAdvance(label) + 14 * s)
        total = sum(widths) + GAP * s * (len(widths) - 1)
        if total <= avail or px <= 10.0 * s:
            return px, widths, total > avail + 0.5
        px -= 0.5 * s


def layout(card, W, H, s, family, below=None):
    """줄마다 자리를 미리 셈한다(그리기 전 높이를 알아야 판을 그린다).
    채팅창 윗끝(CHAT_TOP_FRAC)을 넘으면 'optional' 줄을 뒤에서부터 뺀다(720p 처럼 글자 배율이 0.8 에 묶일 때)."""
    rows_in = list(card.get("rows") or [])
    while True:
        out = _layout(rows_in, W, H, s, family, below)
        if out[0].bottom() <= H * CHAT_TOP_FRAC:
            return out
        opt = [i for i, r in enumerate(rows_in) if r.get("optional")]
        if not opt:
            return out
        del rows_in[opt[-1]]


def _layout(rows_in, W, H, s, family, below):
    text_f = _font(family, 12 * s)
    fm = QFontMetricsF(text_f)
    col_x = PAD * s + TAG_W * s + 6 * s          # 꼬리표 오른쪽 글 시작(판 왼쪽 기준)
    avail = CARD_W * s - col_x - PAD * s
    rows, h, clipped = [], HEAD_H * s + 5 * s, []
    for r in rows_in:
        kind = r.get("kind")
        if kind == "chips":
            px, widths, over = _chip_fit(family, s, r.get("options") or [], r.get("star"), avail)
            if over:
                clipped.append("chips")
            rows.append(dict(r, y=h, h=CHIP_H * s, px=px, widths=widths))
            h += CHIP_H * s + 4 * s
        else:
            lines, cut = _wrap(fm, r.get("text") or "", avail, int(r.get("max_lines") or 2))
            if cut:
                clipped.append(r.get("text"))
            rh = max(len(lines), 1) * LINE_H * s
            rows.append(dict(r, y=h, h=rh, lines=lines))
            h += rh + (4 if kind == "note" else 6) * s
    h += 3 * s
    x = round(W * LEFT_FRAC)
    if below is not None:
        x = below.x()
        top = below.bottom() + 6 * s
    else:
        top = round(H * TOP_FRAC) + HUD_LEFT_PANELS_H * s
    return QRectF(x, top, CARD_W * s, h), rows, col_x, avail, clipped


def draw(p, W, H, s, card, below=None, family=None):
    """카드를 그린다. card 가 없으면 None. 돌려주는 것: {'card': QRectF, 'clipped': [판 밖으로 넘친 글], 'rows': 그린 줄 수}"""
    if not card or not card.get("rows"):
        return None
    family = family or QApplication.font().family()
    rect, rows, col_x, avail, clipped = layout(card, W, H, s, family, below)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    # 판 + 제목 띠
    p.setPen(QPen(COL["edge"], 1))
    p.setBrush(COL["panel"])
    p.drawRoundedRect(rect, 7 * s, 7 * s)
    head = QRectF(rect.x(), rect.y(), rect.width(), HEAD_H * s)
    path = QPainterPath()
    path.addRoundedRect(head, 7 * s, 7 * s)
    p.fillPath(path, COL["head"])
    p.setPen(Qt.NoPen)
    p.setBrush(COL[DOT.get(card.get("mode"), "gold")])
    p.drawEllipse(QPointF(rect.x() + 13 * s, head.center().y()), 4.5 * s, 4.5 * s)
    title_f = _font(family, 13 * s, True)
    sub_f = _font(family, 11 * s)
    sub = card.get("sub") or ""
    sub_w = min(QFontMetricsF(sub_f).horizontalAdvance(sub) + 2, rect.width() * 0.55)
    title_r = head.adjusted(23 * s, 0, -PAD * s - sub_w - 6 * s, 0)
    _text(p, title_r, card.get("title") or "", title_f, COL["text"], clipped)
    _text(p, QRectF(head.right() - PAD * s - sub_w, head.y(), sub_w, head.height()), sub, sub_f, COL["muted"],
          clipped, Qt.AlignRight | Qt.AlignVCenter)

    tag_f = _font(family, 10.5 * s, True)
    text_f = _font(family, 12 * s)
    for r in rows:
        y = rect.y() + r["y"]
        if r.get("tag"):
            tag_r = QRectF(rect.x() + PAD * s, y + (min(r["h"], CHIP_H * s) - 18 * s) / 2, TAG_W * s, 18 * s)
            tone = COL.get(r.get("tone") or "gold", COL["gold"])
            band = QColor(tone)
            band.setAlpha(46)
            p.setPen(Qt.NoPen)
            p.setBrush(band)
            p.drawRoundedRect(tag_r, 4 * s, 4 * s)
            _text(p, tag_r, r["tag"], tag_f, tone.lighter(125), clipped, Qt.AlignCenter)
        if r.get("kind") == "chips":
            _chips(p, s, family, rect.x() + col_x, y, r)
        else:
            color = COL["muted"] if r.get("kind") == "note" else COL["label"]
            for i, ln in enumerate(r["lines"]):
                _text(p, QRectF(rect.x() + col_x, y + i * LINE_H * s, avail, LINE_H * s), ln, text_f, color, clipped)
    p.restore()
    return {"card": rect, "clipped": clipped, "rows": len(rows)}


def _chips(p, s, family, x, y, r):
    f = _font(family, r["px"])
    fb = _font(family, r["px"], True)
    for o, w in zip(r.get("options") or [], r["widths"]):
        on = o.get("key") == r.get("star")
        chip = QRectF(x, y, w, CHIP_H * s)
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(COL["blue"])
            p.drawRoundedRect(chip, CHIP_H * s / 2, CHIP_H * s / 2)
            _text(p, chip, "★ " + (o.get("label") or ""), fb, COL["text"], None, Qt.AlignCenter)
        else:
            p.setPen(QPen(COL["key"], max(1.0, 1 * s)))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(chip.adjusted(0.5, 0.5, -0.5, -0.5), CHIP_H * s / 2, CHIP_H * s / 2)
            _text(p, chip, o.get("label") or "", f, COL["label"], None, Qt.AlignCenter)
        x += w + GAP * s


def _text(p, rect, text, font, color, clipped, align=Qt.AlignLeft | Qt.AlignVCenter):
    p.setFont(font)
    p.setPen(QPen(color))
    if clipped is not None and QFontMetricsF(font).horizontalAdvance(text) > rect.width() + 0.5:
        clipped.append(text)
        text = QFontMetricsF(font).elidedText(text, Qt.ElideRight, rect.width())
    p.drawText(rect, int(align), text)


def paint_plan(p, size, ratio, view, family=None, below=None):
    """창 없이 그리기(미리보기·시험): view['plan'] 카드를 그린다. size = 논리 px.
    below = hud_overlay 가 그린 왼쪽 판(heal, 없으면 gold) 상자. 없으면 그 판들이 있다고 보고 자리를 셈한다."""
    card = (view or {}).get("plan")
    if not card:
        return None
    W, H = float(size[0]), float(size[1])
    s = max(0.8, H / 1080.0)          # hud_overlay 와 같은 글자 배율
    return draw(p, W, H, s, card, below, family)
