"""점수판에서 읽은 글자(OCR 결과, 자주 틀림)를 챔피언 이름에 맞춘다.
한글은 자모로 풀어 편집 거리를 잰다: '클리크램크' 와 '블리츠크랭크' 는 글자 단위로는 멀지만 자모로는 가깝다.
스트리머 모드가 아니면 이름 칸에 소환사 이름이 나오므로, 어느 챔피언과도 충분히 가깝지 않으면 None."""
import json
from pathlib import Path

_CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
_JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
_JONG = ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'


def jamo(s):
    out = []
    for ch in s:
        o = ord(ch) - 0xAC00
        if 0 <= o < 11172:
            out += [_CHO[o // 588], _JUNG[(o % 588) // 28]]
            if o % 28: out.append(_JONG[o % 28])
        elif not ch.isspace() and ch.isalnum():
            out.append(ch.lower())
    return ''.join(out)


def _lev(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


class ChampNames:
    def __init__(self, path):
        d = json.load(open(path))['data']
        self.ids = list(d)
        self.ko = {k: v['name'] for k, v in d.items()}
        self._j = {k: jamo(v['name']) for k, v in d.items()}
        self._e = {k: jamo(k) for k in d}

    def match(self, text, min_sim=0.6, min_gap=0.1):
        """(champion_id, sim) 또는 (None, best_sim). sim = 1 - 거리/긴 쪽 길이"""
        q = jamo(text)
        if len(q) < 2:
            return None, 0.0
        sims = []
        for k in self.ids:
            best = 0.0
            for ref in (self._j[k], self._e[k]):
                best = max(best, 1 - _lev(q, ref) / max(len(q), len(ref)))
            sims.append((best, k))
        sims.sort(reverse=True)
        (s1, k1), (s2, _) = sims[0], sims[1]
        if s1 >= min_sim and s1 - s2 >= min_gap:
            return k1, round(s1, 3)
        return None, round(s1, 3)
