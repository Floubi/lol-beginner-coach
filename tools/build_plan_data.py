"""'이번 판 구도' 카드(plan.py)가 쓰는 작은 자료를 만든다. 게임 중엔 이 스크립트를 안 돈다.

    python3 tools/build_plan_data.py            # data/plan_champs.json, data/plan_matchups.json

읽는 것(저장소 뿌리, 커밋 안 된 지식 파일. 나무위키 2026-12-02 수집, CC BY-NC-SA 2.0 KR):
  champ_brief.json   챔피언별 장점·단점 짧은 구절 -> 성향 표시(초반·후반·싸움 열기·견제·한타·1대1·도망)
  matchup_index.json 챔피언별 '상대하기 힘듦/쉬움' + 짧은 까닭 -> 라인 상성
  cache/champion-*.json (데이터 드래곤 ko_KR) 한국어 이름 -> 챔피언 id, 역할 태그(나무위키에 없을 때 보충)

나무위키 구절은 화면에 그대로 안 띄운다. 낱말로 성향만 뽑고(아래 TAGS), 화면 문장은 plan.py 가 짧게 만든다.
상성 까닭은 짧은 것(MAX_REASON 자 이하, 대개 '사거리가 긴 챔피언' 같은 분류 문장)만 남긴다. 긴 산문은 버린다.
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_REASON = 30
SOURCE = "나무위키 2026-12-02 수집(CC BY-NC-SA 2.0 KR) + 데이터 드래곤 태그"

# 나무위키 포지션 이름 -> Live Client API position
POS = {"탑": ["TOP"], "정글": ["JUNGLE"], "정글러": ["JUNGLE"], "미드": ["MIDDLE"], "바텀": ["BOTTOM"],
       "서포터": ["UTILITY"], "라이너": ["TOP", "MIDDLE", "BOTTOM"], "솔로 라이너": ["TOP", "MIDDLE"],
       "정글 제외": ["TOP", "MIDDLE", "BOTTOM", "UTILITY"], "미드, 정글": ["MIDDLE", "JUNGLE"]}
ALL_POS = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]

# 성향: (장점에서 찾는 말, 장점에서 빼는 말, 단점에서 찾는 말, 단점에서 빼는 말).
# 장점에 걸리면 +1, 단점에 걸리면 -1. 단점 쪽은 '모자람' 낱말이 같이 있어야 한다(예: '궁극기에 의존하는 이니시'는
# 이니시가 약하다는 뜻이 아니다. 말파이트가 그렇게 잘못 걸렸다).
LACK = r"(부족|부실|떨어지|낮은|제한적|약한|애매|전무|빈약|저열|없는|힘든)"
TAGS = {
    "early": (r"초반|라인전|초중반|저레벨|극초반", r"마나|초반 이후",
              r"초반|라인전|초중반|저레벨|극초반", r"마나|정글링|리스크|중반 라인전"),
    "late": (r"후반|성장성|왕귀|캐리력", r"탱킹 성장성",
             r"후반|성장성|유통기한|캐리력", r"탱킹 성장성|단독"),
    "engage": (r"이니시|개시 능력|대상 구속|군중 ?제어|싸움을 열", r"억지력|역이니|추격|호응",
               LACK + r".*(이니시|교전 개시|군중 ?제어|CC)", r"취약"),
    "dive": (r"진입|돌진|암살|척살|킬 결정력", r"억지력|낮은 진입|추격",
             LACK + r".*(진입|돌진|킬 결정력)", r"취약"),
    "poke": (r"견제|포킹|장거리|긴 사거리|사거리 우위", r"기본 공격|평타",
             r"짧은 (교전 )?사거리|사거리", r"애매한 사거리|사거리 활용"),
    "teamfight": (r"한타|광역|공간 장악|지역 장악|팀파이트", r"^$",
                  r"한타", r"^$"),
    "split": (r"스플릿|사이드|대인전|1:1|1대1|일기토", r"^$",
              LACK + r".*(스플릿|사이드|대인전|1:1|1대1)|(스플릿|사이드|대인전|1:1|1대1).*" + LACK, r"^$"),
    "escape": (r"생존|기동력|기동성|이동기|도주", r"의존도|에 대한|증폭|버프|부여",
               r"갱킹에|생존|기동력|기동성|도주|후퇴", r"갱킹 능력|갱킹과"),
    "tank": (r"탱킹|맷집", r"안티 ?탱|성장성",
             r"(부족|부실|떨어지|낮은|약한|빈약|저열).*(탱킹|맷집)", r"안티 ?탱|성장성"),
}

DROP_QUAL = re.compile(r"빌드|^AP$|^AS$|^암살자$|^전사$|^탱커$|^포킹$")


def _qual(phrase):
    """구절 끝 괄호 -> (깨끗한 구절, 해당 포지션 목록 또는 None=모두, 버림?)."""
    m = re.search(r"\s*\(([^)]*)\)\s*$", phrase)
    if not m:
        return phrase.strip(), None, False
    q = m.group(1).strip()
    if q in POS:
        return phrase[:m.start()].strip(), POS[q], False
    if DROP_QUAL.search(q):
        return phrase, None, True
    return phrase.strip(), None, False      # (Q)·(E) 같은 스킬 표시는 그냥 둔다


def tags_for(pros, cons):
    """{포지션: {성향: +1/-1}}. 같은 성향이 장점·단점 둘 다면 지운다(나무위키 안에서 서로 다름 = 모름)."""
    out = {}
    for pos in ALL_POS:
        got = {}
        for sign, phrases in ((1, pros), (-1, cons)):
            for ph in phrases:
                text, where, drop = _qual(ph)
                if drop or (where is not None and pos not in where):
                    continue
                for tag, (rp, xp, rc, xc) in TAGS.items():
                    find, skip = (rp, xp) if sign > 0 else (rc, xc)
                    if re.search(find, text) and not re.search(skip, text):
                        got.setdefault(tag, set()).add(sign)
        out[pos] = {t: (1 if s == {1} else -1) for t, s in got.items() if len(s) == 1}
    return out


def dd_tags(info):
    """나무위키에 없는 성향을 데이터 드래곤 역할 태그로 조금만 보충(0.5). 조합 점수에만 쓰인다.
    초반·후반(라인 문장에 쓰는 것)은 보충하지 않는다: 원딜=후반 같은 어림이 '루시안이 후반에 세다'를 만들었다."""
    tags = info.get("tags") or []
    rng = (info.get("stats") or {}).get("attackrange") or 0
    out = {}
    if "Tank" in tags:
        out["tank"] = 0.5
        out["engage"] = 0.5
    if tags and tags[0] == "Mage" and rng >= 500:
        out["poke"] = 0.5
    if tags and tags[0] == "Fighter":
        out["split"] = 0.5
    return out


def main():
    brief = json.load(open(os.path.join(ROOT, "champ_brief.json"), encoding="utf-8"))["챔피언"]
    mu = json.load(open(os.path.join(ROOT, "matchup_index.json"), encoding="utf-8"))["상성"]
    cands = sorted(glob.glob(os.path.join(ROOT, "cache", "champion-*.json")))
    if not cands:
        sys.exit("cache/champion-*.json 이 없다(데이터 드래곤을 먼저 받을 것)")
    dd = json.load(open(cands[-1], encoding="utf-8"))["data"]
    ko2id = {v["name"]: k for k, v in dd.items()}

    champs = {}
    for cid, info in sorted(dd.items()):
        ko = info["name"]
        b = brief.get(ko) or {}
        t = tags_for(b.get("장점") or [], b.get("단점") or [])
        base = dd_tags(info)
        pos_tags = {}
        for pos, d in t.items():
            merged = dict(base)
            merged.update(d)                     # 나무위키가 있으면 그쪽이 이긴다
            pos_tags[pos] = merged
        # 포지션마다 같으면 하나로 줄인다
        uniq = {json.dumps(v, sort_keys=True) for v in pos_tags.values()}
        entry = {"ko": ko, "class": (info.get("tags") or [""])[0]}
        if len(uniq) == 1:
            entry["tags"] = pos_tags["TOP"]
        else:
            entry["tags"] = pos_tags["TOP"]
            entry["pos_tags"] = {p: v for p, v in pos_tags.items() if v != pos_tags["TOP"]}
        champs[cid] = entry

    reasons, rix = [], {}
    pairs = {}
    kept = dropped = 0
    for a, v in mu.items():
        ida = ko2id[a]
        for side, sign in (("힘듦", -1), ("쉬움", 1)):
            for b, r in (v.get(side) or {}).items():
                r = r.strip()
                pos = ""
                m = re.match(r"\[([^\]]+)\]\s*", r)
                if m:
                    pos = ",".join(POS.get(m.group(1), []))
                    r = r[m.end():]
                r = r.rstrip(".").strip()
                if len(r) <= MAX_REASON and r:
                    if r not in rix:
                        rix[r] = len(reasons)
                        reasons.append(r)
                    idx = rix[r]
                    kept += 1
                else:
                    idx = -1
                    dropped += 1
                row = [sign, idx]
                if pos:
                    row.append(pos)
                pairs.setdefault(ida, {})[ko2id[b]] = row
        for b in v.get("_국면에따라다름") or []:
            pairs.setdefault(ida, {})[ko2id[b]] = [0, -1]

    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    with open(os.path.join(ROOT, "data", "plan_champs.json"), "w", encoding="utf-8") as f:
        json.dump({"_출처": SOURCE, "champs": champs}, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(ROOT, "data", "plan_matchups.json"), "w", encoding="utf-8") as f:
        json.dump({"_출처": SOURCE, "_모양": "pairs[나][상대] = [+1 내가 쉬움 / -1 내가 힘듦 / 0 국면따라, 까닭 번호(-1 없음), 포지션]",
                   "reasons": reasons, "pairs": pairs}, f, ensure_ascii=False, separators=(",", ":"))
    print("champs %d · pairs %d (짧은 까닭 %d, 긴 산문이라 까닭 버림 %d) · 까닭 문장 %d"
          % (len(champs), sum(len(x) for x in pairs.values()), kept, dropped, len(reasons)))


def why(names):
    """어떤 나무위키 구절이 어떤 성향으로 걸렸나(눈 검사용): python3 tools/build_plan_data.py --why 아리 오리아나"""
    brief = json.load(open(os.path.join(ROOT, "champ_brief.json"), encoding="utf-8"))["챔피언"]
    for ko in names:
        b = brief.get(ko) or {}
        print("==", ko)
        for sign, phrases in ((1, b.get("장점") or []), (-1, b.get("단점") or [])):
            for ph in phrases:
                hit = [t for t, (rp, xp, rc, xc) in TAGS.items()
                       if re.search(rp if sign > 0 else rc, _qual(ph)[0])
                       and not re.search(xp if sign > 0 else xc, _qual(ph)[0])]
                print("  %s %-40s -> %s" % ("+" if sign > 0 else "-", ph, ",".join(hit) or "."))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--why"]:
        why(sys.argv[2:])
    else:
        main()
