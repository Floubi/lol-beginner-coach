from __future__ import annotations

import json
import os
import re
import subprocess
import time

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_PORT_RE = re.compile(r"--app-port=(\d+)")
_TOKEN_RE = re.compile(r"--remoting-auth-token=([\w-]+)")
_WMI_TIMEOUT = 20


def read_lockfile(path):
    with open(path, encoding="utf-8") as f:
        parts = f.read().strip().split(":")
    if len(parts) < 5:
        raise ValueError("lockfile 형식이 이상함: %s" % path)
    port = parts[2]
    if not port.isdigit():
        raise ValueError("lockfile 포트가 숫자가 아님: %s" % port)
    return {"port": port, "password": parts[3], "protocol": parts[4]}


def _candidate_lockfile_dirs():
    env = os.environ.get("LCU_LOCKFILE")
    if env:
        return [os.path.dirname(env)] if os.path.isfile(env) else []
    dirs = []
    program_data = os.environ.get("ProgramData", r"C:\ProgramData")
    riot_dir = os.path.join(program_data, "Riot Games")
    try:
        with open(os.path.join(riot_dir, "RiotClientInstalls.json"), encoding="utf-8") as f:
            assoc = json.load(f).get("associated_client") or {}
        dirs.extend(d for d in assoc if re.search(r"league of legends", d, re.I))
    except (OSError, json.JSONDecodeError, TypeError):
        pass
    try:
        yaml_path = os.path.join(
            riot_dir, "Metadata", "league_of_legends.live",
            "league_of_legends.live.product_settings.yaml")
        with open(yaml_path, encoding="utf-8") as f:
            m = re.search(r'^product_install_full_path:\s*"?([^"\r\n]+)"?\s*$', f.read(), re.M)
        if m:
            dirs.append(m.group(1).strip())
    except OSError:
        pass
    dirs.append(r"C:\Riot Games\League of Legends")
    seen = set()
    out = []
    for d in dirs:
        n = os.path.normpath(d)
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


_probe_session = requests.Session()
_probe_session.trust_env = False


def _probe_lcu(port, password, protocol="https"):
    try:
        r = _probe_session.get(
            "%s://127.0.0.1:%s/lol-gameflow/v1/gameflow-phase" % (protocol, port),
            auth=("riot", password), verify=False, timeout=3)
        if r.status_code != 200:
            return False
        return isinstance(r.json(), str)
    except Exception:
        return False


def _locate_via_process():
    if os.name != "nt":
        return None
    cmd = (
        "Get-CimInstance -Query \"SELECT * from Win32_Process "
        "WHERE name LIKE 'LeagueClientUx.exe'\" | Select-Object CommandLine | fl"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True, text=True, errors="replace",
            timeout=_WMI_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode != 0:
            return None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    flat = re.sub(r"\s", "", result.stdout)
    port_m = _PORT_RE.search(flat)
    token_m = _TOKEN_RE.search(flat)
    if not port_m or not token_m:
        return None
    return {"port": port_m.group(1), "password": token_m.group(1), "protocol": "https"}


def _locate_via_lockfile():
    for d in _candidate_lockfile_dirs():
        path = os.path.join(d, "lockfile")
        try:
            lock = read_lockfile(path)
        except (OSError, ValueError):
            continue
        if _probe_lcu(lock["port"], lock["password"], lock.get("protocol", "https")):
            return lock
    return None


def locate_lcu():
    return _locate_via_lockfile() or _locate_via_process()


class ChampSelect:
    _RELOCATE_COOLDOWN = 5.0

    def __init__(self, mock_dir=None):
        self.mock_dir = mock_dir
        self.http = requests.Session()
        self.http.trust_env = False
        self.lock = None
        self._next_locate = 0.0

    def _mock(self, name):
        with open(os.path.join(self.mock_dir, name), encoding="utf-8") as f:
            return json.load(f)

    def _get(self, endpoint):
        if self.lock is None:
            now = time.monotonic()
            if now < self._next_locate:
                return None
            self._next_locate = now + self._RELOCATE_COOLDOWN
            self.lock = locate_lcu()
            if self.lock is None:
                return None
        url = "%s://127.0.0.1:%s%s" % (
            self.lock.get("protocol", "https"), self.lock["port"], endpoint)
        try:
            r = self.http.get(
                url, auth=("riot", self.lock["password"]), verify=False, timeout=3)
        except requests.RequestException:
            self.lock = None
            return None
        if r.status_code in (401, 403):
            self.lock = None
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

    def queue_id(self):
        """현재 큐 ID. 420=솔로랭크, 450=칼바람, 400=일반 등."""
        if self.mock_dir:
            return 420
        data = self._get("/lol-gameflow/v1/session")
        if data and "gameData" in data:
            return data["gameData"].get("queue", {}).get("id")
        return None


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


def my_locked_champion_key(session):
    """확정된(completed) 픽만 반환한다. 호버 중인 챔피언은 무시.
    트레이드(챔피언 교환) 뒤에는 actions에 옛 챔피언이 남아 있고
    myTeam에 새 챔피언이 들어가므로 myTeam을 우선한다."""
    cell = session.get("localPlayerCellId")
    picks = [a for g in session.get("actions") or [] for a in g
             if a.get("actorCellId") == cell and a.get("type") == "pick"]
    if not picks:
        return my_champion_key(session)
    action_champ = None
    for a in picks:
        if a.get("completed") and a.get("championId"):
            action_champ = a["championId"]
            break
    if not action_champ:
        return None
    # After trade, myTeam has the new champion while actions still have the old
    for member in session.get("myTeam") or []:
        if member.get("cellId") == cell and member.get("championId"):
            team_champ = member["championId"]
            if team_champ != action_champ:
                return team_champ
    return action_champ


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
