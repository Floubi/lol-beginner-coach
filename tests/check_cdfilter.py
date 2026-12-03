"""쿨다운 시간 거르기(cdfilter)와 소환사 주문 세 자리 읽기 시험. CI 에서 돈다.

1) 가짜 읽기 순서로 거르기 규칙을 하나씩 본다.
2) 실제 영상에서 자른 플래시 칸 4장(정답 153·139·133·123): 앞의 '1'을 잘라 두 자리로 읽으면 안 된다.
   (12-03 전에는 53·37·27 로 읽혀 100초씩 틀렸다.)
쓰기: python tests/check_cdfilter.py
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import cdfilter  # noqa: E402

fails = []


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        fails.append(name)


def feed(seq, f=None, key="spells", slot="f"):
    """seq: [(시각, 읽은 남은 초 또는 None, ready)] -> [(시각, 띄울 값)]"""
    f = f or cdfilter.CooldownFilter()
    return [(t, f.update(key, slot, {"cd": cd, "ready": rd}, t)["cd"]) for t, cd, rd in seq]


def countdown(t0, end, t1, step=0.2):
    out, t = [], t0
    while t < t1:
        out.append((round(t, 2), float(math.ceil(end - t - 1e-9)), False))   # 게임은 올림해서 보여 준다
        t += step
    return out


# 1. 정상 쿨: 처음 1초 남짓은 숨기고, 그 뒤엔 끝나는 시각에서 매끄럽게 센다
seq = countdown(0.0, 60.0, 5.0)
out = feed(seq)
first = next((t for t, v in out if v is not None), None)
check("정상 쿨은 2초 안에 확정", first is not None and first <= 2.0)
check("확정 뒤 값은 끝나는 시각과 1초 안", all(abs((t + v) - 60.0) <= 1.0 for t, v in out if v is not None))

# 2. 숫자를 한동안 못 읽어도 계속 센다
seq2 = seq + [(round(5.0 + i * 0.2, 2), None, False) for i in range(20)]
out = feed(seq2)
check("못 읽는 동안에도 셈", out[-1][1] is not None and abs(out[-1][0] + out[-1][1] - 60.0) <= 1.0)

# 3. 멈춘 값('1'이 계속)은 확정하지 않는다
out = feed([(round(i * 0.2, 2), 1.0, False) for i in range(30)])
check("멈춘 값은 숨김", all(v is None for _, v in out))

# 4. 확정 뒤 한두 번 튄 오판(64 사이의 68)은 무시
seq4 = countdown(0.0, 70.0, 4.0) + [(4.0, 70.0, False), (4.2, 70.0, False)] + countdown(4.4, 70.0, 6.0)
out = feed(seq4)
check("튄 오판 무시", all(abs((t + v) - 70.0) <= 1.0 for t, v in out if v is not None and t >= 3.0))

# 5. 있을 수 없는 값(517초)은 버린다
out = feed([(round(i * 0.2, 2), 517.0 - int(i * 0.2), False) for i in range(20)])
check("주문 쿨 7분 넘으면 버림", all(v is None for _, v in out))

# 6. 다시 쓰면(새 끝나는 시각이 거듭 맞으면) 그쪽으로 바꾼다
seq6 = countdown(0.0, 10.0, 3.0) + countdown(3.0, 3.0 + 12.0, 7.0)
out = feed(seq6, key="abilities", slot="q")
check("다시 쓴 쿨로 바뀜", out[-1][1] is not None and abs(out[-1][0] + out[-1][1] - 15.0) <= 1.0)

# 7. 남은 시간이 있어도 '됨'이 1.2초 넘게 이어지면(쿨 초기화) 지운다
seq7 = countdown(0.0, 30.0, 3.0) + [(round(3.0 + i * 0.2, 2), None, True) for i in range(8)]
out = feed(seq7)
check("됨이 이어지면 지움", out[-1][1] is None)

# 7b. 숫자가 그림과 붙어 잠깐(0.6초) '됨'으로 읽혀도 확정된 쿨은 그대로 센다(12-03 R 108초가 됨으로 바뀌던 일)
seq7b = countdown(0.0, 30.0, 3.0) + [(round(3.0 + i * 0.2, 2), None, True) for i in range(4)] + countdown(3.8, 30.0, 5.0)
out = feed(seq7b)
check("짧은 됨은 무시", all(v is not None and abs(t + v - 30.0) <= 1.0 for t, v in out if 3.0 <= t < 3.8))

# 8. 끝나면 사라진다
out = feed(countdown(0.0, 3.0, 2.6) + [(round(2.6 + i * 0.2, 2), None, False) for i in range(8)])
check("끝나면 사라짐", out[-1][1] is None)

# 9. 실제 플래시 칸: 세 자리 앞의 '1'
try:
    import cv2
    from hud import cooldown
    reads = []
    for truth in (153, 139, 133, 123):
        im = cv2.imread(os.path.join(HERE, "tests", "data", "flash_%d.png" % truth))
        reads.append((truth, cooldown.read_slot(im, spell=True).cd))
    print("   플래시 칸 (정답, 읽음):", reads)
    got = [r for _, r in reads if r is not None]
    check("세 자리 플래시를 두 자리로 안 읽음", all(r >= 100 for r in got))
    check("플래시 4장 중 3장 이상 읽음, 각각 10초 안", len(got) >= 3 and all(
        abs(r - tr) <= 10 for tr, r in reads if r is not None))
    # 10. 스킬 칸: 숫자가 위 마나 소모량·밝은 그림과 붙어도 '됨'이 아니어야 한다(12-03 전엔 7·11 이 보이는데 됨).
    #     진짜 준비된 칸은 그대로 됨.
    ab = {}
    for name in ("w7", "w11", "ready_q", "ready_q2"):
        im = cv2.imread(os.path.join(HERE, "tests", "data", "ability_%s.png" % name))
        ab[name] = cooldown.read_slot(im)
    print("   스킬 칸:", {k: (v.ready, v.cd) for k, v in ab.items()})
    check("붙은 숫자 7·11 을 읽음", ab["w7"].cd == 7.0 and ab["w11"].cd == 11.0)
    check("준비된 칸은 됨", ab["ready_q"].ready and ab["ready_q2"].ready)
except ImportError as exc:
    check("cv2 필요: %s" % exc, False)

print("PASS" if not fails else "FAIL %d" % len(fails))
sys.exit(1 if fails else 0)
