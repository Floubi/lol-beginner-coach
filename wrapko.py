# 패널 폭에 맞춰 줄을 미리 접는다.
# Qt 의 setWordWrap 을 쓰지 않는 이유: 줄바꿈을 켜면 adjustSize() 가 높이를 잘못 재서
# 아랫줄이 잘린다. 그리고 이 서버엔 PyQt5 가 없어서(ARM) Qt 쪽 동작을 시험할 수가 없다.
# 여기서 접으면 평범한 파이썬이라 시험이 된다.

# 폭 단위는 '반각 한 칸'. 한글·한자·가나는 2칸, 나머지는 1칸으로 센다.
# 한글 글자는 어떤 한글 글꼴에서도 가로 1em 이라 글꼴이 달라져도 이 셈이 크게 안 틀린다.
def width(ch):
    o = ord(ch)
    if (0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x115F or 0x3000 <= o <= 0x303F
            or 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF or 0xFF01 <= o <= 0xFF60):
        return 2
    return 1


def text_width(s):
    return sum(width(c) for c in s)


def wrap_line(line, cols):
    """한 줄을 cols 칸 안에 들어가게 접는다. 이어지는 줄은 원래 들여쓰기 + 2칸 더 넣는다."""
    if text_width(line) <= cols:
        return [line]
    indent = line[:len(line) - len(line.lstrip(" "))]
    cont = indent + "  "
    out, cur, budget = [], indent, cols - text_width(indent)
    for word in line.strip().split(" "):
        w = text_width(word)
        if cur.strip() and text_width(cur) + 1 + w > cols:
            out.append(cur.rstrip())
            cur, budget = cont, cols - text_width(cont)
            # 한 낱말이 한 줄보다 길면 글자 단위로 쪼갠다(안 그러면 그대로 넘친다).
        if w > budget:
            for c in word:
                if text_width(cur) + width(c) > cols:
                    out.append(cur.rstrip()); cur = cont
                cur += c
            continue
        cur += ("" if cur in (indent, cont) else " ") + word
    if cur.strip():
        out.append(cur.rstrip())
    return out


def wrap_lines(lines, cols):
    out = []
    for line in lines:
        out += wrap_line(line, cols)
    return out
