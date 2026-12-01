import json
import os
import re

import requests

BASE = "https://ddragon.leagueoflegends.com"
FILES = ("champion", "item", "runesReforged")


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

    def item_components(self, item_id):
        it = self.items.get(str(item_id))
        return [int(x) for x in (it.get("from") or [])] if it else []

    def spell_name(self, spell_id):
        return self.spell_names.get(int(spell_id), "스펠 %s" % spell_id)

    def rune_name(self, rune_id):
        return self.rune_names.get(rune_id, "룬 %s" % rune_id)
