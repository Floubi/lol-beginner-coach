"""PaddleOCR PP-OCRv5 Korean text recognition via ONNX Runtime (recognition only)."""
from __future__ import annotations

import os

import numpy as np

try:
    import onnxruntime as ort
except ImportError:
    ort = None


def preprocess(image: np.ndarray) -> tuple[np.ndarray, int]:
    """Resize to height 48, normalize, return (NCHW float32 tensor, padded_width)."""
    if image.ndim == 2:
        image = np.stack([image] * 3, axis=-1)
    elif image.shape[2] == 4:
        image = image[:, :, :3]
    h, w = image.shape[:2]
    new_h = 48
    new_w = max(16, int(round(w * new_h / h)))
    resized = _bilinear_resize(image, new_h, new_w)
    tensor = resized.astype(np.float32) / 127.5 - 1.0
    tensor = tensor.transpose(2, 0, 1)[np.newaxis]
    return tensor, new_w


def _bilinear_resize(image: np.ndarray, new_h: int, new_w: int) -> np.ndarray:
    """Bilinear interpolation resize using numpy."""
    h, w = image.shape[:2]
    y_ratio = h / new_h
    x_ratio = w / new_w
    y_coords = np.arange(new_h, dtype=np.float32) * y_ratio
    x_coords = np.arange(new_w, dtype=np.float32) * x_ratio
    y0 = np.floor(y_coords).astype(np.int32)
    x0 = np.floor(x_coords).astype(np.int32)
    y1 = np.minimum(y0 + 1, h - 1)
    x1 = np.minimum(x0 + 1, w - 1)
    ya = (y_coords - y0).reshape(-1, 1)
    xa = (x_coords - x0).reshape(1, -1)
    top_left = image[y0][:, x0].astype(np.float32)
    top_right = image[y0][:, x1].astype(np.float32)
    bot_left = image[y1][:, x0].astype(np.float32)
    bot_right = image[y1][:, x1].astype(np.float32)
    ya3 = ya[:, :, np.newaxis]
    xa3 = xa[:, :, np.newaxis]
    top = top_left * (1 - xa3) + top_right * xa3
    bot = bot_left * (1 - xa3) + bot_right * xa3
    out = top * (1 - ya3) + bot * ya3
    return np.clip(out, 0, 255).astype(np.uint8)


# -- Preprocessing helpers (adapted from lol.ps pixels.ts) --

def binarize_white_text(image: np.ndarray, threshold: int = 150) -> np.ndarray:
    """White text extraction: pixel is white only if min(R,G,B) > threshold.
    Filters out gold hover shimmer where one channel is low."""
    if image.ndim == 2:
        return (image > threshold).astype(np.uint8) * 255
    rgb = image[:, :, :3]
    mask = np.min(rgb, axis=2) > threshold
    out = np.zeros(image.shape[:2], dtype=np.uint8)
    out[mask] = 255
    return out


def pad_white(image: np.ndarray, pad: int = 8) -> np.ndarray:
    """Add white padding around image for better OCR of cropped text."""
    if image.ndim == 2:
        return np.pad(image, pad, mode="constant", constant_values=255)
    return np.pad(image, ((pad, pad), (pad, pad), (0, 0)),
                  mode="constant", constant_values=255)


def fingerprint(image: np.ndarray, cols: int = 8, rows: int = 8) -> np.ndarray:
    """8x8 binary fingerprint from ink ratio per cell (from lol.ps pixels.ts).
    Returns flat bool array. Used to cache OCR results for unchanged regions."""
    if image.ndim == 3:
        gray = np.min(image[:, :, :3], axis=2)
    else:
        gray = image
    h, w = gray.shape
    fp = np.zeros(cols * rows, dtype=np.bool_)
    for r in range(rows):
        y0 = r * h // rows
        y1 = (r + 1) * h // rows
        for c in range(cols):
            x0 = c * w // cols
            x1 = (c + 1) * w // cols
            cell = gray[y0:y1, x0:x1]
            if cell.size > 0:
                fp[r * cols + c] = np.mean(cell) < 200
    return fp


def fingerprint_distance(a: np.ndarray, b: np.ndarray) -> float:
    """Normalized hamming distance between two fingerprints."""
    if a.shape != b.shape:
        return 1.0
    total = max(int(a.sum()) + int(b.sum()), 1)
    return int(np.sum(a != b)) / total


class PaddleRecognizer:
    """PP-OCRv5 Korean text recognizer using ONNX Runtime."""

    def __init__(self, model_dir: str):
        if ort is None:
            raise ImportError("onnxruntime 패키지가 필요합니다")
        model_path = os.path.join(model_dir, "korean_PP-OCRv5_mobile_rec.onnx")
        dict_path = os.path.join(model_dir, "ppocrv5_korean_dict.txt")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            model_path, sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name
        with open(dict_path, encoding="utf-8") as f:
            self.dictionary = [line.rstrip("\r\n") for line in f if line.rstrip("\r\n")]
        self._cache = {}
        self._cache_epoch = 0
        self._max_cache = 40

    def invalidate_cache(self):
        """Call on phase change to flush stale OCR results."""
        self._cache_epoch += 1
        self._cache.clear()

    def recognize(self, image: np.ndarray) -> tuple[str, float]:
        """Return (text, confidence) from an HxWx3 or HxWx4 uint8 image crop."""
        try:
            fp = fingerprint(image)
            fp_key = (self._cache_epoch, fp.tobytes())
            if fp_key in self._cache:
                return self._cache[fp_key]
            result = self._recognize_raw(image)
            if len(self._cache) >= self._max_cache:
                oldest = next(iter(self._cache))
                del self._cache[oldest]
            self._cache[fp_key] = result
            return result
        except Exception:
            return ("", 0.0)

    def recognize_multipass(self, image: np.ndarray) -> tuple[str, float]:
        """Multi-pass OCR with preprocessing variants (from lol.ps recognizer.ts).
        Tries raw -> binarized white -> padded, returns best confidence."""
        text, conf = self.recognize(image)
        if conf > 0.8:
            return text, conf
        try:
            bw = binarize_white_text(image)
            bw3 = np.stack([bw, bw, bw], axis=-1)
            t2, c2 = self._recognize_raw(bw3)
            if c2 > conf:
                text, conf = t2, c2
        except Exception:
            pass
        if conf > 0.8:
            return text, conf
        try:
            padded = pad_white(image, 8)
            t3, c3 = self._recognize_raw(padded)
            if c3 > conf:
                text, conf = t3, c3
        except Exception:
            pass
        return text, conf

    def _recognize_raw(self, image: np.ndarray) -> tuple[str, float]:
        tensor, _ = preprocess(image)
        outputs = self.session.run(None, {self.input_name: tensor})
        logits = outputs[0]
        return self._ctc_decode(logits)

    def _ctc_decode(self, logits: np.ndarray) -> tuple[str, float]:
        """CTC greedy decode: skip blanks (index 0) and consecutive duplicates."""
        raw = logits[0]
        if np.allclose(raw.sum(axis=-1), 1.0, atol=1e-2):
            probs = raw
        else:
            probs = _softmax(raw)
        indices = np.argmax(probs, axis=1)
        max_probs = np.max(probs, axis=1)
        chars = []
        confs = []
        prev = 0
        for step in range(len(indices)):
            idx = int(indices[step])
            if idx == 0 or idx == prev:
                prev = idx
                continue
            prev = idx
            dict_idx = idx - 1
            if 0 <= dict_idx < len(self.dictionary):
                chars.append(self.dictionary[dict_idx])
            else:
                chars.append(" ")
            confs.append(float(max_probs[step]))
        text = "".join(chars)
        confidence = float(np.mean(confs)) if confs else 0.0
        return (text, confidence)


def _softmax(x: np.ndarray) -> np.ndarray:
    """Row-wise softmax for 2D array."""
    e = np.exp(x - np.max(x, axis=-1, keepdims=True))
    return e / np.sum(e, axis=-1, keepdims=True)
