"""data/channel_tips.json 만들기: 롤 강의 지식 베이스(lol-coach-kb)에서 구도 카드에 한 줄로 띄울 팁을 고른다.

    python tools/build_channel_tips.py [--kb 경로] [--kinds kinds.json] [--out data/channel_tips.json]

넣는 기록: kinds.json(영상 id → 도파/씨맥/기타/챔피언 상대법/챔피언 스킬 설명)에 있는 영상의 기록 중
tooltip_repeat·ocr_garbled 가 둘 다 false 인 것(champion_matchup·general_tip·rune_advice·jungle_route).
결과 모양(챔피언 키는 data/plan_champs.json 과 같은 데이터 드래곤 id, 오버레이가 쓰는 것과 똑같음):
  mine   {id: [팁]}        내가 이 챔피언일 때(쓰는 법)
  vs     {id: [팁]}        상대에 이 챔피언이 있을 때(상대하는 법)
  pair   {"내id|상대id": [팁]}  이 맞라이너 조합일 때
  macro  [팁]              챔피언과 무관한 판 읽기 팁(ctx 로 어디서 뜰지 정함: start·dead·turret)
팁 = {"t": 글, "s": 꼬리표(도파·씨맥·강의·공략·상대법), "ctx": [...], "pos": [...](있으면), "id": 기록 id}

버리는 것: 내용이 비었거나 듣기 좋은 말뿐인 것, 글이 길어 카드 두 줄에 안 들어가는 것, 말투를 반말로 못 바꾸는 것,
ASR·OCR 오인식이 보이는 것, 같은 말(공백·부호 뺀 같은 글, 단어 겹침 50% 이상). 영상 id → 챔피언 표(VIDEO)는 제목을
눈으로 보고 손으로 적었다(기록의 my_champ 가 자주 비어 있어서).
게임 중엔 이 파일만 읽는다. LLM·네트워크를 안 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_KB = "/home/ubuntu/lol-coach-kb-20261127"
DEFAULT_KINDS = "/home/ubuntu/projects/lol-coach/hwarangro-20261207/kinds.json"
TYPES = ("champion_matchup", "general_tip", "rune_advice", "jungle_route")
MAX_LEN = 40            # 카드 두 줄(한 줄 약 24자)에 안 잘리게. tests/check_plan.py 가 실제 글꼴로 다시 잰다
MIN_LEN = 10
PER_KEY_MAX = 6         # 챔피언·조합마다 최대 개수(돌려 보여 주기에 충분)
MACRO_MAX = 60

# 영상 id → (챔피언 한국어 이름, 'mine' 이 챔피언을 쓰는 법 / 'vs' 이 챔피언을 상대하는 법). 제목으로 정함.
VIDEO = {
    "-98BHBpO01o": ("피오라", "mine"), "-9g58IjUg7E": ("요네", "vs"), "-mcWuTPGO2U": ("세트", "vs"),
    "0Qp7Q0MtDe8": ("아펠리오스", "mine"), "1qMU4qKc-D8": ("크산테", "vs"), "348sGF10lsk": ("드레이븐", "mine"),
    "4hNim79jsfI": ("오로라", "mine"), "CDYeD351DGU": ("레넥톤", "vs"), "HdRtad8jdok": ("모데카이저", "vs"),
    "luU2d3eLWD8": ("사이온", "vs"), "4NnFWrx78Rk": ("케일", "mine"), "6BzymEU4AL0": ("아트록스", "mine"),
    "9kyRE4rJIVQ": ("오공", "mine"), "B6W7RvosoLc": ("그라가스", "mine"), "CNxHtR-YUEc": ("요네", "mine"),
    "DUIuPxG3AFU": ("조이", "mine"), "HfCYQwPM0Q4": ("흐웨이", "mine"), "KBPJ8tHSiIc": ("다리우스", "mine"),
    "NQiNkd9O5g0": ("트위치", "mine"), "PqoYILNIztk": ("세트", "mine"), "SFrfTWr3-8Y": ("문도 박사", "mine"),
    "XXkNPLJDHms": ("로크", "mine"), "Xcsur153-GY": ("워윅", "mine"), "a5LuiailjGQ": ("오른", "mine"),
    "aSwt1s9-rBY": ("판테온", "mine"), "cBium0J-kUc": ("제이스", "mine"), "dZoXoACdXqY": ("애니", "mine"),
    "f9yRkfR1g2o": ("비에고", "mine"), "fflmlSL5LOo": ("야스오", "mine"), "i0TCC4JS2Lk": ("크산테", "mine"),
    "k1xjtNyWROI": ("탈리야", "mine"), "nKctWibhOQw": ("그웬", "mine"), "p4tnJ4Wqg0s": ("트위스티드 페이트", "mine"),
    "u5xBacVIuOg": ("아리", "mine"), "uqo20nWjikE": ("브라이어", "mine"), "wf21c_Vesw4": ("사이온", "mine"),
    "3kd1PBeRtAM": ("나르", "mine"), "F5_Kwdkg9Ik": ("자헨", "mine"), "Gk3xJdS7KHA": ("벨베스", "mine"),
    "PP42kd16DBk": ("직스", "mine"), "QHRAmxxSkQ4": ("유나라", "mine"), "SqBoVp2v0Sg": ("나피리", "mine"),
    "X-EGUHnotX8": ("탈리야", "mine"), "YdxxXuXF5bk": ("아지르", "mine"), "lPQ3ZP9JM34": ("럼블", "mine"),
    "n9XFqt2_YLY": ("암베사", "mine"), "nlg5p5KQP4U": ("아지르", "mine"), "sABNMXxtkDs": ("징크스", "mine"),
    "tr5xrYhlLww": ("아칼리", "mine"),
}
# 기록·제목에 나오는 다른 이름 → 표준 한국어 이름(plan_champs.json 의 ko, 띄어쓰기 뺀 꼴로 비교)
ALIAS = {"리넥톤": "레넥톤", "악어": "레넥톤", "트페": "트위스티드페이트", "문도": "문도박사", "이뀔리아": "이렐리아"}

VACUOUS = re.compile(
    r"방심하지|자기 할 일|믿지 말|쓸데없는|킬 양보|티어가|브실골|피지컬|상위 티어|숙련되|알아야 합니다|설명하기에|"
    r"사용할 줄|EDM|주파수|걸레|대가리|뒤져|갈기|피언|전멸|이가 |실력은|신뢰|오른손|왼손|확인하려면 W|"
    r"제어와드 \(|상대 스킬을 알면|무조건 .*해야|스킬 사이 사이|돈이 있으면|Shift|투명와드를 구매|"
    # 자막 오인식으로 뜻이 깨진 낱말
    r"스휐|티버|플래도|쪽을|못에|풀이 가능|날치기|Q 풀|공중에뜨|쫄필요|이빙|컬을|웹|꽃힌|응수|꼼|에너지|풀타임|피1|"
    r"켜지 마|파빙|V 쿨|진이 와드|"
    # 초보에게 어려운 웨이브 말(6마리·스탠스 등)
    r"6마리|스탠스|웨이브가 도착|박아|박는|세 마리|풀피|"
    # 앞뒤 말이 잘려 뜻이 안 서는 것
    r"WV|V 스킬|다름없|스킬로 \S+를 압박|빌드업|추격을 가능|사용하며 있어서|행동을|더 좋아 보인다면|대기빵|걸어서 움직일|기 때문이야$|룬이야$")
CUE_GOOD = re.compile(r"마라|하라|하세요|마세요|좋|주의|조심|피하|해야|말고|면 |때|기절|핵심|중요|넘을|챙기|밀|집")

ABOUT_ENEMY = re.compile(r"^(상대편에|상대에|적 [가-힣]+이)")     # '상대편에 케일이 있다면…' 은 케일을 상대할 때 보는 글
POS_WORDS = (("TOP", r"탑"), ("MIDDLE", r"미드"), ("BOTTOM", r"원딜"), ("JUNGLE", r"정글|카정|캠프"), ("UTILITY", r"서포터"))
START_WORDS = re.compile(r"1 ?레벨|게임 시작|인베|투명와드를 구매")
TURRET_WORDS = re.compile(r"타워|포탑")


def hangul_parts(ch):
    c = ord(ch) - 0xAC00
    if not 0 <= c < 11172:
        return None
    return c // 588, (c % 588) // 28, c % 28


ENDINGS = (
    ("하는 것이 좋습니다", "하는 게 좋아"), ("하는 게 좋습니다", "하는 게 좋아"), ("것이 좋습니다", "게 좋아"),
    ("하세요", "해"), ("마세요", "마"), ("주세요", "줘"), ("합니다", "해"), ("됩니다", "돼"),
    ("있습니다", "있어"), ("없습니다", "없어"), ("좋습니다", "좋아"), ("않습니다", "않아"), ("주의하라", "주의해"),
    ("하라", "해"), ("마라", "마"), ("한다", "해"), ("된다", "돼"), ("있다", "있어"), ("없다", "없어"),
    ("좋다", "좋아"), ("하다", "해"), ("해요", "해"), ("거든요", "거든"), ("이죠", "이지"),
)
TERMINAL = set("해야어아돼마지자줘거든")


def _batchim(ch):
    p = hangul_parts(ch)
    return bool(p and p[2])


def to_plain(t):
    """~합니다 투를 카드 말투(~해/~야)로. 못 바꾸거나 문장이 안 끝났으면 None."""
    for suf in ("이에요", "입니다", "이다"):
        if t.endswith(suf) and len(t) > len(suf):
            return t[: -len(suf)] + ("이야" if _batchim(t[-len(suf) - 1]) else "야")
    if t.endswith("예요"):
        return t[:-2] + "야"
    for a, b in ENDINGS:
        if t.endswith(a):
            t = t[: -len(a)] + b
            break
    else:
        if t.endswith("습니다"):
            stem = t[:-3]
            parts = hangul_parts(stem[-1]) if stem else None
            if not parts or parts[2] == 0:
                return None
            t = stem + ("아" if parts[1] in (0, 8) else "어")
        elif t.endswith("니다") or t.endswith("세요"):
            return None
        elif t.endswith("죠"):
            t = t[:-1] + "지"
        elif t.endswith("다") and len(t) > 2 and _batchim(t[-2]) and hangul_parts(t[-2])[2] != 4:
            parts = hangul_parts(t[-2])
            t = t[:-1] + ("아" if parts[1] in (0, 8) else "어")        # 높다 → 높아
        elif t.endswith("라") and len(t) > 2:
            parts = hangul_parts(t[-2])
            if parts and parts[2] == 0 and parts[1] in (0, 4, 6, 1):   # 던져라 → 던져, 가라 → 가
                t = t[:-1]
    return t if t and t[-1] in TERMINAL else None


def clean(adv):
    t = re.sub(r"\s+", " ", adv or "").strip()
    t = re.sub(r"전멸 \(점멸\)", "점멸", t)
    t = re.sub(r" ?\((점멸|생명력 흡수|제어와드)\)(?: (를|을|는|은|가|이|로|의))? ?", lambda m: (m.group(1) and "") + (m.group(2) or "") + " ", t).strip()
    if "(" in t:
        return None
    t = re.sub(r"([A-Za-z0-9]) (를|을|는|은|가|이|로|와|과|의|에|도|만)(?=\s|$)", r"\1\2", t)
    t = re.sub(r"(\d) (차|레벨|배|명|초|중첩|마리|번|개|캠|타|스택|%|시|장|에서)", r"\1\2", t)
    t = t.replace("로빙", "로밍").replace("리넥톤", "레넥톤").replace("악어는", "레넥톤은").replace("악어", "레넥톤")
    t = re.sub(r"[.!?。]+$", "", t).strip()
    return to_plain(t)


def norm(t):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t)


def tokens(t):
    return set(re.findall(r"[0-9A-Za-z]+|[가-힣]{2,}", t))


def similar(a, b):
    if norm(a) == norm(b):
        return True
    ta, tb = tokens(a), tokens(b)
    return bool(ta and tb) and (len(ta & tb) / len(ta | tb) >= 0.5 or len(ta & tb) / min(len(ta), len(tb)) >= 0.8)


def dedup(items):
    """짧은 것부터 훑어 비슷한 것은 버린다."""
    out = []
    for it in sorted(items, key=lambda x: (len(x["t"]), x["id"])):
        if not any(similar(it["t"], o["t"]) for o in out):
            out.append(it)
    return out


def rank(it):
    return (0 if CUE_GOOD.search(it["t"]) else 1, len(it["t"]), it["id"])


def name_index(champs):
    idx = {}
    for cid, c in champs.items():
        idx[c["ko"].replace(" ", "")] = cid
    for a, b in ALIAS.items():
        if b in idx:
            idx[a] = idx[b]
    return idx


def champ_regex(idx):
    names = sorted((n for n in idx if len(n) >= 2), key=len, reverse=True)
    return re.compile(r"(?<![가-힣])(%s)(?=[이가은는을를의와과도로에께]|\s|$|,|\.)" % "|".join(map(re.escape, names)))


def resolve(name, idx):
    return idx.get((name or "").replace(" ", "")) if name else None


def build(kb_dir, kinds_path, champs):
    sys.path.insert(0, kb_dir)
    import kb  # noqa: E402

    kinds = json.load(open(kinds_path, encoding="utf-8"))
    idx = name_index(champs)
    cre = champ_regex(idx)
    stat = {"records": 0, "dropped": {}}

    def drop(why):
        stat["dropped"][why] = stat["dropped"].get(why, 0) + 1

    mine, vs, pair, macro = {}, {}, {}, []
    for rtype in TYPES:
        for r in kb.load(rtype):
            vid = r.get("source_video_id")
            if vid not in kinds or r.get("tooltip_repeat") or r.get("ocr_garbled"):
                continue
            stat["records"] += 1
            raw = r.get("advice") or ""
            text = clean(raw)
            if text is None:
                drop("말투를 못 바꿈")
                continue
            if len(text) < MIN_LEN or VACUOUS.search(raw) or VACUOUS.search(text):
                drop("빈말·오인식")
                continue
            if len(text) > MAX_LEN:
                drop("너무 김")
                continue
            kind = kinds[vid]
            pro = kind if kind in ("도파", "씨맥") else None
            me_n = None if rtype == "rune_advice" else (r.get("my_champ") or r.get("champ"))
            en_n = r.get("enemy_champ")
            me, en = resolve(me_n, idx), resolve(en_n, idx)
            vc = VIDEO.get(vid)
            vcid = resolve(vc[0], idx) if vc else None
            mode = vc[1] if vc else None
            tip = {"t": text, "id": r["id"]}
            if me and en and me != en:
                tip["s"] = pro or ("강의" if kind == "기타" else "상대법")
                pair.setdefault("%s|%s" % (me, en), []).append(tip)
            elif en and not me:
                tip["s"] = pro or ("강의" if kind == "기타" else "상대법")
                vs.setdefault(en, []).append(tip)
            elif me or (vcid and not en):
                cid = me or vcid
                is_vs = (mode == "vs" and cid == vcid) or bool(ABOUT_ENEMY.match(text))
                tip["s"] = pro or ("강의" if kind == "기타" else ("상대법" if is_vs else "공략"))
                (vs if is_vs else mine).setdefault(cid, []).append(tip)
            elif me and en and me == en:
                tip["s"] = "강의" if kind == "기타" else "상대법"
                vs.setdefault(en, []).append(tip)
            else:
                if rtype in ("rune_advice",):
                    drop("룬 얘기(게임이 보여 줌)")
                    continue
                if cre.search(text):
                    drop("챔피언 이름이 박힌 일반 팁")
                    continue
                tip["s"] = pro or "강의"
                ctx = ["start"] if START_WORDS.search(text) else ["dead"]
                if TURRET_WORDS.search(text) and "start" not in ctx:
                    ctx.append("turret")
                tip["ctx"] = ctx
                pos = [p for p, w in POS_WORDS if re.search(w, text)]
                if pos:
                    tip["pos"] = pos
                macro.append(tip)

    def finish(bucket, cap):
        out = {}
        for k in sorted(bucket):
            items = sorted(dedup(bucket[k]), key=rank)[:cap]
            if items:
                out[k] = items
        return out

    macro = sorted(dedup(macro), key=rank)[:MACRO_MAX]
    out = {"_출처": "lol-coach-kb 의 롤 사관학교 영상 기록(도파·씨맥·강의), tools/build_channel_tips.py 가 만듦",
           "mine": finish(mine, PER_KEY_MAX), "vs": finish(vs, PER_KEY_MAX), "pair": finish(pair, PER_KEY_MAX),
           "macro": macro}
    stat["kept"] = {"mine": sum(map(len, out["mine"].values())), "vs": sum(map(len, out["vs"].values())),
                    "pair": sum(map(len, out["pair"].values())), "macro": len(macro)}
    stat["champs_with_tip"] = len(set(out["mine"]) | set(out["vs"]) | {k.split("|")[0] for k in out["pair"]}
                                  | {k.split("|")[1] for k in out["pair"]})
    return out, stat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", default=DEFAULT_KB)
    ap.add_argument("--kinds", default=DEFAULT_KINDS)
    ap.add_argument("--out", required=True, help="쓸 파일(보통 data/channel_tips.json)")
    a = ap.parse_args()
    champs = json.load(open(os.path.join(HERE, "data", "plan_champs.json"), encoding="utf-8"))["champs"]
    out, stat = build(a.kb, a.kinds, champs)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    print(json.dumps(stat, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
