"""스킬 순서·지금 찍을 스킬·자리별 아이템 확인 (Qt 없이)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import buildlogic as B  # noqa: E402

build = {"champion_id": "Ahri",
         "items": [{"id": 1}], "items_by_position": {"서폿": [{"id": 2}]},
         "skill_order": {"enough": True, "max": {"keys": ["Q", "W", "E"]}, "first3": {"keys": ["Q", "E", "W"]}}}
fails = []


def eq(name, got, want):
    if got != want:
        fails.append("%s: %r != %r" % (name, got, want))


r = lambda q, w, e, rr: {"Q": q, "W": w, "E": e, "R": rr}        # noqa: E731
eq("1렙 첫 점", B.next_skill(build, 1, r(0, 0, 0, 0)), "Q")
eq("2렙 둘째", B.next_skill(build, 2, r(1, 0, 0, 0)), "E")
eq("3렙 셋째", B.next_skill(build, 3, r(1, 0, 1, 0)), "W")
eq("4렙 Q", B.next_skill(build, 4, r(1, 1, 1, 0)), "Q")
eq("다 찍음", B.next_skill(build, 4, r(2, 1, 1, 0)), None)
eq("6렙 R", B.next_skill(build, 6, r(3, 1, 1, 0)), "R")
eq("5렙 Q 3랭크까지", B.next_skill(build, 5, r(2, 1, 1, 0)), "Q")
eq("7렙 Q 4랭크 가능", B.next_skill(build, 7, r(3, 1, 1, 1)), "Q")
eq("Q 막히면 W", B.next_skill(build, 8, r(4, 1, 1, 1)), "W")     # 8렙은 Q 4랭크까지
eq("11렙 R2", B.next_skill(build, 11, r(5, 3, 1, 1)), "R")
eq("1~3렙 순서인데 2렙에 Q 두 번 막힘", B.next_skill(dict(build, skill_order={
    "enough": True, "max": {"keys": ["Q", "W", "E"]}, "first3": {"keys": ["Q", "Q", "E"]}}), 2, r(1, 0, 0, 0)), "W")
eq("표본 부족", B.next_skill(dict(build, skill_order={"enough": False}), 1, r(0, 0, 0, 0)), None)
eq("제이스 안 냄", B.next_skill(dict(build, champion_id="Jayce"), 1, r(0, 0, 0, 0)), None)
eq("우디르 줄 안 냄", B.skill_order_line(dict(build, champion_id="Udyr")), None)
eq("줄", B.skill_order_line(build), "스킬: Q > W > E 먼저 올림 (1~3레벨 Q → E → W)")
eq("서폿 아이템", B.for_position(build, "UTILITY")["items"], [{"id": 2}])
eq("미드 아이템(자리 자료 없음)", B.for_position(build, "MIDDLE")["items"], [{"id": 1}])
eq("자리 모름", B.for_position(build, "")["items"], [{"id": 1}])
eq("원본 안 바뀜", build["items"], [{"id": 1}])
b2 = dict(build, skill_order_by_position={"미드": {"enough": True, "max": {"keys": ["E", "Q", "W"]}, "first3": {"keys": ["E", "Q", "W"]}}})
eq("미드 스킬(자리 아이템 없어도)", B.for_position(b2, "MIDDLE")["skill_order"]["max"]["keys"], ["E", "Q", "W"])
eq("미드 아이템은 그대로", B.for_position(b2, "MIDDLE")["items"], [{"id": 1}])
print("\n".join(fails) or "PASS")
sys.exit(1 if fails else 0)
