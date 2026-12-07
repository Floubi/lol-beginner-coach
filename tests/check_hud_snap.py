"""HUD 칸 자동 맞춤(hud/snap.py) 시험. CI 에서 돈다(cv2·numpy 필요).

자료: tests/data/hudsnap/
  *.png               실제 게임 화면의 아래 HUD 부분만 자른 것(원본 좌표는 cases_pipeline.json 의 offset)
  cases_pipeline.json 장면마다 원본 크기·자른 자리·보정 파이프라인(measure_frame + refine_player)이 낸 앵커
  labels.json         눈으로 확대해 붙인 실제 테두리(바깥 끝 픽셀 포함, .5 는 반쯤 걸친 픽셀)
합격선:
  1) 고친 테두리마다 정답과 2px 안(1080p 기준, 해상도에 비례: 720p 1.33px, 1440p 2.67px)
  2) 어느 조각도 배치표 상자보다 정답에서 멀어지면 안 됨(테두리 하나라도)
  3) HUD 가 없는 화면(검정·잡음)에서는 아무것도 안 옮김
  4) 짐작을 일부러 흔들어도(±25% 이내) 정답으로 모이거나 그대로
  5) 1080p 한 장 맞춤 시간(정보만, CI 기계 속도가 달라 합격선 아님)
쓰기: python tests/check_hud_snap.py [-v]
"""
import json
import os
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from hud.snap import snap  # noqa: E402

D = os.path.join(HERE, "tests", "data", "hudsnap")
VERBOSE = "-v" in sys.argv
fails = []


def check(name, ok, why=""):
    if not ok or VERBOSE:
        print(("PASS " if ok else "FAIL ") + name + (("  " + why) if why else ""))
    if not ok:
        fails.append(name)


def truth_boxes(lab):
    """라벨 -> {앵커 이름: (x0, y0, x1, y1)} (끝 픽셀 포함)."""
    out = {}
    a = lab["abilities"]
    for k, (x0, x1) in a["x"].items():
        out["ability_" + k] = (x0, a["y"][0], x1, a["y"][1])
    s = lab["spells"]
    for k, (x0, x1) in s["x"].items():
        out["spell_" + k] = (x0, s["y"][0], x1, s["y"][1])
    it = lab.get("items")
    if it:
        cols, rows = it["cols"], it["rows"]
        pitch = (cols[2][0] - cols[0][0]) / 2.0
        # items 앵커 = 3열 격자 + 4열째(간격으로 늘린 자리)까지, 2행
        out["items"] = (cols[0][0], rows[0][0], cols[2][1] + pitch, rows[1][1])
    return out


def edges(b):
    x, y, w, h = b
    return (x, y, x + w - 1, y + h - 1)


def load(name, meta):
    m = meta[name]
    W, H = m["frame_size"]
    ox, oy = m["offset"]
    crop = cv2.imread(os.path.join(D, name + ".png"))
    frame = np.zeros((H, W, 3), np.uint8)
    frame[oy:oy + crop.shape[0], ox:ox + crop.shape[1]] = crop
    return frame


def main():
    meta = json.load(open(os.path.join(D, "cases_pipeline.json"), encoding="utf-8"))
    labels = json.load(open(os.path.join(D, "labels.json"), encoding="utf-8"))
    rows = []
    n_edges = 0
    for name in labels:
        m = meta[name]
        frame = load(name, meta)
        H = m["frame_size"][1]
        k = H / 1080.0
        tol = 2.0 * k
        lay = m["anchors"]
        got, conf, _ = snap(frame, lay)
        truth = truth_boxes(labels[name])
        worst_b = worst_a = 0.0
        for piece, t in truth.items():
            eb = [abs(a - b) for a, b in zip(edges(lay[piece]), t)]
            ea = [abs(a - b) for a, b in zip(edges(got[piece]), t)]
            moved = got[piece] != lay[piece]
            worst_b, worst_a = max(worst_b, max(eb) / k), max(worst_a, max(ea) / k)
            rows.append((name, piece, max(eb) / k, max(ea) / k, moved, conf.get(piece)))
            if moved:
                n_edges += 4
                check("%s %s 2px 안" % (name, piece), max(ea) <= tol + 1e-6,
                      "전 %s -> 후 %s (정답 %s, 확신 %s)" % (lay[piece], got[piece], t, conf.get(piece)))
                for i, side in enumerate("왼위오아"):
                    check("%s %s %s 안 나빠짐" % (name, piece, side), ea[i] <= max(eb[i], tol) + 1e-6,
                          "전 %.1f 후 %.1f" % (eb[i], ea[i]))
            else:
                check("%s %s 그대로(못 찾음)" % (name, piece), True, "확신 %s, 전 오차 %.1f" % (conf.get(piece), max(eb)))
        print("%-12s 1080p 환산 가장 큰 오차: 배치표 %.1fpx -> 맞춤 %.1fpx" % (name, worst_b, worst_a))

    # 3) HUD 없는 화면: 검정, 잡음
    name = "kfx120"
    lay = meta[name]["anchors"]
    W, H = meta[name]["frame_size"]
    rng = np.random.default_rng(7)
    for what, fr in (("검정", np.zeros((H, W, 3), np.uint8)),
                     ("잡음", rng.integers(0, 255, (H, W, 3), dtype=np.uint8)),
                     ("흐린 잡음", cv2.GaussianBlur(rng.integers(0, 255, (H, W, 3), dtype=np.uint8), (0, 0), 3))):
        got, conf, _ = snap(fr, lay)
        moved = [p for p in lay if got[p] != lay[p]]
        check("HUD 없는 화면(%s)에서 안 옮김" % what, not moved, "옮긴 것 %s" % moved)

    # 4) 짐작 흔들기: 스킬·주문 앵커를 칸 크기의 ±25% 안에서 옮겨도 정답 근처로 오거나 그대로
    shake_ok = shake_n = 0
    for name in ("bg1080", "kfx120", "p6b3000", "lf58", "bg720"):
        frame = load(name, meta)
        base = meta[name]["anchors"]
        k = meta[name]["frame_size"][1] / 1080.0
        truth = truth_boxes(labels[name])
        for trial in range(6):
            r = np.random.default_rng(100 + trial)
            ddx = int(round(r.uniform(-0.25, 0.25) * base["ability_q"][2]))
            ddy = int(round(r.uniform(-0.25, 0.25) * base["ability_q"][3]))
            lay = {p: ([v[0] + ddx, v[1] + ddy, v[2], v[3]] if p.startswith(("ability", "spell")) else list(v))
                   for p, v in base.items()}
            got, conf, _ = snap(frame, lay)
            for p in [q for q in truth if q.startswith(("ability", "spell"))]:
                shake_n += 1
                eb = max(abs(a - b) for a, b in zip(edges(lay[p]), truth[p]))
                ea = max(abs(a - b) for a, b in zip(edges(got[p]), truth[p]))
                ok = ea <= 2.0 * k + 1e-6 or (got[p] == lay[p]) or ea <= eb
                shake_ok += ok
                if not ok:
                    check("흔들기 %s %s (%+d,%+d)" % (name, p, ddx, ddy), False, "전 %.1f 후 %.1f" % (eb, ea))
    check("흔들기 %d/%d" % (shake_ok, shake_n), shake_ok == shake_n)

    # 5) 시간(1080p)
    frame = load("kfx120", meta)
    lay = meta["kfx120"]["anchors"]
    snap(frame, lay)
    ts = []
    for _ in range(15):
        t0 = time.perf_counter()
        snap(frame, lay)
        ts.append((time.perf_counter() - t0) * 1000)
    print("시간: 1080p 한 장 맞춤 중앙값 %.1fms (가장 느린 %.1fms)" % (np.median(ts), max(ts)))

    print("\n%-12s %-10s %8s %8s %5s %5s" % ("장면", "조각", "전(px)", "후(px)", "옮김", "확신"))
    for r in rows:
        print("%-12s %-10s %8.1f %8.1f %5s %5s" % r)
    moved = sum(1 for r in rows if r[4])
    print("\n조각 %d개 중 %d개 고침, 고친 테두리 %d개 검사" % (len(rows), moved, n_edges))
    if fails:
        print("\nFAIL %d건" % len(fails))
        sys.exit(1)
    print("\n모두 통과")


if __name__ == "__main__":
    main()
