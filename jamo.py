"""Korean jamo-based fuzzy name matching for OCR-read champion/augment names."""
from __future__ import annotations
import re
import unicodedata

CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
JONG = ' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'

_LOOKALIKE: dict[str, str] = {
    '卜': 'ㅏ', '十': 'ㅏ', 'r': 'ㅏ',
    '入': 'ㅅ', '八': 'ㅅ', '人': 'ㅅ',
    '大': 'ㅊ', '夭': 'ㅊ',
    '口': 'ㅁ',
    '曰': 'ㅂ', '日': 'ㅂ', '凵': 'ㅂ',
    '二': 'ㄷ', '匚': 'ㄷ',
    '工': 'ㅍ', '王': 'ㅍ',
    '2': 'ㄹ', '己': 'ㄹ',
    '7': 'ㄱ', '了': 'ㄱ',
    'o': 'ㅇ', '0': 'ㅇ',
    'l': 'ㅣ', '1': 'ㅣ',
    '丁': 'ㅜ', '下': 'ㅜ',
    '上': 'ㅗ',
}

_SIMILAR_PAIRS: set[frozenset[str]] = {
    frozenset(p) for p in [
        ('ㅓ', 'ㅏ'), ('ㅈ', 'ㅅ'), ('ㅊ', 'ㅈ'), ('ㅂ', 'ㅍ'),
        ('ㅕ', 'ㅑ'), ('ㅗ', 'ㅜ'), ('ㅐ', 'ㅔ'), ('ㄷ', 'ㅌ'),
        ('ㄱ', 'ㅋ'), ('ㅡ', 'ㅜ'), ('ㅢ', 'ㅡ'),
    ]
}

_STRIP_RE = re.compile(r'[\s.,:;·\'"`()\[\]{}\-_!?~/|‖“”]')


def normalize_name(text: str) -> str:
    text = unicodedata.normalize('NFC', text)
    text = text.lower()
    text = _STRIP_RE.sub('', text)
    return text


def _is_jong(j: str) -> bool:
    return j.startswith('_')


def _strip_jong(j: str) -> str:
    return j[1:] if j.startswith('_') else j


def to_jamo(text: str) -> list[str]:
    text = normalize_name(text)
    result: list[str] = []
    for ch in text:
        if ch in _LOOKALIKE:
            result.append(_LOOKALIKE[ch])
            continue
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            offset = code - 0xAC00
            cho_i = offset // (21 * 28)
            jung_i = (offset % (21 * 28)) // 28
            jong_i = offset % 28
            result.append(CHO[cho_i])
            result.append(JUNG[jung_i])
            if jong_i != 0:
                result.append('_' + JONG[jong_i])
        elif ch in CHO or ch in JUNG or ch in JONG.strip():
            result.append(ch)
        else:
            result.append(ch)
    return result


def _is_similar(a: str, b: str) -> bool:
    return frozenset((_strip_jong(a), _strip_jong(b))) in _SIMILAR_PAIRS


def jamo_distance(observed: list[str], target: list[str]) -> float:
    n, m = len(observed), len(target)
    dp = [[0.0] * (m + 1) for _ in range(n + 1)]
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1] + (0.3 if _is_jong(target[j - 1]) else 1.0)
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + 1.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            o, t = observed[i - 1], target[j - 1]
            o_base, t_base = _strip_jong(o), _strip_jong(t)
            if o_base == t_base:
                sub_cost = 0.0
            elif _is_similar(o, t):
                sub_cost = 0.5
            else:
                sub_cost = 1.0
            del_cost = 0.3 if _is_jong(target[j - 1]) else 1.0
            dp[i][j] = min(
                dp[i - 1][j] + 1.0,
                dp[i][j - 1] + del_cost,
                dp[i - 1][j - 1] + sub_cost,
            )
    return dp[n][m]


class NameMatcher:
    def __init__(self, names: list[dict]):
        self._entries: list[tuple[int, str, str, list[str]]] = []
        for entry in names:
            jamos = to_jamo(entry['name'])
            self._entries.append((entry['id'], entry['name'], entry['kind'], jamos))

    def _score(self, obs_jamo: list[str]) -> list[tuple[float, int, str, str, list[str]]]:
        results = []
        for eid, name, kind, tgt_jamo in self._entries:
            if len(tgt_jamo) < 3:
                continue
            dist = jamo_distance(obs_jamo, tgt_jamo)
            results.append((dist, eid, name, kind, tgt_jamo))
        results.sort(key=lambda x: x[0])
        return results

    def _try_match(self, text: str) -> dict | None:
        obs = to_jamo(text)
        if len(obs) < 3:
            return None
        scored = self._score(obs)
        if len(scored) < 1:
            return None
        best_dist, best_id, best_name, best_kind, best_tgt = scored[0]
        tgt_len = len(best_tgt)
        max_rel = 0.25 if tgt_len <= 5 else 0.45
        if tgt_len == 0 or best_dist / tgt_len > max_rel:
            return None
        second_dist = scored[1][0] if len(scored) > 1 else float('inf')
        margin = (second_dist - best_dist) / tgt_len if tgt_len > 0 else float('inf')
        if best_dist == 0.0 and second_dist == 0.0:
            return None
        if margin < 0.12:
            return None
        return {
            'id': best_id,
            'name': best_name,
            'kind': best_kind,
            'distance': best_dist,
            'margin': margin,
        }

    def match(self, lines: list[str]) -> dict | None:
        joined = ''.join(lines)
        total_chars = len(normalize_name(joined))
        total_jamo = len(to_jamo(joined))

        result_joined = self._try_match(joined)

        candidates: list[dict] = []
        if result_joined is not None:
            candidates.append(result_joined)

        if not candidates:
            for line in lines:
                line_chars = len(normalize_name(line))
                if total_chars > 0 and line_chars / total_chars < 0.6:
                    continue
                line_jamo = to_jamo(line)
                if total_jamo > 0 and len(line_jamo) / total_jamo < 0.6:
                    continue
                r = self._try_match(line)
                if r is not None:
                    candidates.append(r)

        if not candidates:
            return None
        candidates.sort(key=lambda c: (c['distance'], -c['margin']))
        return candidates[0]


if __name__ == '__main__':
    names = [
        {'id': 1, 'name': '가렌', 'kind': 'champion'},
        {'id': 2, 'name': '다리우스', 'kind': 'champion'},
        {'id': 3, 'name': '아리', 'kind': 'champion'},
        {'id': 4, 'name': '티모', 'kind': 'champion'},
        {'id': 5, 'name': '진', 'kind': 'champion'},
        {'id': 6, 'name': '럭스', 'kind': 'champion'},
        {'id': 7, 'name': '블리츠크랭크', 'kind': 'champion'},
    ]
    matcher = NameMatcher(names)

    tests = [
        (['가렌'], 1),
        (['다리우入'], 2),
        (['블리츠크랭크'], 7),
        (['럭入'], 6),
    ]
    for lines, expected_id in tests:
        result = matcher.match(lines)
        status = 'PASS' if result and result['id'] == expected_id else 'FAIL'
        matched = f"{result['name']} (d={result['distance']:.2f})" if result else 'None'
        print(f'{status}: {lines} -> {matched}')

    short = matcher.match(['ab'])
    print(f'Short reject: {"PASS" if short is None else "FAIL"}')
