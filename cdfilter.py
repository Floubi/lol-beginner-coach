"""화면에서 읽은 쿨다운 숫자를 시간으로 걸러서 보여 준다.

왜: 숫자 판독은 한 장씩 보면 가끔 틀린다(lol-hud 실측: 2초 떨어진 두 읽기가 맞는 비율 84%, Q·D 칸이 약함).
쿨다운이 도는 동안 '끝나는 시각 = 지금 + 남은 초'는 변하지 않으므로,
- 1초 넘게 떨어진 두 읽기가 같은 끝나는 시각을 가리킬 때만 믿고(확정),
- 확정 뒤에는 그 끝나는 시각에서 매끄럽게 세어 내려간다. 숫자를 한동안 못 읽어도 계속 센다.
- 다른 끝나는 시각이 다시 두 번 맞아떨어지면(스킬을 또 씀·쿨 감소) 그쪽으로 바꾼다.
- 확정 전 값은 숨긴다(틀린 숫자를 잠깐 띄우는 것보다 1초 늦게 띄우는 게 낫다).

게임에 아무것도 보내지 않는다. 화면 판독 결과만 다룬다.
"""

TOL_S = 1.0          # 같은 끝나는 시각으로 볼 차이
MIN_GAP_S = 0.8      # 확정에 쓰는 두 읽기의 최소 간격(바로 옆 장은 같은 오판을 되풀이하기 쉽다)
KEEP_S = 4.0         # 확정 후보로 들고 있는 시간
READY_CLEAR_S = 1.2  # 남은 시간이 있는데 '됨'(밝은 아이콘·숫자 없음)이 이 초만큼 이어지면 쿨 초기화로 본다
SWITCH_MATES = 2     # 이미 확정된 값을 다른 값으로 바꾸려면 맞는 앞 읽기가 이만큼(처음 확정은 1개)
MAX_CD = {"abilities": 200.0, "spells": 420.0}   # 이보다 긴 쿨은 없다(R 최장 약 3분, 순간이동 6분). 넘으면 오판


class _Slot:
    __slots__ = ("end", "cands", "ready_since")

    def __init__(self):
        self.end = None       # 확정된 끝나는 시각
        self.cands = []       # [(읽은 시각, 끝나는 시각, 읽은 남은 초)]
        self.ready_since = None


class CooldownFilter:
    def __init__(self):
        self._slots = {}

    def update(self, key, slot, d, t):
        """d: 판독기의 칸 dict({'ready','cd',...}). 걸러 낸 새 dict를 돌려준다(원래 값은 'cd_raw')."""
        s = self._slots.setdefault((key, slot), _Slot())
        cd = d.get("cd")
        out = dict(d)
        out["cd_raw"] = cd
        if s.end is not None and s.end - t <= 0:
            s.end = None
        if cd is not None and 0 < cd <= MAX_CD.get(key, 420.0):
            s.ready_since = None
            # 게임은 남은 초를 올림해서 정수로 보여 준다('3' = 2.0~3.0초 남음). 가운데(-0.5)를 끝나는 시각으로.
            e = t + cd - (0.5 if cd >= 1 and cd == int(cd) else 0.0)
            s.cands = [c for c in s.cands if t - c[0] <= KEEP_S]
            if s.end is None or abs(e - s.end) > TOL_S:
                # 숫자가 실제로 줄었어야 한다(앞 읽기의 남은 초 ≥ 지금 + 0.5). 안 그러면 멈춘 값(늘 '1' 등)이
                # 0.8초 간격·1초 오차 안에 들어와 확정돼 버린다(12-03 sRT 영상 F 칸).
                mates = [c[1] for c in s.cands
                         if t - c[0] >= MIN_GAP_S and abs(c[1] - e) <= TOL_S and c[2] >= cd + 0.5]
                if len(mates) >= (1 if s.end is None else SWITCH_MATES):
                    s.end = (sum(mates) + e) / (len(mates) + 1)
            s.cands.append((t, e, cd))
        elif d.get("ready") is True and s.end is not None:
            if s.ready_since is None:
                s.ready_since = t
            # 장 수가 아니라 시간으로 센다: 숫자가 그림과 붙어 0.3~1초 '됨'으로 읽히는 일이 잦아(12-03 실측)
            # 3장(0.3초)만에 지우면 확정된 108초짜리 R 이 '됨'으로 바뀌었다. 4영상 견줌: 0.3초 63번 → 1.2초 16번 잘못 됨,
            # 진짜 준비 표시는 그대로(1.6초부터 줄어듦).
            if t - s.ready_since >= READY_CLEAR_S:
                s.end = None
                s.cands = []
        else:
            s.ready_since = None     # 어두운 칸(숫자 못 읽음)은 '됨'이 이어진 게 아니다
        if s.end is not None:
            out["cd"] = round(s.end - t, 1)
            out["ready"] = False
        else:
            out["cd"] = None
        return out

    def apply(self, data, t):
        """판독 결과 전체(abilities·spells)를 걸러 data를 바꾼다."""
        for key in ("abilities", "spells"):
            slots = data.get(key)
            if slots:
                data[key] = {n: self.update(key, n, d, t) for n, d in slots.items()}
        return data
