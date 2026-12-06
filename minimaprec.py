"""미니맵 정답 기록기: 게임 중 매 분 정각(게임 시계)에 미니맵 조각을 저장한다. `--record` 일 때만 켜진다.

왜: 미니맵 판독기가 실제 게임에서 얼마나 맞는지 재려면 정답이 필요한데, 손으로 다는 건 비싸다.
라이엇 경기 타임라인(match-v5)은 **매 분 10명 전원의 위치**를 준다(안개 속 상대도). 그러니 매 분 정각의 미니맵
조각만 남겨 두면, 게임이 끝난 뒤 그 경기 타임라인으로 사람 손 없이 채점할 수 있다(자율주행의 '특권 선생' 방식).

남기는 것 (records/<시각>/):
  meta.json    경기 번호(gameId·지역, LCU), 10명 챔피언·스킨·팀, 내 팀(소환사 이름은 안 남김), 화면 크기
  m001.png ... 그 분의 미니맵 조각(약 170px, 장당 수십 KB)
  frames.jsonl 조각마다 추정 게임 시각·미니맵 자리·그때 판독 결과(10명)
  events.json  공식 API 사건의 이름·시각만(채점 때 시계 맞추기용, 이름 없음)
  wp.jsonl     매 분 이길 확률 특징(winprob, 팀 합계 차이뿐·이름 없음). 같은 경기 타임라인 특징과 맞나 볼 때 쓴다

게임에 아무것도 보내지 않는다. 내 화면을 찍고 공식 API(2999, LCU)를 읽을 뿐이다.
기록이 실패해도 오버레이는 그대로 돈다(전부 조용히 삼킴).
"""
import json
import os
import threading
import time

WINDOW_S = 3.0       # 정각을 지나 이 안이면 그 분으로 저장(늦게 잡힌 장 허용)
MAX_GAP_S = 5.0      # API 시계를 본 지 이보다 오래면 시각 추정을 안 믿는다


class MinimapRecorder:
    def __init__(self, root, item_cost=None):
        self.root = root
        self.item_cost = item_cost   # 있으면 매 분 winprob 특징도 남긴다
        self._wp_min = set()
        self.dir = None
        self._lock = threading.Lock()
        self._anchor = None          # (게임 시각, monotonic)
        self._roster_key = None
        self._done = set()           # 저장한 분
        self._game_id = None
        self._meta = None
        self._last_events_n = -1
        self.saved = 0
        self.last_error = None

    # -- 공식 API 쪽(배경 폴링 스레드) ----------------------------------------
    def note_api(self, data, mono, lcu=None):
        """allgamedata 한 번 받을 때마다. 시계 기준점·명단·사건을 갱신한다."""
        try:
            gt = (data.get("gameData") or {}).get("gameTime")
            if not isinstance(gt, (int, float)):
                return
            roster = [(p.get("rawChampionName") or p.get("championName"), p.get("championName"),
                       int(p.get("skinID") or 0), p.get("team"))
                      for p in data.get("allPlayers") or []]
            key = tuple(sorted((r[0] or "", r[3] or "") for r in roster))
            ap = data.get("activePlayer") or {}
            me = ap.get("riotId") or ap.get("summonerName")
            my_team = next((p.get("team") for p in data.get("allPlayers") or []
                            if me and me in (p.get("riotId"), p.get("summonerName"))), None)
            with self._lock:
                if key != self._roster_key or (self._anchor and gt + 30 < self._anchor[0]):
                    self._new_game(roster, key, my_team)
                self._anchor = (float(gt), mono)
            if self._game_id is None and lcu is not None:
                self._fetch_game_id(lcu)
            self._write_events(data)
            self._write_wp(data, gt)
        except Exception as exc:
            self.last_error = "%s: %s" % (type(exc).__name__, exc)

    def _new_game(self, roster, key, my_team):
        self._roster_key = key
        self._done = set()
        self._wp_min = set()
        self._game_id = None
        self._last_events_n = -1
        self.dir = os.path.join(self.root, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(self.dir, exist_ok=True)
        self._meta = {"version": 1, "game_id": None, "platform": None, "my_team": my_team,
                      "players": [{"champ_raw": r[0], "champ": r[1], "skin": r[2], "team": r[3]} for r in roster],
                      "screen": None}
        self._write_meta()

    def _fetch_game_id(self, lcu):
        s = lcu._get("/lol-gameflow/v1/session") or {}
        gid = (s.get("gameData") or {}).get("gameId")
        if not gid:
            return
        plat = lcu._get("/lol-platform-config/v1/namespaces/LoginDataPacket/platformId")
        with self._lock:
            self._game_id = gid
            if self._meta is not None:
                self._meta["game_id"] = gid
                self._meta["platform"] = plat if isinstance(plat, str) else None
                self._write_meta()

    def _write_meta(self):
        with open(os.path.join(self.dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(self._meta, f, ensure_ascii=False, indent=1)

    def _write_events(self, data):
        ev = (data.get("events") or {})
        ev = ev.get("Events") or ev.get("Event") or []
        if len(ev) == self._last_events_n or self.dir is None:
            return
        self._last_events_n = len(ev)
        slim = [{k: e.get(k) for k in ("EventName", "EventTime", "DragonType") if k in e} for e in ev]
        with open(os.path.join(self.dir, "events.json"), "w", encoding="utf-8") as f:
            json.dump(slim, f, ensure_ascii=False)

    def _write_wp(self, data, gt):
        if self.item_cost is None or self.dir is None:
            return
        m = int(gt // 60)
        if m < 2 or m in self._wp_min or gt - m * 60 > WINDOW_S:
            return
        import winprob
        f = winprob.features_from_live(data, self.item_cost)
        if f is None:
            return
        self._wp_min.add(m)
        with open(os.path.join(self.dir, "wp.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": round(gt, 2), "f": f}) + "\n")

    # -- 화면 쪽(ScreenFeed 스레드) -------------------------------------------
    def game_time(self, mono):
        with self._lock:
            a = self._anchor
        if a is None or mono - a[1] > MAX_GAP_S:
            return None
        return a[0] + (mono - a[1])

    def due(self, mono):
        """지금 장을 저장해야 하면 그 분 번호, 아니면 None. 미니맵을 읽기 전에 묻는다."""
        gt = self.game_time(mono)
        if gt is None or self.dir is None:
            return None
        k = int(gt // 60)
        if k < 1 or k in self._done or gt - k * 60 > WINDOW_S:
            return None
        return k

    def save(self, k, frame, mono, box, reads):
        """reads: {챔피언: (x, y, 점수, 'strong'|'tracked') 또는 None}"""
        try:
            import cv2
            x, y, w, h = box
            crop = frame[y:y + h, x:x + w]
            name = "m%03d.png" % k
            # 파일 이름은 영문: 윈도우 cv2.imwrite 는 한글 경로를 못 쓴다. 폴더는 records/ 숫자라 괜찮다.
            if not cv2.imwrite(os.path.join(self.dir, name), crop[:, :, :3]):
                raise OSError("imwrite 실패")
            row = {"minute": k, "game_time": round(self.game_time(mono), 2), "file": name,
                   "box": [int(v) for v in box], "reads": reads}
            with open(os.path.join(self.dir, "frames.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            with self._lock:
                self._done.add(k)
                if self._meta is not None and self._meta["screen"] is None:
                    self._meta["screen"] = [int(frame.shape[1]), int(frame.shape[0])]
                    self._write_meta()
            self.saved += 1
        except Exception as exc:
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
