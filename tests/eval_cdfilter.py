"""쿨다운 시간 거르기(cdfilter) 효과 재기. 서버 전용(lol-hud 의 영상 판독 기록이 필요).

정답 대신 '주변 읽기의 지지'로 잰다. 어떤 순간 화면에 띄운 값 v 의 끝나는 시각 t+v 가
1~4초 떨어진 원래 판독 읽기 2개 이상과 1초 안으로 맞으면 '맞음', 하나도 안 맞고 반대 읽기가 2개 이상이면 '틀림'.
같은 기준으로 그대로 띄우기(지금)와 거른 뒤를 견준다. 깜빡임 = 띄움/숨김이 바뀌거나 1.5초 넘게 튄 횟수.

쓰기: python tests/eval_cdfilter.py [lol-hud out/run_*.jsonl ...]
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, "/home/ubuntu/lol-hud-20261128/tools")

import cdfilter  # noqa: E402
from check_cooldowns import speed  # noqa: E402

TOL = 1.0


def judge(t, v, raws):
    e = t + v
    sup = con = 0
    for t2, cd2 in raws:
        if cd2 is None or not (1.0 <= abs(t2 - t) <= 4.0):
            continue
        if abs((t2 + cd2) - e) <= TOL:
            sup += 1
        elif t < t2 < e - 0.5:
            con += 1          # 띄운 값대로면 아직 돌고 있을 뒤 순간에 다른 끝나는 시각을 읽음
    if sup >= 2:
        return "ok"
    if sup == 0 and con >= 2:
        return "bad"
    return "unk"


def run(path):
    rows = [json.loads(l) for l in open(path)]
    rows = [r for r in rows[1:] if "abilities" in r]
    rate = speed(rows)
    filt = cdfilter.CooldownFilter()
    res = {}
    seq = {}
    for r in rows:
        t = r["t"] * rate
        for key in ("abilities", "spells"):
            for n, d in r[key].items():
                f = filt.update(key, n, d, t)
                seq.setdefault((key, n), []).append((t, d.get("cd"), f["cd"]))
    for mode in ("raw", "filtered"):
        c = {"shown": 0, "ok": 0, "bad": 0, "unk": 0, "flicker": 0}
        for slot, s in seq.items():
            raws = [(t, a) for t, a, _ in s]
            prev = None
            for t, a, b in s:
                v = a if mode == "raw" else b
                if (v is None) != (prev is None) or (v is not None and prev is not None and abs((prev - v)) > 1.5):
                    c["flicker"] += 1
                prev = v
                if v is None or v <= 0:
                    continue
                c["shown"] += 1
                c[judge(t, v, raws)] += 1
        res[mode] = c
    return os.path.basename(path), rate, res


def main():
    paths = sys.argv[1:] or sorted(glob.glob("/home/ubuntu/lol-hud-20261128/out/run_*.jsonl"))
    tot = {"raw": {}, "filtered": {}}
    for p in paths:
        name, rate, res = run(p)
        print("%s (속도 %.2g)" % (name, rate))
        for mode, c in res.items():
            judged = c["ok"] + c["bad"]
            print("  %-8s 띄움 %4d  맞음 %4d  틀림 %3d  모름 %3d  틀림률 %5.1f%%  깜빡임 %d" % (
                mode, c["shown"], c["ok"], c["bad"], c["unk"], 100.0 * c["bad"] / judged if judged else 0, c["flicker"]))
            for k, v in c.items():
                tot[mode][k] = tot[mode].get(k, 0) + v
    print("합계")
    for mode, c in tot.items():
        judged = c["ok"] + c["bad"]
        print("  %-8s 띄움 %4d  맞음 %4d  틀림 %3d  모름 %3d  틀림률 %5.1f%%  깜빡임 %d" % (
            mode, c["shown"], c["ok"], c["bad"], c["unk"], 100.0 * c["bad"] / judged if judged else 0, c["flicker"]))
    return tot


if __name__ == "__main__":
    main()
