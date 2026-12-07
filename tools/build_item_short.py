"""아이템 줄임말 표(data/item_short.json) 만들기. 출처: 나무위키 아이템 문서(2026-12-02 수집, CC BY-NC-SA 2.0 KR).

문서에서 아이템 제목 줄 다음에 오는 '약칭 …' / '통칭 …' 줄을 읽는다. 여러 개면 맨 앞 것을 쓰되,
문서(아이템 총론)가 '번역명보다 대중적'이라고 꼽은 영문 줄임말(트포·블클·라위·팬댄·가엔·인피)과
사용자가 예로 든 닌탑은 그쪽을 쓴다(12-07 사용자: "블클, 닌탑 같은거").
실행: python tools/build_item_short.py [나무위키 아이템 폴더]
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = sys.argv[1] if len(sys.argv) > 1 else "/home/ubuntu/lol-namuwiki-20261202/namuwiki_lol/04_아이템"
PREFER = {"삼위일체": "트포", "칠흑의 양날 도끼": "블클", "최후의 속삭임": "라위", "유령 무희": "팬댄",
          "수호 천사": "가엔", "무한의 대검": "인피", "판금 장화": "닌탑"}
NEAR = 40     # 약칭 줄은 제목 바로 밑 설명 첫머리에 있다. 멀리 떨어진 줄은 다른 문단 얘기
NICK = re.compile(r"^(?:약칭|통칭)(?:은|도)?\s+(.+?)(?:\.|$)")


def names():
    """아이템 한국어 이름 목록(Data Dragon ko_KR)."""
    import urllib.request
    v = json.load(urllib.request.urlopen("https://ddragon.leagueoflegends.com/api/versions.json"))[0]
    d = json.load(urllib.request.urlopen(
        "https://ddragon.leagueoflegends.com/cdn/%s/data/ko_KR/item.json" % v))["data"]
    return {it["name"]: k for k, it in sorted(d.items(), key=lambda kv: -int(kv[0])) if it["name"].strip()}


def clean(tok):
    tok = re.sub(r"\[\d+\]|\(.*?\)", "", tok).strip(" '\"")
    return tok if 1 <= len(tok) <= 6 and not re.search(r"\s|없|그냥|보통", tok) else None


def main():
    known = names()
    found = {}
    for fn in sorted(os.listdir(SRC)):
        if fn.startswith("01_"):          # 총론: 아이템 이름이 목록으로만 나와 제목과 헷갈린다
            continue
        cur, at = None, 0
        for i, line in enumerate( open(os.path.join(SRC, fn), encoding="utf-8")):
            line = line.strip().strip("\u3000")
            # 제목 줄: "3.5. 판금 장화" 또는 "　판금 장화"
            head = re.sub(r"^(?:\d+\.)+\s*", "", re.sub(r"\s*\(.*\)$", "", line))
            if head and head in known:
                cur, at = head, i
                continue
            m = NICK.match(line)
            if cur and m and cur not in found and i - at <= NEAR:
                toks = [t for t in (clean(x) for x in m.group(1).split(",")) if t]
                if toks:
                    pick = PREFER[cur] if PREFER.get(cur) in toks else toks[0]
                    found[cur] = pick
    out = {known[n]: {"name": n, "short": s} for n, s in sorted(found.items())}
    path = os.path.join(HERE, "data", "item_short.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"_출처": "나무위키 2026-12-02 수집, CC BY-NC-SA 2.0 KR", "items": out}, f,
                  ensure_ascii=False, indent=1)
    print(len(out), "개 ->", path)
    for k, v in out.items():
        print(k, v["name"], "=>", v["short"])


if __name__ == "__main__":
    main()
