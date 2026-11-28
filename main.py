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
    return p.parse_args()


def make_sources(mock):
    fixtures = os.path.join(HERE, "fixtures")
    if mock:
        return (
            liveclient.LiveClient(os.path.join(fixtures, "ingame_allgamedata.json")),
            champselect.ChampSelect(fixtures),
        )
    return liveclient.LiveClient(), champselect.ChampSelect()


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

    feed = None
    if not args.mock and not args.no_screen:
        try:
            import screenfeed
            feed = screenfeed.ScreenFeed().start()
        except Exception as exc:          # 화면 읽기가 오버레이를 못 띄우게 하면 안 된다
            print("화면 읽기를 못 켬(공식 API 자료만 씀): %s" % exc)

    if args.dump:
        return dump(dd, builds, threats, live, cs, args.mock)

    try:
        import ui
    except ImportError:
        print("PyQt5가 없음. `pip install -r requirements.txt` 하거나 --dump로 확인할 것.")
        return 1

    def resolve():
        return buildlogic.resolve_panel(dd, builds, threats, live, cs, feed)

    return ui.run(resolve, os.path.join(HERE, "config.json"))


if __name__ == "__main__":
    sys.exit(main())
