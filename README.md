# LoL Beginner Coach

A desktop coaching overlay for new League of Legends players, in Korean.

Most League tools assume you already know the game. This one assumes you do
not. It is built for a player who cannot yet name most champions, does not
know what the items do, and has no idea which runes to take — and who needs
that information *while the game is happening*, not in a post-game report.

**Status: early. Working, but incomplete.** See [Roadmap](#roadmap).

---

## What it shows

**In champion select**
- A rune page for the champion you locked in, with every name in Korean
- An item build order, with what each item is actually for, in one line
- One line per enemy pick: what that champion can do to you

**In game**
- The next item to buy, its cost, and whether you can afford it right now
- Short warnings about each enemy champion on the other team
- Dragon and Baron respawn timers

When League is not running, it says so in plain Korean instead of failing.

---

## How it gets its data

| Source | Used for |
|---|---|
| [Live Client Data API](https://developer.riotgames.com/docs/lol#game-client-api) (`127.0.0.1:2999`) | In-game state: gold, items, champions, events |
| League Client API (LCU, via local lockfile) | Champion select state |
| [Data Dragon](https://developer.riotgames.com/docs/lol#data-dragon) | Champion, item and rune names and costs, in `ko_KR` |

All three are official Riot endpoints. Static data is cached locally and
refetched only when the game version changes.

---

## What this does **not** do

This matters, so it is stated explicitly:

- **No game memory reading.** Nothing attaches to or inspects the League process.
- **No DLL injection, no renderer hooking.** The overlay is an ordinary
  always-on-top window owned by a separate process. It is not drawn inside
  the game.
- **No input automation.** The tool never sends a keystroke, click, or any
  other input to the game. It cannot buy items for you and will not be
  changed to.
- **No modification of the game client.** Nothing in the League install
  directory is written to.

It is a read-only informational display. Because it is a separate window, it
requires the game to run in borderless or windowed mode; it will not draw over
exclusive fullscreen.

---

## Running it

Requires Windows (the Live Client and LCU APIs are local to the game client)
and Python 3.10+.

```
pip install -r requirements.txt
python main.py
```

Logic can be exercised without the game running, on any platform:

```
python main.py --mock --dump     # render all panels from the sample fixtures
python main.py --dump            # no League running: show the waiting state
```

`F8` toggles whether the overlay accepts mouse input, so it can be moved and
then made click-through again.

---

## Layout

```
main.py              entry point and poll loop
liveclient.py        port 2999 Live Client Data API
champselect.py       LCU lockfile auth and champion select
ddragon.py           Data Dragon fetch and cache
buildlogic.py        build order progress, objective timers
ui.py                overlay window
builds/              one JSON per champion: runes, item order, matchup notes
champion_threats.json  one line per champion, what they do to you
fixtures/            sample API payloads for --mock
```

### Adding a champion

Copy any file in `builds/` and edit it. Item IDs are Data Dragon item IDs.
Champions with no file fall back to `builds/_default.json`, which shows
generic advice rather than failing.

---

## Roadmap

- [ ] **Builds from real match data.** The build and rune files are currently
      hand-written and are the weakest part of the project — they are not
      derived from any dataset and go stale every patch. Replacing them with
      statistics computed from MATCH-V5 data, filtered by rank, is the next
      significant piece of work.
- [ ] Patch tracking, so recommendations are regenerated when the game version
      changes rather than drifting.
- [ ] Team composition awareness in champion select.
- [ ] Jungle clear routes and lane-specific play direction.

---

## Licence

MIT. See [LICENSE](LICENSE).

---

LoL Beginner Coach is not endorsed by Riot Games and does not reflect the
views or opinions of Riot Games or anyone officially involved in producing or
managing Riot Games properties. Riot Games and all associated properties are
trademarks or registered trademarks of Riot Games, Inc.
