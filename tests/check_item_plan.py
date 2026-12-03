"""'다음에 살 것'을 그때그때 고르는 규칙(buildlogic.plan_items)을 가짜 아이템 자료로 확인한다.

실제 builds/_itemplan.json 에 기대지 않는다(자료가 바뀌어도 규칙 시험은 그대로).
쓰기: python tests/check_item_plan.py
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import buildlogic  # noqa: E402

# id: (이름, 값, 부품, 태그)
ITEMS = {
    1056: ("도란의 반지", 400, [], ["Lane"]),
    1055: ("도란의 검", 450, [], ["Lane"]),
    2003: ("체력 물약", 50, [], ["Consumable", "Lane"]),
    1058: ("큰 지팡이", 1250, [], []),
    2420: ("팔목 보호대", 500, [], []),
    3157: ("존야", 3250, [1058, 2420], []),
    1001: ("장화", 300, [], ["Boots"]),
    3020: ("마법사의 신발", 1100, [1001], ["Boots"]),
    3111: ("헤르메스", 1250, [1001], ["Boots"]),
    3047: ("판금", 1200, [1001], ["Boots"]),
    600: ("F", 3000, [], []),
    700: ("G", 3000, [], []),
    3916: ("망각의 구", 800, [], []),
    100: ("코어A", 3000, [], []),
    200: ("코어B", 3000, [], []),
    300: ("코어C", 3000, [], []),
    400: ("코어D", 3000, [], []),
    500: ("치감템", 3000, [3916], []),
    600: ("B대신", 3000, [], []),
}


class DD:
    def item_name(self, i):
        return ITEMS[int(i)][0]

    def item_cost(self, i):
        return ITEMS[int(i)][1]

    def item_components(self, i):
        return ITEMS.get(int(i), ("", 0, [], []))[2]

    def item_into(self, i):
        return [k for k, v in ITEMS.items() if int(i) in v[2]]

    def item_tags(self, i):
        return ITEMS.get(int(i), ("", 0, [], []))[3]

    def champion_name(self, c):
        return {"Soraka": "소라카", "Veigar": "베이가"}.get(c, c)


BUILD = {"provenance": "official",
         "items": [{"id": 1056, "note": "시작"}, {"id": 100, "note": "a"}, {"id": 3020, "note": "신발"},
                   {"id": 200, "note": "b"}, {"id": 300, "note": "c"}, {"id": 400, "note": "d"}]}


def target(kind, enemy, items=None, pick=None, group_items=None, boots=False):
    t = {"kind": kind, "label": "x", "intercept": -3.0, "avg_enemy": 0.0,
         "me": {"ahri|MIDDLE": 0.0}, "enemy": enemy}
    if kind == "item":
        t.update(items=items, boots=boots)
    else:
        t.update(pick=pick, group_items=group_items)
    return t


PLAN = {
    "paths": {"ahri": {"미드": [[[100, 300, 200], 20], [[100, 200, 300], 8], [[200, 100], 6],
                              [[100, 300, 400, 200], 3]]}},
    "situational": {"rule": {"min_prob": 0.4, "min_gain": 0.15}, "targets": {
        "3111": target("item", {"veigar": 4.0}, items=[3111], boots=True),
        "묶음:antiheal": target("group", {"soraka": 4.0}, pick={"ahri|MIDDLE": 500},
                               group_items=[3916, 500]),
    }},
    "exclusive": [[500, 300]],
    "notes": {"500": "치유 줄임"},
}


def ids(owned, t=600, enemies=(), build=BUILD, plan=PLAN, count=3):
    r = buildlogic.plan_items(DD(), build, owned, t, enemies, "Ahri", "MIDDLE", plan, count)
    return [e["id"] for e in r], r


def main():
    # 1) 시작: 2분 전엔 시작 아이템, 그 뒤 코어A, 신발(빌드에서 코어 1개 뒤)
    got, _ = ids([], t=10)
    assert got == [1056, 100, 3020], got
    # 2) 시작 아이템을 팔았어도 2분이 지나면 다시 안 뜬다
    got, _ = ids([], t=900)
    assert got == [100, 3020, 300], got
    # 3) 산 것은 빠지고, 코어A 다음은 고수 경로(A→C 20경기 > A→B 8경기)를 따른다
    got, r = ids([100, 3020])
    assert got == [300, 200, 400], got
    assert r[0]["source"] == "path", r[0]
    # 4) 경로 밖으로 샀으면(B 먼저) 'B를 가진 경기'로 줄여 찾는다: B 다음 A(6경기)
    got, _ = ids([200, 3020])
    assert got[0] == 100, got
    # 5) 다른 2단계 신발을 샀으면 신발은 더 안 권한다
    got, _ = ids([100, 3047])
    assert 3020 not in got and 3111 not in got, got
    # 6) 상대에 베이가: 신발이 헤르메스로 바뀌고 이유가 붙는다
    got, r = ids([100], enemies=["Veigar"])
    assert 3111 in got and 3020 not in got, got
    why = next(e["why"] for e in r if e["id"] == 3111)
    assert "베이가" in why and "%" in why, why
    # 7) 상대에 소라카: 치감템을 다음 코어로 넣고, 같이 안 사는 코어C는 뺀다
    got, r = ids([100, 3020], enemies=["Soraka"])
    assert got[0] == 500 and 300 not in got, got
    assert r[0]["source"] == "situational" and "소라카" in r[0]["why"], r[0]
    # 8) 치유 감소 부품(망각의 구)을 이미 샀으면 대응한 것으로 보고 안 넣는다
    got, _ = ids([100, 3020, 3916], enemies=["Soraka"])
    assert 500 not in got, got
    # 9) 손으로 다듬은 빌드(provenance 없음)는 경로 대신 그 순서(A→신발→B)
    curated = dict(BUILD, provenance=None)
    got, _ = ids([100], build=curated)
    assert got == [3020, 200, 300], got
    # 10) 경로 자료가 없으면 빌드 순서
    got, _ = ids([100, 3020], plan={})
    assert got == [200, 300, 400], got
    # 11) 다 샀으면 빈 목록
    got, _ = ids([100, 200, 300, 400, 3020], plan={})
    assert got == [], got
    # 11b) 늦은 판: 경로·빌드 목록이 떨어져도 경로에 나온 남은 코어를 많이 산 순서로 채운다
    late = dict(PLAN, paths={"ahri": {"미드": PLAN["paths"]["ahri"]["미드"] + [[[600, 700], 9], [[700], 4]]}})
    got, _ = ids([100, 200, 300, 400, 3020], plan=late)
    assert got[:2] == [700, 600], got
    # 12) 다른 시작 아이템(도란의 검)을 샀으면 2분 전이어도 도란의 반지를 또 권하지 않는다. 물약만 샀으면 권한다
    got, _ = ids([1055], t=40)
    assert 1056 not in got, got
    got, _ = ids([2003], t=40)
    assert got[0] == 1056, got
    # 13) 남은 값은 가진 부품을 뺀다: 존야 3250 - 큰 지팡이 1250 - 팔목 보호대 500 = 1500
    left, part = buildlogic.purchase_status(DD(), 3157, [1058, 2420, 100], 600)
    assert (left, part) == (1500, None), (left, part)
    # 14) 돈이 모자라면 지금 살 수 있는 가장 비싼 부품: 1300골드면 큰 지팡이(1250)
    left, part = buildlogic.purchase_status(DD(), 3157, [], 1300)
    assert left == 3250 and part == (1058, 1250), (left, part)
    # 16) 부품으로 절반 이상 낸 아이템(존야: 큰 지팡이+팔목 보호대 = 1750/3250)은 맨 앞, 이유에 남은 값
    with_z = dict(BUILD, items=BUILD["items"] + [{"id": 3157, "note": "z"}])
    got, r = ids([100, 3020, 1058, 2420], build=with_z)
    assert got[0] == 3157 and r[0]["source"] == "started" and "1500G" in r[0]["why"], r[0]
    # 17) 부품 조금(팔목 보호대 500/3250)만이면 원래 순서
    got, _ = ids([100, 3020, 2420], build=with_z)
    assert got[0] == 300, got
    # 15) 같은 부품 두 개가 필요할 때 가진 하나만 뺀다(상점처럼 하나씩)
    ITEMS[9001] = ("두 개", 2000, [2420, 2420], [])
    left, _ = buildlogic.purchase_status(DD(), 9001, [2420], 0)
    assert left == 1500, left
    # 18) 빌드 신발이 판금인데, 상대 조합으로는 헤르메스 확률이 더 높으면(둘 다 0.4 못 넘어도) 헤르메스로
    with_steel = dict(BUILD, items=[dict(e, id=3047) if e["id"] == 3020 else e for e in BUILD["items"]])
    two = dict(PLAN, situational=dict(PLAN["situational"], targets={
        "3111": target("item", {"veigar": 1.0}, items=[3111], boots=True),
        "3047": target("item", {"zed": 1.0}, items=[3047], boots=True)}))
    got, r = ids([100], enemies=["Veigar"], build=with_steel, plan=two)
    assert 3111 in got and 3047 not in got, got
    why = next(e["why"] for e in r if e["id"] == 3111)
    assert "판금" in why and "%" in why, why
    # 19) 판금 쪽이 더 높으면 그대로
    got, r = ids([100], enemies=["Zed"], build=with_steel, plan=two)
    assert 3047 in got and 3111 not in got, got
    print("PASS")


if __name__ == "__main__":
    main()
