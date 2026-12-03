"""챔피언 원형 아이콘 묶음(스킨별). 게임이 점수판·미니맵·HUD 초상화에 쓰는 바로 그 그림이다.
받는 곳: CommunityDragon game/assets/characters/<챔피언>/hud/*_circle*.png (tools/fetch_circles.py).

Data Dragon 기본 그림과 달리 스킨이 들어 있어, 스킨 쓴 챔피언도 맞출 수 있다.
실측(12-03, 일부): 점수판 초상화 아칼리 0.79(2등 0.61), 아리 0.78.
"""
import glob
import os

import cv2
import numpy as np

from .minimap2 import circle_mask


def _load(path):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.shape[2] == 4:
        a = im[:, :, 3:4].astype(np.float32) / 255
        im = (im[:, :, :3].astype(np.float32) * a).astype(np.uint8)
    return im


class CircleBank:
    def __init__(self, root):
        self.items = []                       # (챔피언 id, 파일 이름, BGR)
        for f in sorted(glob.glob(os.path.join(root, "*", "*.png"))):
            im = _load(f)
            if im is not None:
                self.items.append((os.path.basename(os.path.dirname(f)), os.path.basename(f), im))
        self._cache = {}

    def champions(self):
        return sorted({c for c, _, _ in self.items})

    def _sized(self, s):
        if s not in self._cache:
            self._cache[s] = [cv2.resize(im, (s, s), interpolation=cv2.INTER_AREA).astype(np.float32)
                              for _, _, im in self.items]
        return self._cache[s]

    def get(self, champ, fname):
        for c, f, im in self.items:
            if c == champ and f == fname:
                return im
        return None

    def rank(self, crop, sizes, inner=0.36, champs=None):
        """crop(정사각, 원이 가운데)과 모든 아이콘을 맞춰 [(점수, 챔피언, 파일)] 높은 순.
        inner: 가장자리 고리·레벨 표시를 빼려고 안쪽 원만 본다."""
        P = crop.astype(np.float32)
        best = {}
        for s in sizes:
            if s > min(P.shape[:2]):
                continue
            m = np.repeat(circle_mask(s, inner)[:, :, None], 3, 2)
            for (c, f, _), t in zip(self.items, self._sized(s)):
                if champs is not None and c not in champs:
                    continue
                r = cv2.matchTemplate(P, t, cv2.TM_CCOEFF_NORMED, mask=m)
                v = float(np.nanmax(r))
                if v > best.get((c, f), -2):
                    best[(c, f)] = v
        out = sorted(((v, c, f) for (c, f), v in best.items()), reverse=True)
        return out

    @staticmethod
    def by_champion(ranked):
        """[(점수, 챔피언, 가장 맞은 파일)] 챔피언마다 최고만"""
        seen, out = set(), []
        for v, c, f in ranked:
            if c not in seen:
                seen.add(c)
                out.append((v, c, f))
        return out
