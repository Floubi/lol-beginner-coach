"""미니맵 정답 기록(minimaprec.py 가 남긴 폴더)을 라이엇 경기 타임라인으로 채점한다. 서버나 개발 PC 에서 돈다.

정답: match-v5 타임라인의 매 분 participantFrames[*].position (10명 전원, 안개 속 상대도).
채점 규칙
- 좌표: 타임라인은 맵 단위(0~약 14900, y 가 위로), 미니맵은 한 변 1(y 가 아래로).
  u = ax*x + bx, v = ay*y + by 를 '확실히 본' 읽기들로 맞춘다(한 번 크게 벗어난 것 빼고 다시 맞춤).
  맞출 게 모자라면 PRIOR(아래)를 쓴다. 두 결과를 다 찍는다.
- 맞음: 읽은 자리와 정답 거리 < HIT(0.06, 12-03 손 라벨 시험과 같은 값).
- 아군은 미니맵에 늘 보이므로 '찾은 비율'을 잰다. 상대는 안개 때문에 못 보는 게 정상이라 '본다고 한 것 중 맞은 비율'만 잰다.
- 시계: 공식 API 사건 시각과 타임라인 CHAMPION_KILL 시각을 짝지어 차이(중앙값)를 구해 맞춘다.
- 직전 DEAD_S 초 안에 죽은 챔피언은 뺀다(부활 대기 중이면 미니맵에 없다).

쓰기: python mmgrade.py <기록 폴더> --timeline <경기.json>      ({match, timeline} 또는 timeline 만)
      python mmgrade.py <기록 폴더> --key ~/.config/riot-api/key   (meta 의 gameId 로 받아 옴, 키는 찍지 않음)
"""
import argparse
import json
import math
import os
import statistics
import sys

HIT = 0.06
DEAD_S = 50.0
MAP = 14870.0
PRIOR = (1 / MAP, 0.0, -1 / MAP, 1.0)      # (ax, bx, ay, by): 첫 실제 게임 뒤 맞춘 값으로 바꿀 것
REGION = {"KR": "asia", "JP1": "asia", "NA1": "americas", "BR1": "americas", "LA1": "americas", "LA2": "americas",
          "EUW1": "europe", "EUN1": "europe", "TR1": "europe", "RU": "europe", "OC1": "sea", "SG2": "sea",
          "TW2": "sea", "VN2": "sea"}


def norm(name):
    return (name or "").lower().replace(" ", "").replace("'", "").replace(".", "")


def load_record(d):
    meta = json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))
    frames = [json.loads(l) for l in open(os.path.join(d, "frames.jsonl"), encoding="utf-8") if l.strip()]
    ev_path = os.path.join(d, "events.json")
    events = json.load(open(ev_path, encoding="utf-8")) if os.path.exists(ev_path) else []
    return meta, frames, events


def fetch_match(meta, key_path):
    import urllib.request
    key = open(os.path.expanduser(key_path)).read().strip()
    plat = (meta.get("platform") or "KR").upper()
    mid = "%s_%s" % (plat, meta["game_id"])
    host = "https://%s.api.riotgames.com/lol/match/v5/matches/%s" % (REGION.get(plat, "asia"), mid)
    out = {}
    for part, url in (("match", host), ("timeline", host + "/timeline")):
        req = urllib.request.Request(url, headers={"X-Riot-Token": key})
        with urllib.request.urlopen(req, timeout=30) as r:
            out[part] = json.load(r)
    return out


def clock_offset(events, timeline):
    """타임라인 시각 - API 시각(초). 사건을 짝짓지 못하면 0."""
    api = sorted(e["EventTime"] for e in events if e.get("EventName") == "ChampionKill"
                 and isinstance(e.get("EventTime"), (int, float)))
    tl = sorted(e["timestamp"] / 1000.0 for f in timeline["info"]["frames"] for e in f["events"]
                if e.get("type") == "CHAMPION_KILL")
    if not api or not tl:
        return 0.0
    diffs = []
    for t in api:
        near = min(tl, key=lambda x: abs(x - t))
        if abs(near - t) < 10:
            diffs.append(near - t)
    return statistics.median(diffs) if diffs else 0.0


def truth_at(timeline, champ_of, minute):
    """그 분 프레임의 {챔피언: (x, y)}, 그 프레임 시각(초), 직전 DEAD_S 안에 죽은 챔피언 집합."""
    frames = timeline["info"]["frames"]
    if minute >= len(frames):
        return None, None, set()
    f = frames[minute]
    t = f["timestamp"] / 1000.0
    pos = {champ_of[int(pid)]: (pf["position"]["x"], pf["position"]["y"])
           for pid, pf in f["participantFrames"].items() if int(pid) in champ_of and "position" in pf}
    dead = {champ_of.get(e.get("victimId")) for fr in frames[max(0, minute - 1):minute + 1] for e in fr["events"]
            if e.get("type") == "CHAMPION_KILL" and t - DEAD_S <= e["timestamp"] / 1000.0 <= t}
    return pos, t, dead


def fit(pairs):
    """[(x, y, u, v)] -> (ax, bx, ay, by) 축마다 최소제곱, 큰 잔차 빼고 한 번 더."""
    def line(xs, us):
        n = len(xs)
        mx, mu = sum(xs) / n, sum(us) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        a = sum((x - mx) * (u - mu) for x, u in zip(xs, us)) / sxx if sxx else 0.0
        return a, mu - a * mx

    def solve(ps):
        ax, bx = line([p[0] for p in ps], [p[2] for p in ps])
        ay, by = line([p[1] for p in ps], [p[3] for p in ps])
        return ax, bx, ay, by

    if len(pairs) < 6:
        return None
    m = solve(pairs)
    keep = [p for p in pairs if math.hypot(m[0] * p[0] + m[1] - p[2], m[2] * p[1] + m[3] - p[3]) < 0.08]
    return solve(keep) if len(keep) >= 6 else m


def grade(meta, frames, events, match, mapping=None):
    info = match["match"]["info"] if "match" in match else None
    timeline = match["timeline"] if "timeline" in match else match
    if info:
        champ_of = {p["participantId"]: norm(p["championName"]) for p in info["participants"]}
        team_of = {norm(p["championName"]): ("ORDER" if p["teamId"] == 100 else "CHAOS") for p in info["participants"]}
    else:
        champ_of = {int(k): norm(v) for k, v in match["champ_of"].items()}
        team_of = {norm(k): v for k, v in match["team_of"].items()}
    my_team = meta.get("my_team")
    off = clock_offset(events, timeline)

    rows = []
    for fr in frames:
        pos, t, dead = truth_at(timeline, champ_of, fr["minute"])
        if pos is None:
            continue
        dt = (fr["game_time"] + off) - t
        reads = {norm(k): v for k, v in fr["reads"].items()}
        for c, (x, y) in pos.items():
            r = reads.get(c)
            rows.append({"minute": fr["minute"], "champ": c, "team": team_of.get(c), "x": x, "y": y,
                         "dead": c in dead, "dt": round(dt, 2),
                         "read": None if r is None else (r[0], r[1]), "strong": bool(r and r[3] == "strong")})
    strong = [(r["x"], r["y"], r["read"][0], r["read"][1]) for r in rows if r["strong"] and not r["dead"]]
    fitted = fit(strong)
    results = {"offset_s": round(off, 2), "mapping": fitted, "n_rows": len(rows)}
    for label, m in (("fitted", fitted), ("prior", mapping or PRIOR)):
        if m is None:
            continue
        ax, bx, ay, by = m
        ally = {"n": 0, "found": 0, "wrong": 0}
        enemy = {"said": 0, "right": 0}
        detail = []
        for r in rows:
            if r["dead"]:
                continue
            u, v = ax * r["x"] + bx, ay * r["y"] + by
            d = None if r["read"] is None else math.hypot(r["read"][0] - u, r["read"][1] - v)
            ok = d is not None and d < HIT
            if my_team is None or r["team"] == my_team:
                ally["n"] += 1
                ally["found"] += ok
                ally["wrong"] += d is not None and not ok
            if my_team is None or r["team"] != my_team:
                if d is not None:
                    enemy["said"] += 1
                    enemy["right"] += ok
            detail.append(dict(r, u=round(u, 3), v=round(v, 3), dist=None if d is None else round(d, 3)))
        results[label] = {"ally": ally, "enemy": enemy, "detail": detail}
    return results


def summary(res):
    lines = ["시계 차이(타임라인-API) %.2f초, 채점 줄 %d" % (res["offset_s"], res["n_rows"])]
    if res["mapping"]:
        lines.append("맞춘 좌표: u=%.7f*x%+.3f  v=%.7f*y%+.3f" % tuple(res["mapping"]))
    for label in ("fitted", "prior"):
        if label not in res:
            continue
        a, e = res[label]["ally"], res[label]["enemy"]
        lines.append("[%s] 아군 찾음 %d/%d(엉뚱 %d) · 상대 본다고 한 것 중 맞음 %d/%d" % (
            "맞춘 좌표" if label == "fitted" else "기본 좌표", a["found"], a["n"], a["wrong"], e["right"], e["said"]))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("record")
    ap.add_argument("--timeline", help="{match, timeline} 또는 timeline json 파일")
    ap.add_argument("--key", help="Riot API 키 파일(meta 의 gameId 로 받아 옴)")
    ap.add_argument("--out", help="자세한 결과 json")
    a = ap.parse_args()
    meta, frames, events = load_record(a.record)
    if a.timeline:
        match = json.load(open(a.timeline, encoding="utf-8"))
    elif a.key and meta.get("game_id"):
        match = fetch_match(meta, a.key)
    else:
        sys.exit("--timeline 이나 --key 가 필요함(meta 에 gameId 가 없으면 --timeline)")
    res = grade(meta, frames, events, match)
    print(summary(res))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
