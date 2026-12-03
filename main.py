from __future__ import annotations

import argparse
import os
import sys

import buildlogic
import champselect
import ddragon
import liveclient

HERE = os.path.dirname(os.path.abspath(__file__))


def parse_args():
    p = argparse.ArgumentParser(description="롤 초보용 실시간 오버레이")
    p.add_argument("--mock", action="store_true", help="fixtures/ 샘플 JSON으로 돌림")
    p.add_argument("--dump", action="store_true", help="창을 띄우지 않고 패널 글자만 찍음")
    p.add_argument("--no-screen", action="store_true",
                   help="화면 읽기를 끄고 공식 API 자료만 씀")
    p.add_argument("--no-auto-rune", action="store_true",
                   help="챔피언 골랐을 때 룬 자동 적용을 끔")
    return p.parse_args()


def make_sources(mock):
    fixtures = os.path.join(HERE, "fixtures")
    if mock:
        return (
            liveclient.LiveClient(os.path.join(fixtures, "ingame_allgamedata.json")),
            champselect.ChampSelect(fixtures),
        )
    return liveclient.LiveClient(), champselect.ChampSelect()


def _try_import_lcuwrite():
    try:
        import lcuwrite
        return lcuwrite
    except ImportError:
        return None


def _try_init_screen_ocr(dd):
    """Initialize champ-select screen OCR pipeline if dependencies exist."""
    try:
        from champselect_screen import ChampSelectScreen, ChampionMatcher, ScreenCapture
        from paddleocr_rec import PaddleRecognizer
        model_dir = os.path.join(HERE, "models")
        if not os.path.isdir(model_dir):
            return None
        ocr = PaddleRecognizer(model_dir)
        names = [c["name"] for c in dd.champions.values() if c.get("name")]
        if not names:
            return None
        matcher = ChampionMatcher(names)
        capture = ScreenCapture()
        return ChampSelectScreen(ocr, matcher, capture)
    except Exception:
        return None


class RuneApplier:
    """확정 픽이 바뀌면 룬·아이템 세트·스펠을 LCU에 자동 적용한다."""

    MAX_TRIES = 3
    FLASH_ID = 4

    def __init__(self, dd, builds, lcuwrite_mod):
        self.dd = dd
        self.builds = builds
        self.lcuwrite = lcuwrite_mod
        self._done_key = None
        self._last_apply_key = None
        self._tries = 0

    def reset(self):
        self._done_key = None
        self._last_apply_key = None
        self._tries = 0

    def on_session(self, session, cs_lock=None, queue_id=None):
        if session is None or self.lcuwrite is None:
            return
        if queue_id == 450:
            return
        my_key = champselect.my_locked_champion_key(session)
        if not my_key:
            return
        position = champselect.my_position(session)
        apply_key = (my_key, position)
        # Reset tries when champion or position changes
        if apply_key != self._last_apply_key:
            self._tries = 0
            self._last_apply_key = apply_key
        if apply_key == self._done_key or self._tries >= self.MAX_TRIES:
            return
        my_id = self.dd.champion_id_from_key(my_key)
        if not my_id:
            return
        build = buildlogic.for_position(buildlogic.build_for(self.builds, my_id), position)
        name = self.dd.champion_name(my_id)
        if cs_lock:
            writer = self.lcuwrite.LcuWriter(
                cs_lock["port"], cs_lock["password"],
                cs_lock.get("protocol", "https"))
        else:
            writer = self.lcuwrite.LcuWriter.from_lockfile()
        if not writer:
            self._tries += 1
            return
        ok = writer.apply_runes(build, name, position)
        try:
            writer.apply_item_set(build, my_key, name)
        except Exception:
            pass
        try:
            _runes, spells = buildlogic.runes_for_position(build, position)
            if spells:
                self._apply_spells_safe(writer, session, spells)
        except Exception:
            pass
        if ok:
            self._done_key = apply_key
            self._tries = 0
        else:
            self._tries += 1

    def _apply_spells_safe(self, writer, session, build_spells):
        """Apply spells but preserve user's Flash D/F slot preference."""
        current = self._current_spells(session)
        build_set = set(build_spells)
        if current:
            current_set = set(current)
            # User already has both spells (maybe swapped) — don't touch
            if current_set == build_set:
                return
            # Preserve user's Flash slot if Flash is in both current and build
            if self.FLASH_ID in current_set and self.FLASH_ID in build_set:
                flash_slot = current.index(self.FLASH_ID)
                other_spell = [s for s in build_spells if s != self.FLASH_ID]
                if other_spell:
                    ordered = [0, 0]
                    ordered[flash_slot] = self.FLASH_ID
                    ordered[1 - flash_slot] = other_spell[0]
                    writer.apply_spells(ordered)
                    return
        writer.apply_spells(list(build_spells))

    @staticmethod
    def _current_spells(session):
        """Read current spell selection from champ select session."""
        cell = session.get("localPlayerCellId")
        for member in session.get("myTeam") or []:
            if member.get("cellId") == cell:
                s1 = member.get("spell1Id")
                s2 = member.get("spell2Id")
                if s1 and s2:
                    return [s1, s2]
        return None


def dump(dd, builds, threats, live, cs, mock):
    print("데이터 드래곤 버전: %s" % dd.version)
    if not mock:
        state, lines = buildlogic.resolve_panel(dd, builds, threats, live, cs)
        print("\n=== 지금 상태: %s ===" % state)
        print("\n".join(lines))
        return 0
    session = cs.session()
    print("\n=== 챔피언 선택 ===")
    print("\n".join(buildlogic.champ_select_panel(dd, builds, threats, session)))
    print("\n=== 게임 중 ===")
    print("\n".join(buildlogic.ingame_panel(dd, builds, threats, live.fetch())))
    print("\n=== 클라이언트 없음 ===")
    print("\n".join(buildlogic.offline_panel()))
    return 0


def main():
    args = parse_args()
    try:
        dd = ddragon.DataDragon(os.path.join(HERE, "cache"), offline=args.mock)
    except ddragon.DataDragonError as exc:
        print(exc)
        return 1
    builds = buildlogic.load_builds(os.path.join(HERE, "builds"))
    threats = buildlogic.load_threats(os.path.join(HERE, "champion_threats.json"))
    live, cs = make_sources(args.mock)

    if args.dump:
        return dump(dd, builds, threats, live, cs, args.mock)

    rune_applier = None
    if not args.mock and not args.no_auto_rune:
        lcuwrite_mod = _try_import_lcuwrite()
        if lcuwrite_mod:
            rune_applier = RuneApplier(dd, builds, lcuwrite_mod)

    feed = None
    if not args.mock and not args.no_screen:
        try:
            import screenfeed
            feed = screenfeed.ScreenFeed(
                icon_cache=os.path.join(HERE, "cache", "minimap_icons")).start()
        except Exception as exc:
            print("화면 읽기를 못 켬(공식 API 자료만 씀): %s" % exc)

    try:
        import ui
    except ImportError:
        print("PyQt5가 없음. `pip install -r requirements.txt` 하거나 --dump로 확인할 것.")
        return 1

    prev_state = [None]

    def resolve():
        state, lines = buildlogic.resolve_panel(dd, builds, threats, live, cs, feed)
        if state == "champselect" and rune_applier:
            try:
                rune_applier.on_session(cs.session(), cs_lock=cs.lock,
                                        queue_id=cs.queue_id())
            except Exception:
                pass
        elif rune_applier and prev_state[0] == "champselect" and state in ("ingame", "lobby"):
            rune_applier.reset()
        prev_state[0] = state
        return state, lines

    return ui.run(resolve, os.path.join(HERE, "config.json"))


if __name__ == "__main__":
    sys.exit(main())
