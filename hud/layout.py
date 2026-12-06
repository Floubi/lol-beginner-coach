"""HUD 영역 좌표. 기준 해상도 1280x720, HUD 크기 1.0 에서 잰 값.

League HUD 는 고정 위치지만 덩어리마다 크기 설정이 따로 있다. 그래서 구역을 세 무리로 나눈다.
  player  — 아래 가운데 내 챔피언 판(스킬·소환사 주문·막대·아이템). HUD 크기 설정을 따른다.
  top     — 오른쪽 위 점수·시계. 따로 논다.
  minimap — 오른쪽 아래 지도. 크기를 사람이 바꿀 수 있어 또 따로 논다.
무리마다 배율·치우침을 따로 잡는다(hud/calibrate.py).

값을 어떻게 쟀는지는 docs/MEASURE-720p-KO.md 에 있다.
"""
from dataclasses import dataclass, field

REF_W, REF_H = 1280, 720

# name: (x, y, w, h, pin, group)
#   pin: bc=아래 가운데, br=아래 오른쪽, tr=위 오른쪽, bl=아래 왼쪽
REGIONS = {
    "passive":      (516, 660, 21, 22, "bc", "player"),
    "ability_q":    (538, 660, 26, 24, "bc", "player"),
    "ability_w":    (566, 660, 26, 24, "bc", "player"),
    "ability_e":    (596, 660, 26, 24, "bc", "player"),
    "ability_r":    (625, 660, 26, 24, "bc", "player"),
    "spell_d":      (660, 656, 21, 21, "bc", "player"),
    "spell_f":      (685, 656, 21, 21, "bc", "player"),
    "hp_bar":       (515, 696, 182, 8, "bc", "player"),
    "mp_bar":       (515, 704, 182, 8, "bc", "player"),
    "hp_text":      (560, 694, 100, 11, "bc", "player"),
    "mp_text":      (560, 702, 100, 11, "bc", "player"),
    "level":        (489, 700, 15, 13, "bc", "player"),
    "stats_left":   (374, 658, 44, 56, "bc", "player"),
    "stats_right":  (420, 658, 44, 56, "bc", "player"),
    "stats_ms":     (420, 702, 44, 14, "bc", "player"),
    "gold_hud":     (722, 701, 38, 14, "bc", "player"),
    "items":        (715, 661, 82, 40, "bc", "player"),
    "announce":     (520, 632, 240, 14, "bc", "player"),
    "clock":        (1238, 2, 33, 13, "tr", "top"),
    "team_kills":   (1044, 2, 22, 13, "tr", "top"),
    "kda":          (1100, 2, 40, 13, "tr", "top"),
    "cs_top":       (1174, 2, 23, 13, "tr", "top"),
    "topbar":       (1020, 1, 260, 15, "tr", "top"),
    "killfeed":     (1020, 40, 260, 120, "tr", "top"),
    "minimap":      (1105, 551, 162, 162, "br", "minimap"),
    "portraits":    (1110, 476, 160, 56, "br", "minimap"),
}

# 아이템 칸: 4열 x 2행 = 8칸. 왼쪽 3열이 주 아이템 6칸,
# 오른쪽 열(3, 7)은 남은 칸과 장신구다. 어느 쪽이 장신구인지는 실제 클라이언트에서 확정할 것.
ITEM_SLOT = (19, 18)
ITEM_STEP = (20.5, 21.0)
ITEM_COLS = 4

ABILITIES = ("ability_q", "ability_w", "ability_e", "ability_r")
SPELLS = ("spell_d", "spell_f")

# 곳곳 표시 층(widgets/hud_overlay.py)이 옆에 붙을 HUD 조각. 화면 읽기가 재서 넘기고, 못 재면 기본 배치로 셈한다.
ANCHORS = ("minimap", "ability_q", "ability_w", "ability_e", "ability_r", "items", "gold_hud",
           "clock", "topbar", "portraits", "spell_d", "spell_f", "kda", "level")


def anchors(lay):
    """{이름: [x, y, w, h]} 찍은 화면 픽셀. JSON 으로 그대로 넘길 수 있게 목록으로 준다."""
    return {n: list(lay.box(n)) for n in ANCHORS}


@dataclass
class Layout:
    w: int
    h: int
    groups: dict = field(default_factory=dict)   # group -> (scale, dx, dy)

    @classmethod
    def for_frame(cls, w, h, player=1.0, top=1.0, minimap=1.0):
        base = h / REF_H
        return cls(w, h, {"player": (base * player, 0, 0),
                          "top": (base * top, 0, 0),
                          "minimap": (base * minimap, 0, 0)})

    def box(self, name):
        x, y, bw, bh, pin, grp = REGIONS[name]
        s, dx, dy = self.groups[grp]
        if pin[1] == "c":
            rx = self.w / 2 + (x - REF_W / 2) * s
        elif pin[1] == "r":
            rx = self.w + (x - REF_W) * s
        else:
            rx = x * s
        ry = self.h + (y - REF_H) * s if pin[0] == "b" else y * s
        return (int(round(rx + dx)), int(round(ry + dy)),
                max(1, int(round(bw * s))), max(1, int(round(bh * s))))

    def item_boxes(self):
        ix, iy, _, _ = self.box("items")
        s = self.groups["player"][0]
        out = []
        for r in range(2):
            for c in range(ITEM_COLS):
                out.append((int(round(ix + c * ITEM_STEP[0] * s)),
                            int(round(iy + r * ITEM_STEP[1] * s)),
                            max(1, int(round(ITEM_SLOT[0] * s))),
                            max(1, int(round(ITEM_SLOT[1] * s)))))
        return out

    def crop(self, frame, name):
        x, y, w, h = self.box(name)
        x, y = max(0, x), max(0, y)
        return frame[y:y + h, x:x + w]
