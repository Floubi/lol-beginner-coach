import json

import requests
import urllib3

ALL_GAME_DATA = "https://127.0.0.1:2999/liveclientdata/allgamedata"

# The live client signs this endpoint with Riot's own self-signed certificate, which is
# in no trust store, so verification can only ever fail. The socket is bound to
# 127.0.0.1, so there is no remote peer that could be impersonated.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class LiveClient:
    def __init__(self, mock_path=None):
        self.mock_path = mock_path
        self.session = requests.Session()
        self.session.trust_env = False

    def fetch(self):
        if self.mock_path:
            with open(self.mock_path, encoding="utf-8") as f:
                return json.load(f)
        try:
            r = self.session.get(ALL_GAME_DATA, verify=False, timeout=2)
        except requests.RequestException:
            return None
        if r.status_code != 200:
            return None
        try:
            data = r.json()
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        return data


def active_player_name(data):
    active = data.get("activePlayer") or {}
    return active.get("riotId") or active.get("summonerName")


def me(data):
    name = active_player_name(data)
    for player in data.get("allPlayers") or []:
        if name and name in (player.get("riotId"), player.get("summonerName")):
            return player
    return None


def enemies(data, my_team):
    out = []
    for player in data.get("allPlayers") or []:
        if player.get("team") and player["team"] != my_team:
            out.append(player)
    return out


def owned_item_ids(player):
    return [int(item["itemID"]) for item in (player.get("items") or []) if item.get("itemID")]


def my_level(data):
    return int((data.get("activePlayer") or {}).get("level") or 0)


def ability_ranks(data):
    """{'Q':1,'W':0,'E':1,'R':0} 공식 API activePlayer.abilities 의 abilityLevel"""
    ab = (data.get("activePlayer") or {}).get("abilities") or {}
    return {k: int((ab.get(k) or {}).get("abilityLevel") or 0) for k in "QWER"}


def current_gold(data):
    return int((data.get("activePlayer") or {}).get("currentGold") or 0)


def game_time(data):
    return (data.get("gameData") or {}).get("gameTime")


def events(data):
    # 공식 형식은 {"Events": [...]} (라이엇 문서 liveclientdata_events.json). 예전 연습 자료는 "Event" 였다
    blob = data.get("events")
    if not isinstance(blob, dict):
        return None
    for key in ("Events", "Event"):
        if isinstance(blob.get(key), list):
            return blob[key]
    return None
