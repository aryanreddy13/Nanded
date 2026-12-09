"""Difference hash (dHash) for evidence-photo near-duplicate checks (closure verification).

Works on numpy arrays; Pillow (optional) is only needed to open image files. 64-bit hash: resize to
9x8 grayscale, compare horizontally adjacent pixels. Results are recommendations (RULE-7), and raw
images never leave the evidence store (RULE-6)."""
from pathlib import Path

import numpy as np

HASH_SIZE = 8
NEAR_DUPLICATE_BITS = 10


def _gray(img: np.ndarray) -> np.ndarray:
    a = np.asarray(img, dtype=float)
    if a.ndim == 3:
        a = a[..., :3] @ np.array([0.299, 0.587, 0.114]) if a.shape[-1] >= 3 else a[..., 0]
    if a.ndim != 2 or min(a.shape) < 1:
        raise ValueError("expected a non-empty 2-D grayscale or 3-D colour image")
    return a


def _resize_area(a: np.ndarray, rows: int, cols: int) -> np.ndarray:
    """Area-average resize (box filter) to rows x cols."""
    r_edges = np.linspace(0, a.shape[0], rows + 1)
    c_edges = np.linspace(0, a.shape[1], cols + 1)
    out = np.empty((rows, cols))
    for i in range(rows):
        r0, r1 = int(r_edges[i]), max(int(r_edges[i]) + 1, int(np.ceil(r_edges[i + 1])))
        for j in range(cols):
            c0, c1 = int(c_edges[j]), max(int(c_edges[j]) + 1, int(np.ceil(c_edges[j + 1])))
            out[i, j] = a[r0:r1, c0:c1].mean()
    return out


def dhash(img, size: int = HASH_SIZE) -> int:
    small = _resize_area(_gray(img), size, size + 1)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return int(sum(1 << i for i, b in enumerate(bits) if b))


def dhash_file(path: Path, size: int = HASH_SIZE) -> int:
    from PIL import Image  # optional dependency

    with Image.open(path) as im:
        return dhash(np.asarray(im.convert("L")), size)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def is_near_duplicate(a: int, b: int, max_bits: int = NEAR_DUPLICATE_BITS) -> bool:
    return hamming(a, b) <= max_bits
