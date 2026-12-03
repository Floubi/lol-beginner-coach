import json
import os
import re
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "https://ddragon.leagueoflegends.com"
FILES = ("champion", "item", "runesReforged")
IMAGE_KINDS = ("champion", "item", "spell", "rune")
# 능력치 조각은 runesReforged 에 없어서 아이콘 경로를 따로 적어 둔다.
SHARD_ICONS = {
    5001: "perk-images/StatMods/StatModsHealthScalingIcon.png",
    5005: "perk-images/StatMods/StatModsAttackSpeedIcon.png",
    5007: "perk-images/StatMods/StatModsCDRScalingIcon.png",
    5008: "perk-images/StatMods/StatModsAdaptiveForceIcon.png",
    5010: "perk-images/StatMods/StatModsMovementSpeedIcon.png",
    5011: "perk-images/StatMods/StatModsHealthPlusIcon.png",
    5013: "perk-images/StatMods/StatModsTenacityIcon.png",
}


class DataDragonError(Exception):
    pass


class DataDragon:
    def __init__(self, cache_dir, offline=False):
        self.cache_dir = cache_dir
        self.offline = offline
        os.makedirs(cache_dir, exist_ok=True)
        self.version = self._resolve_version()
        self.champions = self._load("champion")["data"]
        self.items = self._load("item")["data"]
        self.rune_trees = self._load("runesReforged")
        self.spells = self._load("summoner")["data"]
        self._index()

    def _cached_versions(self):
        found = set()
        for name in os.listdir(self.cache_dir):
            m = re.fullmatch(r"champion-(.+)\.json", name)
            if m:
                found.add(m.group(1))
        return sorted(found, key=lambda v: [int(x) for x in re.findall(r"\d+", v)], reverse=True)

    def _resolve_version(self):
        if not self.offline:
            try:
                r = requests.get(BASE + "/api/versions.json", timeout=10)
                r.raise_for_status()
                return r.json()[0]
            except (requests.RequestException, ValueError, IndexError):
                pass
        cached = self._cached_versions()
        if cached:
            return cached[0]
        raise DataDragonError(
            "데이터 드래곤을 못 받았고 cache/ 에도 자료가 없음. 인터넷 연결 확인할 것."
        )

    def _load(self, name):
        path = os.path.join(self.cache_dir, "%s-%s.json" % (name, self.version))
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        url = "%s/cdn/%s/data/ko_KR/%s.json" % (BASE, self.version, name)
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            payload = r.json()
        except (requests.RequestException, ValueError) as exc:
            raise DataDragonError("데이터 드래곤 %s 받기 실패: %s" % (name, exc))
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)
        return payload

    def _index(self):
        self.id_by_key = {}
        self.id_by_name = {}
        for cid, c in self.champions.items():
            self.id_by_key[int(c["key"])] = cid
            self.id_by_name[c["name"]] = cid
        self.spell_names = {}
        for sp in self.spells.values():
            self.spell_names[int(sp["key"])] = sp["name"]
        self.rune_names = {}
        for tree in self.rune_trees:
            self.rune_names[tree["id"]] = tree["name"]
            for slot in tree["slots"]:
                for rune in slot["runes"]:
                    self.rune_names[rune["id"]] = rune["name"]

    def champion_name(self, champion_id):
        if champion_id is None:
            return "알 수 없는 챔피언"
        c = self.champions.get(champion_id)
        return c["name"] if c else champion_id

    def champion_id_from_key(self, key):
        try:
            return self.id_by_key.get(int(key))
        except (TypeError, ValueError):
            return None

    def champion_id_from_player(self, player):
        raw = player.get("rawChampionName") or ""
        if raw.startswith("game_character_displayname_"):
            cid = raw.split("game_character_displayname_", 1)[1]
            if cid in self.champions:
                return cid
        name = player.get("championName")
        if name in self.id_by_name:
            return self.id_by_name[name]
        if name in self.champions:
            return name
        return None

    def item_name(self, item_id):
        it = self.items.get(str(item_id))
        return it["name"] if it else "아이템 %s" % item_id

    def item_cost(self, item_id):
        it = self.items.get(str(item_id))
        return it["gold"]["total"] if it else 0

    def item_tags(self, item_id):
        it = self.items.get(str(item_id))
        return it.get("tags") or [] if it else []

    def item_into(self, item_id):
        it = self.items.get(str(item_id))
        return [int(x) for x in (it.get("into") or [])] if it else []

    def item_components(self, item_id):
        it = self.items.get(str(item_id))
        return [int(x) for x in (it.get("from") or [])] if it else []

    def spell_name(self, spell_id):
        if spell_id is None:
            return "알 수 없는 스펠"
        try:
            return self.spell_names.get(int(spell_id), "스펠 %s" % spell_id)
        except (TypeError, ValueError):
            return "스펠 %s" % spell_id

    def rune_name(self, rune_id):
        return self.rune_names.get(rune_id, "룬 %s" % rune_id)

    # -- 아이콘 ---------------------------------------------------------------
    # 그림은 cache/img/<종류>/ 에 둔다. *_icon_path() 는 인터넷에 나가지 않는다:
    # 파일이 있으면 그 경로, 없으면 회색 플레이스홀더 경로를 돌려준다(화면이 멈추면 안 되므로).
    # 받는 일은 ensure_images() 가 한다. UI 는 이걸 배경 스레드에서 부른다.

    def _img_dir(self, kind=None):
        base = os.path.join(self.cache_dir, "img")
        return os.path.join(base, kind) if kind else base

    def _rune_icons(self):
        """룬·계열·능력치 조각 id -> CDN 안쪽 경로."""
        icons = dict(SHARD_ICONS)
        for tree in self.rune_trees:
            icons[tree["id"]] = tree["icon"]
            for slot in tree["slots"]:
                for rune in slot["runes"]:
                    icons[rune["id"]] = rune["icon"]
        return icons

    def _spell_key(self, spell_id):
        """숫자 키(4)든 이름("SummonerFlash")이든 이름으로 맞춘다."""
        if str(spell_id) in self.spells:
            return str(spell_id)
        for name, sp in self.spells.items():
            if sp["key"] == str(spell_id):
                return name
        return None

    def placeholder_icon_path(self):
        path = os.path.join(self._img_dir(), "placeholder.png")
        if not os.path.exists(path):
            os.makedirs(self._img_dir(), exist_ok=True)
            _write_gray_png(path, 48, 48)
        return path

    def _icon_path(self, kind, name):
        if name is not None:
            path = os.path.join(self._img_dir(kind), "%s.png" % name)
            if os.path.exists(path):
                return path
        return self.placeholder_icon_path()

    def champion_icon_path(self, champion_id) -> str:
        return self._icon_path("champion", champion_id if champion_id in self.champions else None)

    def item_icon_path(self, item_id) -> str:
        return self._icon_path("item", item_id if str(item_id) in self.items else None)

    def spell_icon_path(self, spell_id) -> str:
        return self._icon_path("spell", self._spell_key(spell_id))

    def rune_icon_path(self, rune_id) -> str:
        return self._icon_path("rune", rune_id)

    def _image_jobs(self, kinds, item_ids):
        cdn = "%s/cdn/%s/img" % (BASE, self.version)
        jobs = []
        if "champion" in kinds:
            jobs += [("champion", cid, "%s/champion/%s" % (cdn, c["image"]["full"]))
                     for cid, c in self.champions.items()]
        if "item" in kinds:
            wanted = self.items if item_ids is None else [str(i) for i in item_ids]
            jobs += [("item", iid, "%s/item/%s" % (cdn, self.items[iid]["image"]["full"]))
                     for iid in wanted if iid in self.items]
        if "spell" in kinds:
            jobs += [("spell", name, "%s/spell/%s" % (cdn, sp["image"]["full"]))
                     for name, sp in self.spells.items()]
        if "rune" in kinds:
            jobs += [("rune", rid, "%s/cdn/img/%s" % (BASE, icon))
                     for rid, icon in self._rune_icons().items()]
        return jobs

    def ensure_images(self, kinds=IMAGE_KINDS, item_ids=None, progress=None):
        """없는 아이콘만 받아 둔다. (받은 수, 실패한 수)를 돌려준다.

        item_ids 를 주면 아이템은 그것만 받는다(전체는 800개가 넘는다).
        패치가 바뀌면 챔피언·아이템·스펠 그림을 다시 받는다. 룬 그림 주소엔 패치가 없다.
        progress(끝난 수, 전체 수)는 받는 스레드에서 불린다.
        """
        self.placeholder_icon_path()
        stamp = os.path.join(self._img_dir(), "version.txt")
        try:
            with open(stamp, encoding="utf-8") as f:
                stale = f.read().strip() != self.version
        except OSError:
            stale = True
        todo = []
        for kind, name, url in self._image_jobs(kinds, item_ids):
            path = os.path.join(self._img_dir(kind), "%s.png" % name)
            if not os.path.exists(path) or (stale and kind != "rune"):
                todo.append((path, url))
        if not todo:
            return 0, 0
        if self.offline:
            return 0, len(todo)
        for kind in kinds:
            os.makedirs(self._img_dir(kind), exist_ok=True)
        done = [0, 0]

        def fetch(job):
            ok = _download(job[0], job[1])
            done[0 if ok else 1] += 1
            if progress:
                progress(done[0] + done[1], len(todo))

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(fetch, todo))
        if done[1] == 0 and set(kinds) >= set(IMAGE_KINDS):
            with open(stamp, "w", encoding="utf-8") as f:
                f.write(self.version)
        return done[0], done[1]


def _download(path, url):
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        if not r.content.startswith(b"\x89PNG"):
            return False
        tmp = "%s.%d.part" % (path, os.getpid())
        with open(tmp, "wb") as f:
            f.write(r.content)
        os.replace(tmp, path)
        return True
    except (requests.RequestException, OSError):
        return False


def _write_gray_png(path, w, h, gray=0x33):
    """그림을 못 받았을 때 대신 보여 줄 회색 네모. Qt 없이도 만들 수 있게 손으로 쓴다."""
    def chunk(tag, body):
        return (struct.pack(">I", len(body)) + tag + body
                + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))
    rows = (b"\x00" + bytes([gray]) * w) * h
    data = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(data)
