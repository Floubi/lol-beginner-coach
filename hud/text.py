"""자유로운 글(킬 로그, 챔피언 이름, 알림 줄)은 사용자의 로컬 OCR 로 읽는다.

새 OCR 을 만들지 않는다. ~/ocr-local 은 한국어로 이미 잘 맞춰 둔 것이라 그대로 부른다.
숫자(시계·쿨다운·골드)는 OCR 이 아니라 글자본 맞추기(hud/digits.py)로 읽는다 —
HUD 숫자는 작고 글꼴이 고정이라 그쪽이 더 정확하고 훨씬 빠르다.

주의(11-18 ocr-local 기록): best_boxes 를 부르면 그 프로세스의 rapidocr 디코더 전체에
한국어 글자 언어 모델이 걸린다. 그러니 OCR 은 되도록 따로 돌리거나, 한 번만 켤 것.
"""
import sys
from pathlib import Path

OCR_HOME = Path("/home/ubuntu/ocr-local")
_E = {}


def available():
    return (OCR_HOME / "ocr.py").exists()


def _ocr():
    if "m" not in _E:
        if str(OCR_HOME) not in sys.path:
            sys.path.insert(0, str(OCR_HOME))
        import ocr
        _E["m"] = ocr
    return _E["m"]


def read_text(img, upscale=3):
    """작은 HUD 글자는 그냥 넣으면 잘 안 잡혀서 키워서 넣는다."""
    import cv2
    if img is None or img.size == 0:
        return ""
    if upscale != 1:
        img = cv2.resize(img, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
    return _ocr().read_best(img)


def read_killfeed(frame, lay):
    return [l for l in read_text(lay.crop(frame, "killfeed")).splitlines() if l.strip()]


def read_announce(frame, lay):
    return read_text(lay.crop(frame, "announce")).strip()
