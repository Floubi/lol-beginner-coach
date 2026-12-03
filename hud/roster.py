"""한 판의 점수판 장면들 -> 10칸의 챔피언·스킨·미니맵 템플릿.

증거 두 가지를 합친다.
  1) 초상화 -> 스킨별 원형 아이콘(CircleBank) 맞추기. 장면마다 챔피언별 최고점, 장면 평균.
  2) 이름 칸 글자(OCR) -> 챔피언 이름(ChampNames). 스트리머 모드면 챔피언 이름이 나오고,
     아니면 소환사 이름이라 대개 아무 챔피언에도 안 맞는다(라틴 글자는 더 엄하게 본다: 'theshy'->쓰레쉬 오답 실측).
'?' 초상화(아직 못 본 적)는 기준 그림과 0.52 이상 닮으면 뺀다(12-03: '?' 0.56~0.99, 아닌 것 0.48 이하).
한 판에 같은 챔피언은 한 명뿐이라, 점수 높은 칸부터 차례로 정한다.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .minimap2 import circle_mask
from .scoreboard import Scoreboard

DATA = Path(__file__).resolve().parent.parent / "data"
UNKNOWN_MIN = 0.52
NAME_BONUS = 0.15        # 이름 글자가 그 챔피언과 맞으면 더하는 점수
PORTRAIT_SIZES = (24, 26, 28)


def _has_hangul(s):
    return any(0xAC00 <= ord(c) < 0xAC00 + 11172 for c in s)


@dataclass
class Slot:
    index: int
    team: str                     # 'blue'(왼쪽 열) | 'red'(오른쪽 열)
    champ: str | None = None
    skin_file: str | None = None
    score: float = 0.0            # 합친 점수
    margin: float = 0.0           # 1등과 2등 차이
    name_text: str = ""
    name_champ: str | None = None
    frames: int = 0               # 쓴 장면 수('?' 뺀)
    portrait: np.ndarray | None = field(default=None, repr=False)   # 가장 선명한 초상화(템플릿 후보)


class RosterReader:
    def __init__(self, bank, names, ocr_engine=None):
        self.bank, self.names, self.ocr = bank, names, ocr_engine
        unk = cv2.imread(str(DATA / "portrait_unknown_720.png")).astype(np.float32)
        self._unk = unk[4:30, 4:30]
        self._unk_m = np.repeat(circle_mask(26, 0.4)[:, :, None], 3, 2)

    def is_unknown(self, portrait):
        r = cv2.matchTemplate(portrait.astype(np.float32), self._unk, cv2.TM_CCOEFF_NORMED, mask=self._unk_m)
        return float(r.max()) >= UNKNOWN_MIN

    def read(self, frames):
        """frames: 점수판이 떠 있는 BGR 장면 목록(같은 판). 반환 [Slot x10]"""
        if not frames:
            return []
        sb = Scoreboard(frames[0].shape[1], frames[0].shape[0])
        champ_scores = [defaultdict(list) for _ in range(10)]   # 칸 -> 챔피언 -> [장면별 점수]
        skin_votes = [defaultdict(Counter) for _ in range(10)]
        name_votes = [Counter() for _ in range(10)]
        texts = [Counter() for _ in range(10)]
        best_por = [(-1.0, None)] * 10
        for fr in frames:
            names = self.read_names(sb, fr)
            for i in range(10):
                p = sb.portrait(fr, i)
                if names:
                    txt, _ = names[i]
                    texts[i][txt] += 1
                    c, sim = self.names.match(txt, min_sim=0.6 if _has_hangul(txt) else 0.9)
                    if c:
                        name_votes[i][c] += 1
                if self.is_unknown(p):
                    continue
                ranked = self.bank.by_champion(self.bank.rank(p, PORTRAIT_SIZES))
                for v, c, f in ranked:
                    champ_scores[i][c].append(v)
                    skin_votes[i][c][f] += 1
                if ranked and ranked[0][0] > best_por[i][0]:
                    best_por = best_por[:i] + [(ranked[0][0], p)] + best_por[i + 1:]
        # 칸마다 챔피언 후보 점수
        cand = []
        slots = []
        for i in range(10):
            s = Slot(i, "blue" if i < 5 else "red")
            s.frames = len(next(iter(champ_scores[i].values()), []))
            s.name_text = texts[i].most_common(1)[0][0] if texts[i] else ""
            s.name_champ = name_votes[i].most_common(1)[0][0] if name_votes[i] else None
            s.portrait = best_por[i][1]
            tot = {c: float(np.mean(v)) for c, v in champ_scores[i].items()}
            if s.name_champ:
                tot[s.name_champ] = tot.get(s.name_champ, 0.0) + NAME_BONUS
            order = sorted(tot.items(), key=lambda kv: -kv[1])
            for c, v in order[:8]:
                cand.append((v, i, c))
            s._order = order
            slots.append(s)
        # 높은 점수부터: 칸 하나에 챔피언 하나, 챔피언 하나는 칸 하나
        taken_c, done = set(), set()
        for v, i, c in sorted(cand, reverse=True):
            if i in done or c in taken_c:
                continue
            s = slots[i]
            s.champ, s.score = c, round(v, 3)
            rest = [vv for cc, vv in s._order if cc != c]
            s.margin = round(v - (rest[0] if rest else 0.0), 3)
            s.skin_file = skin_votes[i][c].most_common(1)[0][0] if skin_votes[i][c] else None
            taken_c.add(c)
            done.add(i)
        for s in slots:
            del s._order
        return slots

    def read_names(self, sb, frame):
        if self.ocr is None:
            return None
        return sb.read_names(frame, self.ocr)
