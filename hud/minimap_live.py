"""실시간 미니맵: 공식 API 명단(챔피언·스킨·팀)으로 템플릿을 만들고, 내 화면의 미니맵에서 10명을 따라간다.

템플릿 = 그 스킨이 게임에서 쓰는 원형 아이콘(iconCircle). CommunityDragon 에서 처음 한 번 받아 캐시에 둔다.
  1) 스킨 bin(game/data/characters/<a>/skins/skin<N>.bin.json) 의 iconCircle 파일 이름
  2) 없으면 <a>_circle_<N> → <a>_circle_0 → <a>_circle
  (12-03 실측: 세트 8번 스킨도 iconCircle 은 기본 그림. 스킨이 미니맵 아이콘을 늘 바꾸는 건 아니다.)
실측(12-03, 720p 영상 2판): 원형 아이콘 템플릿 A 29/30·엉뚱 0·유령 0, C 22/24·엉뚱 0, 한 장 약 25ms.

게임에 아무것도 보내지 않는다. 화면을 찍은 그림과 공식 API 자료만 쓴다.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

import cv2
import numpy as np

from .minimap import find_minimap
from .minimap2 import REF_SIDE, MinimapReader
from .zones import zone, zone_ko

CDRAGON = "https://raw.communitydragon.org/latest"
UA = {"User-Agent": "lol-coach-overlay/0.1"}
BOX_RECHECK_S = 15.0     # 미니맵 자리 다시 찾기 간격(초)


def _get(url, timeout=10):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _decode(png):
    im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.shape[2] == 4:
        a = im[:, :, 3:4].astype(np.float32) / 255
        im = (im[:, :, :3].astype(np.float32) * a).astype(np.uint8)
    return im


class IconSource:
    """챔피언 id(Data Dragon, 예 'Sett')·스킨 번호 -> 원형 아이콘 BGR. 받은 건 cache_dir 에 둔다."""

    def __init__(self, cache_dir, offline=False):
        self.dir = cache_dir
        self.offline = offline
        os.makedirs(cache_dir, exist_ok=True)
        self._names = self._load_names()

    def _names_path(self):
        return os.path.join(self.dir, "icon_names.json")

    def _load_names(self):
        try:
            with open(self._names_path(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_names(self):
        try:
            with open(self._names_path(), "w", encoding="utf-8") as f:
                json.dump(self._names, f)
        except OSError:
            pass

    def circle_name(self, champ, skin):
        """iconCircle 파일 이름(확장자 뺀 소문자) 또는 None"""
        key = "%s/%d" % (champ, skin)
        if key in self._names:
            return self._names[key]
        if self.offline:
            return None
        alias = champ.lower()
        b = _get("%s/game/data/characters/%s/skins/skin%d.bin.json" % (CDRAGON, alias, skin))
        name = None
        if b:
            try:
                d = json.loads(b)
                for k, obj in d.items():
                    if isinstance(obj, dict) and k.lower().endswith("/skins/skin%d" % skin):
                        p = obj.get("iconCircle")
                        if p:
                            name = re.sub(r"\.(tex|dds|png)$", "", p.split("/")[-1].lower())
            except ValueError:
                pass
        self._names[key] = name
        self._save_names()
        return name

    def get(self, champ, skin=0):
        alias = champ.lower()
        tries = []
        n = self.circle_name(champ, skin)
        if n:
            tries.append(n)
        tries += ["%s_circle_%d" % (alias, skin), "%s_circle_0" % alias, "%s_circle" % alias]
        for stem in dict.fromkeys(tries):
            path = os.path.join(self.dir, stem + ".png")
            if os.path.exists(path):
                with open(path, "rb") as f:
                    im = _decode(f.read())
                if im is not None:
                    return im
            if self.offline:
                continue
            png = _get("%s/game/assets/characters/%s/hud/%s.png" % (CDRAGON, alias, stem))
            if png:
                im = _decode(png)
                if im is not None:
                    with open(path, "wb") as f:
                        f.write(png)
                    return im
        return None


def roster_from_api(data, champion_id_from_player):
    """allgamedata -> ([(챔피언 id, 스킨, 팀 'ORDER'|'CHAOS')], 내 팀)"""
    me = (data.get("activePlayer") or {})
    my_name = me.get("riotId") or me.get("summonerName")
    out, my_team = [], None
    for p in data.get("allPlayers") or []:
        cid = champion_id_from_player(p)
        if not cid:
            continue
        out.append((cid, int(p.get("skinID") or 0), p.get("team")))
        if my_name and my_name in (p.get("riotId"), p.get("summonerName")):
            my_team = p.get("team")
    return out, my_team


class LiveMinimap:
    """명단이 정해지면 템플릿을 받아 두고(배경), 장마다 read(frame, game_time)."""

    def __init__(self, icons):
        self.icons = icons
        self.reader = None
        self.team = {}            # 챔피언 -> 'ORDER'|'CHAOS'
        self.my_team = None
        self.box = None
        self._box_t = 0.0
        self.last_mm = None       # 마지막으로 읽은 미니맵(REF_SIDE 로 줄인 BGR). 캠프 타이머(hud.camps)가 같은 그림을 다시 쓴다
        self.last = {}            # 챔피언 -> (게임 시각, x, y)
        self.visible = {}         # 챔피언 -> bool (마지막 장)
        self._key = None
        self._lock = threading.Lock()
        self._loading = False

    def set_roster(self, roster, my_team):
        """roster: [(챔피언 id, 스킨, 팀)]. 같은 명단이면 아무것도 안 한다. 아이콘 받기는 배경 스레드."""
        key = (tuple(sorted(roster)), my_team)
        if key == self._key or self._loading:
            return
        self._key = key
        self._loading = True

        def load():
            try:
                T = {}
                for cid, skin, _ in roster:
                    im = self.icons.get(cid, skin)
                    if im is not None:
                        T[cid] = im
                with self._lock:
                    self.reader = MinimapReader(T, kind="circle") if T else None
                    self.team = {cid: tm for cid, _, tm in roster}
                    self.my_team = my_team
                    self.last, self.visible, self.box = {}, {}, None
            finally:
                self._loading = False
        threading.Thread(target=load, daemon=True).start()

    def read(self, frame, game_time):
        with self._lock:
            rd = self.reader
        if rd is None:
            return None
        now = time.monotonic()
        # 첫 장이 로딩 화면일 수 있고, 게임 중에 미니맵 크기를 바꿀 수도 있어 가끔 다시 찾는다.
        if self.box is None or now - self._box_t > BOX_RECHECK_S:
            box = find_minimap(frame)
            self._box_t = now
            if box is not None:
                self.box = box
            elif self.box is None:
                return None
        x, y, w, h = self.box
        mm = frame[y:y + h, x:x + w]
        if w != REF_SIDE:
            # 값을 고른 720p 미니맵 크기로 맞춘다. 1080p 도 같은 조건이 되고 한 장 60ms -> 25ms(12-03 실측).
            mm = cv2.resize(mm, (REF_SIDE, REF_SIDE), interpolation=cv2.INTER_AREA)
        self.last_mm = mm
        res = rd.read(mm, game_time)
        for n, s in res.items():
            self.visible[n] = s is not None
            if s is not None:
                self.last[n] = (game_time, s.x, s.y)
        return res

    def enemies(self, game_time):
        """상대 5명: [{champ, visible, ago(초, 못 봤으면 None), x, y, zone, zone_ko}] 오래 안 보인 순"""
        if self.my_team is None:
            return []
        side = "blue" if self.my_team == "ORDER" else "red"
        out = []
        for cid, tm in self.team.items():
            if tm == self.my_team:
                continue
            if cid in self.last:
                t, x, y = self.last[cid]
                out.append({"champ": cid, "visible": bool(self.visible.get(cid)),
                            "ago": round(max(0.0, game_time - t), 1), "x": round(x, 3), "y": round(y, 3),
                            "zone": zone(x, y), "zone_ko": zone_ko(x, y, side)})
            else:
                out.append({"champ": cid, "visible": False, "ago": None, "x": None, "y": None,
                            "zone": None, "zone_ko": None})
        out.sort(key=lambda e: (e["visible"], -(e["ago"] if e["ago"] is not None else 1e9)))
        return out
