"""Write rune pages, item sets, and spells to the League Client via the LCU API."""
from __future__ import annotations

import logging
import os

import requests
import urllib3

from constants import PAGE_PREFIX, POSITION_KO

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

log = logging.getLogger(__name__)

DEFAULT_LOCKFILE = r"C:\Riot Games\League of Legends\lockfile"

SHARD_MAP = {
    "적응형": 5008, "적응형 능력치": 5008,
    "공격 속도": 5005, "스킬 가속": 5007,
    "체력": 5001, "체력 증가": 5001, "체력(크기)": 5011, "체력 성장": 5011,
    "방어력": 5002, "마법 저항력": 5003, "이동 속도": 5010,
}


class LcuWriter:
    def __init__(self, port: str, password: str, protocol: str = "https"):
        if not port.isdigit():
            raise ValueError("올바른 포트 번호가 아닙니다: %s" % port)
        self._base = "%s://127.0.0.1:%s" % (protocol, port)
        self._auth = ("riot", password)
        self._http = requests.Session()
        self._http.trust_env = False
        self._summoner_cache = None

    @classmethod
    def from_lockfile(cls, path: str = None) -> LcuWriter | None:
        path = path or os.environ.get("LCU_LOCKFILE") or DEFAULT_LOCKFILE
        try:
            with open(path, encoding="utf-8") as f:
                parts = f.read().strip().split(":")
            if len(parts) < 5:
                return None
            port = parts[2]
            if not port.isdigit():
                return None
            return cls(port=port, password=parts[3], protocol=parts[4])
        except OSError:
            return None

    # -- HTTP helpers --

    def _get(self, endpoint):
        try:
            r = self._http.get(
                self._base + endpoint, auth=self._auth, verify=False, timeout=3,
            )
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return None

    def _post(self, endpoint, body):
        try:
            r = self._http.post(
                self._base + endpoint, json=body, auth=self._auth, verify=False, timeout=3,
            )
            return r.status_code in (200, 201, 204), r
        except Exception:
            return False, None

    def _put(self, endpoint, body):
        try:
            r = self._http.put(
                self._base + endpoint, json=body, auth=self._auth, verify=False, timeout=3,
            )
            return r.status_code in (200, 201, 204), r
        except Exception:
            return False, None

    def _patch(self, endpoint, body):
        try:
            r = self._http.patch(
                self._base + endpoint, json=body, auth=self._auth, verify=False, timeout=3,
            )
            return r.status_code in (200, 201, 204), r
        except Exception:
            return False, None

    def _delete(self, endpoint):
        try:
            r = self._http.delete(
                self._base + endpoint, auth=self._auth, verify=False, timeout=3,
            )
            return r.status_code in (200, 204)
        except Exception:
            return False

    # -- Public API --

    def summoner_id(self) -> int | None:
        if self._summoner_cache is not None:
            return self._summoner_cache
        data = self._get("/lol-summoner/v1/current-summoner")
        if data and "summonerId" in data:
            self._summoner_cache = data["summonerId"]
            return self._summoner_cache
        return None

    def apply_runes(self, build: dict, champion_name: str, position: str = None) -> bool:
        runes = _pick_runes(build, position)
        if not runes:
            return False
        perk_ids = _build_perk_ids(runes)
        if not perk_ids or len(perk_ids) != 9:
            log.warning("룬 ID 조립 실패: %d개 (9개 필요)", len(perk_ids) if perk_ids else 0)
            return False
        if not self._ensure_page_slot():
            return False
        page_name = "%s %s" % (PAGE_PREFIX, champion_name)
        body = {
            "name": page_name,
            "primaryStyleId": runes["primary_tree"],
            "subStyleId": runes["secondary_tree"],
            "selectedPerkIds": perk_ids,
            "current": True,
        }
        ok, resp = self._post("/lol-perks/v1/pages", body)
        if ok:
            # Set as current page (from lol.ps perk.ts)
            try:
                created = resp.json() if resp else None
                if created and "id" in created:
                    self._put("/lol-perks/v1/currentpage/%d" % created["id"], {})
            except Exception:
                pass
        else:
            log.warning("룬 페이지 생성 실패: %s",
                        resp.text if resp is not None else "연결 오류")
        return ok

    def apply_item_set(self, build: dict, champion_key: int, champion_name: str) -> bool:
        items = build.get("items")
        if not items:
            return False
        sid = self.summoner_id()
        if sid is None:
            return False
        blocks = _build_item_blocks(items)
        item_set = {
            "title": "%s %s" % (PAGE_PREFIX, champion_name),
            "type": "custom",
            "map": "any",
            "mode": "any",
            "priority": False,
            "sortrank": 0,
            "startedFrom": "blank",
            "associatedChampions": [champion_key],
            "associatedMaps": [11],
            "blocks": blocks,
        }
        url = "/lol-item-sets/v1/item-sets/%d/sets" % sid
        current = self._get(url)
        if current is None:
            log.warning("아이템 세트 조회 실패 — 덮어쓰기 방지를 위해 건너뜀")
            return False
        kept = [s for s in current.get("itemSets") or []
                if not (s.get("title") or "").startswith(PAGE_PREFIX)]
        current["itemSets"] = kept + [item_set]
        ok, resp = self._put(url, current)
        if not ok:
            log.warning("아이템 세트 적용 실패: %s",
                        resp.text if resp is not None else "연결 오류")
        return ok

    def apply_spells(self, spell_ids: list[int]) -> bool:
        """Set summoner spells during champ select (from lol.ps spell.ts).
        spell_ids = [spell1Id, spell2Id]."""
        if not spell_ids or len(spell_ids) < 2:
            return False
        body = {"spell1Id": spell_ids[0], "spell2Id": spell_ids[1]}
        ok, _ = self._patch("/lol-champ-select/v1/session/my-selection", body)
        return ok

    # -- Internal --

    def _ensure_page_slot(self) -> bool:
        """Delete our pages first. If still at limit, warn and return False.
        Never delete user-created pages."""
        pages = self._get("/lol-perks/v1/pages")
        if pages is None:
            return False
        our_ids = []
        user_editable_count = 0
        for page in pages:
            if not page.get("isEditable", False):
                continue
            name = page.get("name", "")
            if name.startswith(PAGE_PREFIX):
                our_ids.append(page["id"])
            else:
                user_editable_count += 1
        for pid in our_ids:
            self._delete("/lol-perks/v1/pages/%d" % pid)
        inv = self._get("/lol-perks/v1/inventory")
        if inv is None:
            return True
        max_pages = inv.get("ownedPageCount", 25)
        # Count only editable pages (preset pages don't count toward limit)
        remaining_editable = user_editable_count
        if remaining_editable >= max_pages:
            log.warning("룬 페이지가 꽉 차 있음 (%d/%d) — 사용자 페이지를 지우지 않음",
                        remaining_editable, max_pages)
            return False
        return True


def _pick_runes(build: dict, position: str = None) -> dict | None:
    per = build.get("runes_by_position") or {}
    ko = POSITION_KO.get((position or "").upper())
    if ko and ko in per:
        runes = per[ko].get("runes")
        if runes:
            return runes
    return build.get("runes")


def _resolve_shard(name: str) -> int | None:
    return SHARD_MAP.get(name)


def _build_perk_ids(runes: dict) -> list[int] | None:
    keystone = runes.get("keystone")
    primary_picks = runes.get("primary_picks") or []
    secondary_picks = runes.get("secondary_picks") or []
    if not keystone or len(primary_picks) != 3 or len(secondary_picks) != 2:
        return None
    ids = [keystone] + list(primary_picks) + list(secondary_picks)
    shard_ids = runes.get("shard_ids")
    if shard_ids and len(shard_ids) == 3:
        ids += list(shard_ids)
    else:
        shards = runes.get("shards") or []
        for s in shards:
            resolved = _resolve_shard(s)
            if resolved is None:
                log.warning("모르는 능력치 조각: %s", s)
                return None
            ids.append(resolved)
        if len(shards) != 3:
            return None
    return ids


def _build_item_blocks(items: list[dict]) -> list[dict]:
    all_items = [{"id": str(entry["id"]), "count": 1} for entry in items]
    return [{
        "type": "추천 순서 (코치)",
        "hideIfSummonerSpell": "",
        "showIfSummonerSpell": "",
        "items": all_items,
    }]
