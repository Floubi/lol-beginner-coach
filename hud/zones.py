"""미니맵 좌표(0~1, 왼쪽 위 0,0) -> 소환사의 협곡 구역 이름. LLM 에 줄 글을 만들 때 쓴다.

어림값이다(12-03 720p 미니맵 한 장에 겹쳐 그려 눈으로 맞춤, /tmp 그림). 파랑 기지 = 왼쪽 아래, 빨강 기지 = 오른쪽 위.
'우리'/'상대' 는 부르는 쪽이 팀을 알려 줘야 정한다(side='blue'|'red').
"""
import math

BARON = (0.31, 0.29)
DRAGON = (0.69, 0.71)


def zone(x, y):
    """팀과 상관없는 이름: base_blue, base_red, top, mid, bot, river, baron, dragon, jungle_blue, jungle_red"""
    # 기지는 모서리에서 반지름 약 0.33(12-03 미니맵 그림에 겹쳐 봄)
    if math.dist((x, y), (0, 1)) < 0.33:
        return "base_blue"
    if math.dist((x, y), (1, 0)) < 0.33:
        return "base_red"
    if math.dist((x, y), BARON) < 0.06:
        return "baron"
    if math.dist((x, y), DRAGON) < 0.06:
        return "dragon"
    if (x < 0.14 and y < 0.85) or (y < 0.14 and x < 0.85):
        return "top"
    if (y > 0.86 and x > 0.15) or (x > 0.86 and y > 0.15):
        return "bot"
    if abs(x + y - 1) / math.sqrt(2) < 0.06:
        return "mid"
    if abs(x - y) / math.sqrt(2) < 0.06:
        return "river"
    return "jungle_blue" if y > x else "jungle_red"


KO = {"base_blue": "파랑 기지", "base_red": "빨강 기지", "baron": "바론 둥지", "dragon": "용 둥지",
      "top": "탑 라인", "bot": "바텀 라인", "mid": "미드 라인", "river": "강",
      "jungle_blue": "파랑 정글", "jungle_red": "빨강 정글"}


def zone_ko(x, y, side=None):
    """side 를 주면 '우리 정글'/'상대 정글' 처럼 바꾼다."""
    z = zone(x, y)
    if side in ("blue", "red") and z.startswith(("jungle_", "base_")):
        kind = "정글" if z.startswith("jungle_") else "기지"
        return ("우리 " if z.endswith(side) else "상대 ") + kind
    return KO[z]
