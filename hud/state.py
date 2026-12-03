"""칸마다 '준비됨 / 쿨다운' 을 가린다.

아이콘 밝기(v)는 쿨다운 동안 어두운 부채꼴이 덮여 뚜렷하게 낮다. 실측(sRT-rui4Wls_150, W 스킬)에서
쿨다운 0.30 -> 준비됨 0.62 로 두 배 가까이 뛴다. 다만 챔피언마다 아이콘 그림이 달라 고정 문턱은
못 쓴다. 그래서 칸마다 본 값들을 두 무리로 갈라(Otsu) 문턱을 스스로 잡는다.

숫자(남은 초)와 달리 이 신호는 글자를 못 읽어도 되므로 연계기 판정의 기둥으로 쓴다.
"""
import numpy as np


def otsu_threshold(values, bins=48):
    v = np.asarray([x for x in values if x is not None], dtype=np.float32)
    if len(v) < 20:
        return None
    lo, hi = float(v.min()), float(v.max())
    if hi - lo < 0.08:          # 한 무리뿐 — 내내 준비됐거나 내내 쿨다운
        return None
    hist, edges = np.histogram(v, bins=bins, range=(lo, hi))
    tot = hist.sum()
    w0 = np.cumsum(hist)
    w1 = tot - w0
    mids = (edges[:-1] + edges[1:]) / 2
    m0 = np.cumsum(hist * mids) / np.maximum(w0, 1)
    m1 = (np.cumsum((hist * mids)[::-1])[::-1] - hist * mids + hist * mids)
    m1 = (hist * mids).sum() - np.cumsum(hist * mids)
    m1 = m1 / np.maximum(w1, 1)
    var = w0 * w1 * (m0 - m1) ** 2
    k = int(np.argmax(var[:-1]))
    return float(mids[k])


class SlotTracker:
    """한 칸의 준비/쿨다운을 따라간다. hold 는 한두 장 튀는 걸 무시하기 위한 것."""

    def __init__(self, thr=None, hold=2):
        self.thr = thr
        self.hold = hold
        self.ready = None
        self._pending = None
        self._count = 0

    def update(self, v, cd=None):
        """-> (ready, event) event 는 'cast'(준비됨->쿨다운) 또는 'up'(쿨다운->준비됨) 또는 None"""
        if cd is not None:
            raw = False
        elif self.thr is None:
            return self.ready, None
        else:
            raw = v >= self.thr
        if raw == self._pending:
            self._count += 1
        else:
            self._pending, self._count = raw, 1
        if self._count < self.hold:
            return self.ready, None
        if self.ready is None:
            self.ready = raw
            return self.ready, None
        if raw != self.ready:
            self.ready = raw
            return self.ready, ("up" if raw else "cast")
        return self.ready, None


def fit_thresholds(rows, slots=("q", "w", "e", "r"), spells=("d", "f")):
    out = {}
    for s in slots:
        out["a" + s] = otsu_threshold([r["abilities"][s]["v"] for r in rows if s in r["abilities"]])
    for s in spells:
        out["s" + s] = otsu_threshold([r["spells"][s]["v"] for r in rows if s in r["spells"]])
    return out


def track(rows, thresholds=None, hold=2):
    """[(t, key, event, cd)] — 밝기로 뽑은 사용/회복 순간."""
    th = thresholds or fit_thresholds(rows)
    tr = {k: SlotTracker(v, hold) for k, v in th.items()}
    out = []
    for r in rows:
        for grp, pre in (("abilities", "a"), ("spells", "s")):
            for s, d in r[grp].items():
                k = pre + s
                if k not in tr:
                    continue
                _, ev = tr[k].update(d["v"], d["cd"])
                if ev:
                    out.append((round(r["t"], 3), k, ev, d["cd"]))
    return out, th
