"""체력·마나 막대 읽기. 막대는 왼쪽부터 차므로 색이 끊기는 지점이 곧 비율이다."""
import cv2
import numpy as np


def _fill_ratio(crop, kind):
    if crop.size == 0:
        return None
    a = crop.astype(np.int16)
    B, G, R = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    if kind == "hp":
        m = (G > 70) & (G - R > 30) & (G - B > 30)
    else:
        m = (B > 70) & (B - R > 30) & (B - G > 18)
    cols = m.mean(0) > 0.4
    if not cols.any():
        return 0.0
    # 글자("531 / 690")가 막대를 가리므로, 처음부터 이어지는 부분이 아니라
    # 색칠된 가장 오른쪽 칸을 끝으로 본다.
    return float((np.where(cols)[0][-1] + 1) / len(cols))


def read_bars(frame, lay):
    return {
        "hp_ratio": _fill_ratio(lay.crop(frame, "hp_bar"), "hp"),
        "mp_ratio": _fill_ratio(lay.crop(frame, "mp_bar"), "mp"),
    }
