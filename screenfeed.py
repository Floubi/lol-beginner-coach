"""오버레이에 화면 읽기를 붙이는 조각. 오버레이 폴더에 복사해서 쓴다.

왜 필요한가: 라이엇 공식 API(127.0.0.1:2999)는 **쿨다운을 하나도 주지 않는다**
(allgamedata 안에 "cooldown" 이라는 글자 자체가 없다). 위치도 안 준다
(`position` 은 좌표가 아니라 라인 이름이다). 그러니 내 스킬·소환사 주문 쿨다운과
화면 위 위치는 **화면을 읽는 수밖에 없다.**

규칙 하나: **이 조각이 죽어도 오버레이는 그대로 돌아가야 한다.** 화면을 못 읽으면
조용히 None 을 내고, 오버레이는 API 자료만으로 하던 대로 뜬다. 초보가 빈 창을 보는 일은 없어야 한다.

게임에 아무것도 보내지 않는다. 내 화면을 찍을 뿐이다(메모리 읽기·주입·입력 자동화 없음).
"""
import os
import threading
import time

import cdfilter

STALE_S = 3.0          # 이보다 오래된 읽기는 안 쓴다
RETRY_S = 5.0          # 맞춰 잡기에 실패하면 이만큼 쉬었다 다시
RECHECK_S = 10.0       # 게임 중 HUD 크기·해상도를 바꿀 수 있어 이만큼마다 다시 잰다
MINIMAP_HZ = 4.0       # 미니맵은 이 빠르기로만 읽는다(12-03 시험이 4Hz 기준, 한 장 약 28ms@720p)


class ScreenFeed:
    """배경에서 화면을 읽어 가장 최근 상태를 들고 있는다. 실패는 전부 조용히 삼킨다."""

    def __init__(self, fps=6.0, monitor=1, icon_cache=None, offline=False):
        self.fps = fps
        self.monitor = monitor
        self.icon_cache = icon_cache or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "cache", "minimap_icons")
        self.offline = offline
        self._mm = None             # hud.minimap_live.LiveMinimap, 명단이 오면 만든다
        self._mm_t = 0.0
        self.minimap_error = None
        self._lock = threading.Lock()
        self._state = None          # (시각, dict)
        self._thread = None
        self._stop = threading.Event()
        self.last_error = None
        self.available = False
        self.calib = None          # 맞춘 결과(곳곳 표시 층이 "맞춤 완료"를 잠깐 띄우는 데 씀)
        self._checked = 0.0
        self._raw = None           # 처음 잰 (배율, 세로 치우침) — 다시 잴 때 이것과 비교
        self._snap = {}            # hud.snap 이 실제 아이콘 테두리에 맞춘 앵커 {이름: [x,y,w,h]}, 맞춤마다 새로
        self.recorder = None        # minimaprec.MinimapRecorder, --record 일 때만
        self._cdf = cdfilter.CooldownFilter()   # 쿨다운 숫자를 시간으로 거름(확정 전 숨김·확정 뒤 매끄럽게)
        self._clock = None          # (게임 시각, 그때 monotonic) — 공식 API 에서 viewmodel 이 넣어 준다
        self._camps = None          # hud.camps.CampTracker, 게임 시각이 오면 만든다
        self._camps_gt = None
        self._camps_box = None

    # -- 바깥에서 쓰는 것 ----------------------------------------------------
    def start(self):
        if self._thread is not None:
            return self
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def set_roster(self, roster, my_team):
        """공식 API 명단 [(챔피언 id, 스킨 번호, 'ORDER'|'CHAOS')]과 내 팀.
        같은 명단이면 아무 일도 안 한다. 아이콘 받기는 배경에서. 실패해도 오버레이는 그대로."""
        try:
            if self._mm is None:
                from hud.minimap_live import IconSource, LiveMinimap
                self._mm = LiveMinimap(IconSource(self.icon_cache, self.offline))
            self._mm.set_roster(roster, my_team)
        except Exception as exc:
            self.minimap_error = "%s: %s" % (type(exc).__name__, exc)

    def set_clock(self, game_time):
        """공식 API 의 게임 시각(초). 캠프 처치 시각·리젠은 게임 시각으로 세야 해서 받는다(화면 시계 읽기보다 정확)."""
        if game_time is not None:
            self._clock = (float(game_time), time.monotonic())

    def _game_time(self, t):
        """monotonic t 를 게임 시각으로. API 가 끊긴 지 오래면(로딩·게임 끝) None."""
        c = self._clock
        if c is None or t - c[1] > STALE_S:
            return None
        return c[0] + (t - c[1])

    def snapshot(self):
        """최근 화면 상태 dict, 없거나 오래됐으면 None."""
        with self._lock:
            s = self._state
        if not s:
            return None
        t, data = s
        if time.monotonic() - t > STALE_S:
            return None
        out = dict(data)
        out["age_s"] = round(time.monotonic() - t, 2)
        return out

    # -- 안쪽 ---------------------------------------------------------------
    def _run(self):
        src = reader = None
        last_try = -RETRY_S
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                if reader is None and t0 - last_try >= RETRY_S:
                    last_try = t0
                    src, reader = self._make(src)
                if src is None or (reader is None and self._mm is None):
                    # 화면을 못 잡았거나, HUD 도 못 읽고 미니맵 명단도 없으면 찍을 까닭이 없다
                    time.sleep(0.3)
                    continue
                frame = src.grab()
                if reader is not None and t0 - self._checked >= RECHECK_S:
                    self._checked = t0
                    if self._moved(reader, frame):
                        reader = None              # 다음 바퀴에 처음부터 다시 맞춤
                        last_try = -RETRY_S
                        continue
                    self._resnap(reader, frame)
                self._push(reader, frame, t0)
            except Exception as exc:          # 화면 읽기가 오버레이를 죽이면 안 된다
                self.last_error = "%s: %s" % (type(exc).__name__, exc)
                self.available = False
                src = reader = None
            time.sleep(max(0.0, 1.0 / self.fps - (time.monotonic() - t0)))

    def _make(self, src=None):
        from hud.calibrate import Calib, measure_frame
        from hud.layout import REF_H
        from hud.live import ScreenSource
        from hud.reader import HudReader

        if src is None:
            src = ScreenSource(self.monitor)
        frame = src.grab()
        m = measure_frame(frame)
        if m is None:
            self.last_error = "HUD를 못 찾음 (게임 화면이 아니거나 해상도·HUD 크기가 예상 밖)"
            self.available = False
            return src, None
        scale, dy = m
        self._raw = (scale, dy)
        cal = Calib(scale=scale, dy=int(round(dy)),
                    hud_scale=scale / (frame.shape[0] / REF_H), frames_used=1)
        try:
            from hud.calibrate import refine_player
            dx, ddy = refine_player(frame, cal)
            cal.dx, cal.dy = dx, cal.dy + ddy
        except Exception:
            pass
        self.available = True
        self.last_error = None
        self._checked = time.monotonic()
        self.calib = {"hud_pct": int(round(cal.hud_scale * 100)), "w": int(frame.shape[1]),
                      "h": int(frame.shape[0]), "at": time.monotonic()}
        reader = HudReader(cal, frame.shape[1], frame.shape[0])
        self._snap = {}
        self._resnap(reader, frame)
        return src, reader

    def _resnap(self, reader, frame):
        """배치표 칸(스킬·주문·아이템)을 실제 아이콘 테두리에 맞춘다(hud.snap). 이번에 못 찾은 조각은
        지난번 맞춘 값(없으면 배치표)을 그대로 둔다. 실패해도 배치표로 돌아갈 뿐이다."""
        try:
            from hud.layout import anchors
            from hud.snap import snap
            base = anchors(reader.lay)
            got, _, _ = snap(frame, base)
            self._snap.update({k: v for k, v in got.items() if v != base[k]})
        except Exception:
            pass

    def _moved(self, reader, frame):
        """처음 맞춘 뒤 해상도나 HUD 크기가 바뀌었나. 체력바를 못 찾는 순간(상점·죽음 화면)은 바뀐 걸로 안 본다."""
        from hud.calibrate import measure_frame
        if (frame.shape[1], frame.shape[0]) != (reader.lay.w, reader.lay.h):
            return True
        m = measure_frame(frame)
        if m is None:
            return False
        scale, dy = self._raw
        return abs(m[0] - scale) / scale > 0.03 or abs(m[1] - dy) > 4

    def _push(self, reader, frame, t):
        data = {"hud_ok": False}
        if reader is not None:
            st = reader.read(frame, t)
            data = {
                "clock": st.clock,
                "hp_ratio": st.hp_ratio,
                "mp_ratio": st.mp_ratio,
                "level": st.level,
                "gold": st.gold,
                "cs": st.cs,
                "abilities": st.abilities,
                "spells": st.spells,
                "items_filled": sum(1 for x in st.items if x),
                "hud_ok": bool(st.ok),
            }
            self._cdf.apply(data, t)
            self._add_anchors(data, reader, frame)
        self._push_minimap(data, frame, t)
        if reader is None:
            with self._lock:
                self._state = (t, data)
            return
        try:
            from hud.champions import champion_bars, default_exclude
            ex = default_exclude(reader.lay, frame.shape)
            data["enemy_bars"] = [
                {"x": round(b.cx), "y": round(b.y), "w": round(b.w)}
                for b in champion_bars(frame, "red", exclude=ex)
            ]
        except Exception:
            data["enemy_bars"] = []
        with self._lock:
            self._state = (t, data)

    def _add_anchors(self, data, reader, frame):
        """곳곳 표시 층이 붙을 HUD 자리(찍은 화면 픽셀). HUD 크기 설정을 따라가도록 맞춘 배치에서 잰다.
        미니맵은 사람이 크기를 따로 바꾸므로, 테두리를 직접 찾은 상자가 있으면 그걸 쓴다."""
        from hud.layout import anchors
        data["frame_size"] = [int(frame.shape[1]), int(frame.shape[0])]
        data["anchors"] = anchors(reader.lay)
        data["anchors"].update({k: list(v) for k, v in self._snap.items()})
        data["calib"] = dict(self.calib) if self.calib else None
        box = getattr(self._mm, "box", None)
        if box is not None:
            data["anchors"]["minimap"] = [int(v) for v in box]

    def _push_minimap(self, data, frame, t):
        """미니맵 적 위치. 명단이 아직 없거나 실패하면 그냥 뺀다. 지난 결과는 다음 읽기까지 그대로 쓴다."""
        mm = self._mm
        if mm is None:
            return
        try:
            rec = self.recorder
            k = rec.due(t) if rec is not None else None
            fresh = False
            if k is not None or t - self._mm_t >= 1.0 / MINIMAP_HZ:
                self._mm_t = t
                res = mm.read(frame, t)
                fresh = res is not None
                if k is not None and res is not None and mm.box is not None:
                    rec.save(k, frame, t, mm.box, {
                        str(n): (None if v is None else [round(v.x, 4), round(v.y, 4), round(v.score, 3), v.how])
                        for n, v in res.items()})
            if mm.box is not None:
                data["minimap_enemies"] = mm.enemies(t)
                self._push_camps(data, mm, t, fresh)
            self.minimap_error = None
        except Exception as exc:
            self.minimap_error = "%s: %s" % (type(exc).__name__, exc)

    def _push_camps(self, data, mm, t, fresh):
        """정글 캠프 리젠 타이머(hud.camps). 미니맵 읽기와 같은 줄인 그림을 쓴다. 게임 시각이 없으면 뺀다."""
        gt = self._game_time(t)
        if gt is None:
            return
        if self._camps is None or gt < self._camps_gt - 5:
            from hud.camps import CampTracker     # 게임 시각이 거꾸로 가면 새 판: 지난 판 타이머를 버린다
            self._camps = CampTracker()
            self._camps_box = None
        self._camps_gt = gt
        if mm.box is not None:
            self._camps.rebox(self._camps_box, mm.box)   # 미니맵 상자를 다시 잡아 몇 px 바뀌어도 캠프 자리는 그대로
            self._camps_box = tuple(mm.box)
        if fresh:
            self._camps.update(mm.last_mm, gt)
        data["camps"] = self._camps.marks(gt)
