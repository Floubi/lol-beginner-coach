import json
import os

import requests
import urllib3

DEFAULT_LOCKFILE = r"C:\Riot Games\League of Legends\lockfile"

# The LCU listens on 127.0.0.1 with a self-signed Riot certificate, same situation as
# the live client API: verification cannot succeed and there is no remote peer.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def lockfile_path():
    return os.environ.get("LCU_LOCKFILE") or DEFAULT_LOCKFILE


def read_lockfile(path):
    with open(path, encoding="utf-8") as f:
        parts = f.read().strip().split(":")
    if len(parts) < 5:
        raise ValueError("lockfile 형식이 이상함: %s" % path)
    return {"port": parts[2], "password": parts[3], "protocol": parts[4]}


class ChampSelect:
    def __init__(self, mock_dir=None):
        self.mock_dir = mock_dir
        self.http = requests.Session()
        self.lock = None

    def _mock(self, name):
        with open(os.path.join(self.mock_dir, name), encoding="utf-8") as f:
            return json.load(f)

    def _ensure_lock(self):
        path = lockfile_path()
        if not os.path.exists(path):
            self.lock = None
            return False
        try:
            self.lock = read_lockfile(path)
        except (OSError, ValueError):
            self.lock = None
            return False
        return True

    def _get(self, endpoint):
        if not self._ensure_lock():
            return None
        url = "%s://127.0.0.1:%s%s" % (self.lock["protocol"], self.lock["port"], endpoint)
        try:
            r = self.http.get(
                url, auth=("riot", self.lock["password"]), verify=False, timeout=3
            )
        except requests.RequestException:
            return None
        if r.status_code != 200:
            return None
        try:
            return r.json()
        except ValueError:
            return None

    def phase(self):
        if self.mock_dir:
            return self._mock("champselect_phase.json")
        return self._get("/lol-gameflow/v1/gameflow-phase")

    def session(self):
        if self.mock_dir:
            return self._mock("champselect_session.json")
        return self._get("/lol-champ-select/v1/session")


def my_champion_key(session):
    cell = session.get("localPlayerCellId")
    for member in session.get("myTeam") or []:
        if member.get("cellId") == cell and member.get("championId"):
            return member["championId"]
    for group in session.get("actions") or []:
        for action in group:
            if (
                action.get("actorCellId") == cell
                and action.get("type") == "pick"
                and action.get("championId")
            ):
                return action["championId"]
    return None


def enemy_champion_keys(session):
    keys = []
    for member in session.get("theirTeam") or []:
        if member.get("championId"):
            keys.append(member["championId"])
    # In blind pick theirTeam stays at championId 0 until the game starts, but completed
    # enemy pick actions are visible in draft, so take both sources.
    for group in session.get("actions") or []:
        for action in group:
            if (
                action.get("type") == "pick"
                and action.get("completed")
                and not action.get("isAllyAction", True)
                and action.get("championId")
            ):
                keys.append(action["championId"])
    out = []
    for key in keys:
        if key not in out:
            out.append(key)
    return out

def my_position(session):
    """내가 배정받은 라인. 솔로랭크는 채워져 있고, 일반·사용자 게임은 비어 있다."""
    cell = session.get("localPlayerCellId")
    for member in session.get("myTeam") or []:
        if member.get("cellId") == cell:
            return (member.get("assignedPosition") or "").upper() or None
    return None
