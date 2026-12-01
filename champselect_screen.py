"""Champion select screen reader: position-based crop + OCR + jamo matching."""
from __future__ import annotations

import numpy as np

# Windows GDI via ctypes, imported lazily so the module loads on Linux.
_gdi_available = False
_user32 = None
_gdi32 = None

try:
    import ctypes
    import ctypes.wintypes as wt
    _user32 = ctypes.windll.user32
    _gdi32 = ctypes.windll.gdi32
    _user32.GetDC.restype = wt.HDC
    _user32.GetDC.argtypes = [wt.HWND]
    _user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    _user32.FindWindowW.restype = wt.HWND
    _user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    _gdi32.CreateCompatibleDC.restype = wt.HDC
    _gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    _gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    _gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.SelectObject.restype = wt.HGDIOBJ
    _gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    _gdi32.BitBlt.argtypes = [wt.HDC] + [ctypes.c_int] * 4 + [wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
    _gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT,
                                  ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
    _gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wt.HDC]
    # DPI awareness: Per-Monitor V2 so coordinates match the actual screen
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            _user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass
    _gdi_available = True
except (AttributeError, OSError, ImportError):
    pass

# -- Constants for GDI capture --
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
BI_RGB = 0

# Window class / title patterns for the League client
_WINDOW_TITLES = ("League of Legends (TM) Client", "League of Legends")


class ScreenCapture:
    """Captures the game window using Windows GDI."""

    def __init__(self):
        self.available = _gdi_available

    def find_game_window(self) -> tuple[int, int, int, int] | None:
        """Find the League of Legends game window rect (x, y, w, h)."""
        if not self.available:
            return None
        try:
            for title in _WINDOW_TITLES:
                hwnd = _user32.FindWindowW(None, title)
                if hwnd:
                    rect = wt.RECT()
                    if _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        x, y = rect.left, rect.top
                        w = rect.right - rect.left
                        h = rect.bottom - rect.top
                        if w > 0 and h > 0:
                            return (x, y, w, h)
        except Exception:
            pass
        return None

    def capture(self, rect: tuple[int, int, int, int] | None = None) -> np.ndarray | None:
        """Capture screen region as HxWx3 uint8 numpy array (RGB)."""
        if not self.available:
            return None
        try:
            return self._capture_gdi(rect)
        except Exception:
            return None

    def _capture_gdi(self, rect):
        if rect is None:
            rect = self.find_game_window()
        if rect is None:
            return None
        x, y, w, h = rect
        hdc_screen = _user32.GetDC(None)
        if not hdc_screen:
            return None
        hdc_mem = hbm = old = None
        try:
            hdc_mem = _gdi32.CreateCompatibleDC(hdc_screen)
            hbm = _gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
            if not hdc_mem or not hbm:
                return None
            old = _gdi32.SelectObject(hdc_mem, hbm)
            ok = _gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, x, y, SRCCOPY)
            _gdi32.SelectObject(hdc_mem, old)
            old = None
            if not ok:
                return None
            bmi = _make_bitmapinfo(w, h)
            buf = np.empty((h, w, 4), dtype=np.uint8)
            got = _gdi32.GetDIBits(hdc_mem, hbm, 0, h,
                                   buf.ctypes.data_as(ctypes.c_void_p),
                                   ctypes.byref(bmi), DIB_RGB_COLORS)
            if got != h:
                return None
            return buf[:, :, 2::-1].copy()  # BGRA -> RGB, biHeight=-h so already top-down
        finally:
            if old:
                _gdi32.SelectObject(hdc_mem, old)
            if hbm:
                _gdi32.DeleteObject(hbm)
            if hdc_mem:
                _gdi32.DeleteDC(hdc_mem)
            _user32.ReleaseDC(None, hdc_screen)


def _make_bitmapinfo(w, h):
    """Build a BITMAPINFO struct for 32-bit BGRA."""

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", ctypes.c_uint32),
            ("biWidth", ctypes.c_int32),
            ("biHeight", ctypes.c_int32),
            ("biPlanes", ctypes.c_uint16),
            ("biBitCount", ctypes.c_uint16),
            ("biCompression", ctypes.c_uint32),
            ("biSizeImage", ctypes.c_uint32),
            ("biXPelsPerMeter", ctypes.c_int32),
            ("biYPelsPerMeter", ctypes.c_int32),
            ("biClrUsed", ctypes.c_uint32),
            ("biClrImportant", ctypes.c_uint32),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h  # top-down
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = BI_RGB
    return bmi


def game_content_rect(window_rect: tuple[int, int, int, int], aspect: float = 9 / 16) -> tuple[int, int, int, int]:
    """Strip title bar from windowed mode. Max 40px title bar."""
    x, y, w, h = window_rect
    expected_h = int(w * aspect)
    bar = max(0, min(h - expected_h, 40))
    return (x, y + bar, w, h - bar)


# -- Jamo decomposition for fuzzy Korean matching --

_CHOSEONG = (
    "ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ",
    "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ",
)
_JUNGSEONG = (
    "ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅘ",
    "ㅙ", "ㅚ", "ㅛ", "ㅜ", "ㅝ", "ㅞ", "ㅟ", "ㅠ", "ㅡ", "ㅢ", "ㅣ",
)
_JONGSEONG = (
    "", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ",
    "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ",
    "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ",
)


def _decompose(text: str) -> str:
    """Decompose Korean syllables into jamo sequence."""
    out = []
    for ch in text:
        cp = ord(ch)
        if 0xAC00 <= cp <= 0xD7A3:
            idx = cp - 0xAC00
            cho = idx // (21 * 28)
            jung = (idx % (21 * 28)) // 28
            jong = idx % 28
            out.append(_CHOSEONG[cho])
            out.append(_JUNGSEONG[jung])
            if jong:
                out.append(_JONGSEONG[jong])
        else:
            out.append(ch)
    return "".join(out)


def _jamo_distance(a: str, b: str) -> int:
    """Edit distance on jamo-decomposed strings (Levenshtein)."""
    ja = _decompose(a)
    jb = _decompose(b)
    la, lb = len(ja), len(jb)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cost = 0 if ja[i - 1] == jb[j - 1] else 1
            cur[j] = min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[lb]


class ChampionMatcher:
    """Match OCR text to champion names using jamo edit distance."""

    def __init__(self, champion_names: list[str]):
        self.names = list(champion_names)
        self.jamo_map = {n: _decompose(n) for n in self.names}

    def match(self, ocr_text: str, threshold: float = 0.4) -> str | None:
        """Return best matching champion name, or None if distance ratio exceeds threshold."""
        if not ocr_text.strip():
            return None
        text = ocr_text.strip()
        best_name = None
        best_dist = 999
        for name in self.names:
            d = _jamo_distance(text, name)
            if d < best_dist:
                best_dist = d
                best_name = name
        if best_name is None:
            return None
        max_len = max(len(_decompose(text)), len(_decompose(best_name)), 1)
        if best_dist / max_len > threshold:
            return None
        return best_name


class ChampSelectScreen:
    """Reads champion names from the screen as a fallback for LCU."""

    def __init__(self, ocr, matcher: ChampionMatcher, capture: ScreenCapture):
        self.ocr = ocr
        self.matcher = matcher
        self.capture = capture

    def read_enemy_names(self, screen_height: int = 1440) -> list[str]:
        """Read visible enemy champion names from champ select screen."""
        if not self.capture.available:
            return []
        try:
            return self._read(screen_height)
        except Exception:
            return []

    def _read(self, screen_height: int) -> list[str]:
        win = self.capture.find_game_window()
        if win is None:
            return []
        content = game_content_rect(win)
        frame = self.capture.capture(content)
        if frame is None:
            return []
        scale = content[3] / 1440.0
        crops = _enemy_name_regions(frame, scale)
        names = []
        for crop in crops:
            if crop.size == 0:
                continue
            # Use multipass OCR if available, else single pass
            if hasattr(self.ocr, "recognize_multipass"):
                text, conf = self.ocr.recognize_multipass(crop)
            else:
                text, conf = self.ocr.recognize(crop)
            if conf < 0.3:
                continue
            matched = self.matcher.match(text)
            if matched:
                names.append(matched)
        return names


def _enemy_name_regions(frame: np.ndarray, scale: float) -> list[np.ndarray]:
    """Crop the 5 enemy champion name areas from the champ select screen.

    Base coordinates are for 2560x1440. lol.ps layout.ts uses center+scale:
    x = centerX + (baseX - refCenterX) * scale, y = baseY * scale.
    """
    h, w = frame.shape[:2]
    center_x = w / 2
    ref_center_x = 1280  # 2560 / 2
    base_x = 1860
    base_w = 360
    name_h = 56
    slot_starts = [228, 316, 404, 492, 580]
    crops = []
    for sy in slot_starts:
        x0 = int(center_x + (base_x - ref_center_x) * scale)
        y0 = int(sy * scale)
        x1 = min(int(center_x + (base_x + base_w - ref_center_x) * scale), w)
        y1 = min(int((sy + name_h) * scale), h)
        if 0 <= x0 < w and y0 < h and x1 > x0 and y1 > y0:
            crops.append(frame[y0:y1, x0:x1])
        else:
            crops.append(np.empty((0, 0, 3), dtype=np.uint8))
    return crops
