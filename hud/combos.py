"""쿨다운이 바뀌는 순간으로 연계기를 잡는다.

동작을 알아보는 게 아니라 **상태가 바뀌는 순간**을 본다. 스킬을 쓰면 그 칸이
'준비됨'에서 '쿨다운'으로 넘어가거나 남은 초가 갑자기 커진다. 그 테두리만 모으면 되고,
이 방법은 실시간 화면과 유튜브 영상에서 똑같이 돌아간다.

플래시(F)가 갑자기 ~300초가 되고 0.3초 안에 Q 도 돌기 시작했으면 '플래시 + Q' 다.
"""
from dataclasses import dataclass

SPELL_FULL = {"flash": 300, "ignite": 180, "teleport": 300, "heal": 240, "ghost": 210}


@dataclass
class CastEvent:
    t: float
    slot: str          # 'q','w','e','r','d','f'
    cd: float | None   # 돌기 시작한 쿨다운(초). 못 읽었으면 None
    kind: str          # 'start' 새로 돌기 시작 | 'recast' 돌던 중 다시 커짐


def cast_events(states, min_gap=0.8, min_cd=1.4):
    """[CastEvent] — 시간순.

    숫자를 못 읽는 장이 섞이므로, '값이 없다가 생겼다'를 그대로 사용으로 보면 안 된다.
    마지막으로 읽은 값에서 흐른 시간만큼 뺀 값(예상)보다 **커졌을 때만** 새로 쓴 것으로 본다.
    예상이 0 아래로 내려간 뒤(쿨이 다 돌고 난 뒤)에 숫자가 보이면 그것도 새로 쓴 것이다.
    """
    last = {}
    last_ev = {}
    out = []
    for st in states:
        t = st["t"]
        slots = dict(st["abilities"])
        slots.update(st["spells"])
        for slot, cur in slots.items():
            cd = cur["cd"]
            if cd is None or cd < min_cd:
                continue
            p = last.get(slot)
            kind = None
            if p is None:
                # 처음 본 장은 '이미 돌고 있던 것'인지 '지금 쓴 것'인지 알 수 없다. 사용으로 치지 않는다.
                last[slot] = (t, cd)
                continue
            else:
                dt = t - p[0]
                expected = p[1] - dt
                if expected <= 0.3:
                    kind = "start"
                elif cd > expected + 1.0 + 0.3 * dt:
                    kind = "recast"
            if kind and t - last_ev.get(slot, -99) >= min_gap:
                out.append(CastEvent(round(t, 3), slot, cd, kind))
                last_ev[slot] = t
            last[slot] = (t, cd)
    out.sort(key=lambda e: e.t)
    return out


def step_casts(states, k=6.0, floor=0.05, min_gap=0.8, hold_s=0.6):
    """밝기가 **뚝 떨어지는 순간**으로 사용을 잡는다.

    숫자는 읽히는 장이 드문드문해 연계기를 놓친다. 밝기는 모든 장에 있어 촘촘하다.
    스킬을 쓰면 어두운 덮개가 씌워져 한 장 만에 뚝 떨어진다(실측 0.62 -> 0.39).
    보통 장끼리의 흔들림은 0.01 수준이라 **그 칸 자신의 흔들림**에 견주면 되고,
    칸마다 절대 문턱을 정할 필요가 없다 — 챔피언마다 아이콘이 달라도 그대로 쓴다.
    """
    import statistics as st
    out, slots = [], {}
    for r in states:
        for grp in ("abilities", "spells"):
            for s, d in r[grp].items():
                slots.setdefault(s, []).append((r["t"], d["v"], d["cd"]))
    for s, seq in slots.items():
        dv = [seq[i][1] - seq[i - 1][1] for i in range(1, len(seq))]
        if len(dv) < 20:
            continue
        sigma = st.median([abs(x) for x in dv]) * 1.4826 or 0.005
        last = -99.0
        for i, d in enumerate(dv):
            t = seq[i + 1][0]
            if d >= -max(floor, k * sigma) or t - last < min_gap:
                continue
            # 진짜 사용이면 어두운 채로 머문다. 아이콘 그림이 반짝여 생긴 하락은 바로 되돌아온다.
            tail = [v for tt, v, _ in seq[i + 2:] if tt - t <= hold_s]
            if not tail or sum(tail) / len(tail) > seq[i][1] + 0.4 * d:
                continue
            out.append(CastEvent(round(t, 3), s, seq[i + 1][2], "drop"))
            last = t
    out.sort(key=lambda e: e.t)
    # 죽거나 화면이 어두워지면 모든 칸이 한꺼번에 어두워진다. 그건 연계기가 아니다.
    at = {}
    for e in out:
        at.setdefault(e.t, set()).add(e.slot)
    bad = {t for t, ss in at.items() if len(ss) >= 4}
    return [e for e in out if e.t not in bad]


def merge_events(a, b, window=0.4):
    """두 길(숫자·밝기)에서 나온 사건을 합친다. 같은 칸·같은 순간이면 하나로 본다."""
    out = list(a)
    for e in b:
        if not any(o.slot == e.slot and abs(o.t - e.t) <= window for o in out):
            out.append(e)
    out.sort(key=lambda x: x.t)
    return out


def combos(events, window=0.5, min_size=2):
    """같은 창 안에서 두 칸 이상이 같이 돌면 연계기로 본다."""
    out, i = [], 0
    while i < len(events):
        j = i + 1
        while j < len(events) and events[j].t - events[i].t <= window:
            j += 1
        group = events[i:j]
        slots = []
        for e in group:
            if e.slot not in slots:
                slots.append(e.slot)
        if len(slots) >= min_size:
            out.append({"t": group[0].t, "slots": slots,
                        "span": round(group[-1].t - group[0].t, 3),
                        "cds": {e.slot: e.cd for e in group}})
            i = j
        else:
            i += 1
    return out


def looks_like_flash(ev):
    return ev.slot in ("d", "f") and ev.cd is not None and 230 <= ev.cd <= 310
