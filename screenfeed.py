"""오버레이에 화면 읽기를 붙이는 조각. 오버레이 폴더에 복사해서 쓴다.

왜 필요한가: 라이엇 공식 API(127.0.0.1:2999)는 **쿨다운을 하나도 주지 않는다**
(allgamedata 안에 "cooldown" 이라는 글자 자체가 없다). 위치도 안 준다
(`position` 은 좌표가 아니라 라인 이름이다). 그러니 내 스킬·소환사 주문 쿨다운과
화면 위 위치는 **화면을 읽는 수밖에 없다.**

규칙 하나: **이 조각이 죽어도 오버레이는 그대로 돌아가야 한다.** 화면을 못 읽으면
조용히 None 을 내고, 오버레이는 API 자료만으로 하던 대로 뜬다. 초보가 빈 창을 보는 일은 없어야 한다.

게임에 아무것도 보내지 않는다. 내 화면을 찍을 뿐이다(메모리 읽기·주입·입력 자동화 없음).
"""
import threading
import time

STALE_S = 3.0          # 이보다 오래된 읽기는 안 쓴다
RETRY_S = 5.0          # 맞춰 잡기에 실패하면 이만큼 쉬었다 다시


class ScreenFeed:
    """배경에서 화면을 읽어 가장 최근 상태를 들고 있는다. 실패는 전부 조용히 삼킨다."""

    def __init__(self, fps=6.0, monitor=1):
        self.fps = fps
        self.monitor = monitor
        self._lock = threading.Lock()
        self._state = None          # (시각, dict)
        self._thread = None
        self._stop = threading.Event()
        self.last_error = None
        self.available = False

    # -- 바깥에서 쓰는 것 ----------------------------------------------------
    def start(self):
        if self._thread is not None:
            return self
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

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
        last_try = 0.0
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                if reader is None:
                    if t0 - last_try < RETRY_S:
                        time.sleep(0.3)
                        continue
                    last_try = t0
                    src, reader = self._make()
                if reader is not None:
                    frame = src.grab()
                    self._push(reader, frame, t0)
            except Exception as exc:          # 화면 읽기가 오버레이를 죽이면 안 된다
                self.last_error = "%s: %s" % (type(exc).__name__, exc)
                self.available = False
                src = reader = None
            time.sleep(max(0.0, 1.0 / self.fps - (time.monotonic() - t0)))

    def _make(self):
        from hud.calibrate import Calib, measure_frame
        from hud.layout import REF_H
        from hud.live import ScreenSource
        from hud.reader import HudReader

        src = ScreenSource(self.monitor)
        frame = src.grab()
        m = measure_frame(frame)
        if m is None:
            self.last_error = "HUD를 못 찾음 (게임 화면이 아니거나 해상도·HUD 크기가 예상 밖)"
            self.available = False
            return src, None
        scale, dy = m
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
        return src, HudReader(cal, frame.shape[1], frame.shape[0])

    def _push(self, reader, frame, t):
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
