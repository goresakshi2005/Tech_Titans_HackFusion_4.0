"""Comparing two photos by their pixels (docs/DECISIONS.md #183). Plain arithmetic with numpy: no AI, no network.

A photo is reduced to a small grey picture, its fingerprint. Two fingerprints are laid over each other at several
sizes and positions. Where they line up, the picture is cut into blocks: if every block agrees, one photo is a copy
of the other (the whole of it, or a cropped part); if most blocks agree and some clearly do not, it is the same view
with something changed in it."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image

SIDE = 128  # longest side of a fingerprint, in pixels
SCALES = tuple(round(s, 2) for s in np.linspace(1.0, 0.35, 14))
ROUGHLY = 0.60  # worth a closer look at the exact size
ALIGNED = 0.85  # correlation from which two pictures count as showing the same view
BLOCK = 8
SURE = 0.95  # correlation needed before anything is said about a copy, a cut-out or a change
IDENTICAL = 6.0  # two whole frames whose worst block differs by less than this (of 255) are one picture
ALIKE = 14.0  # 95% of the blocks differ by less than this: the same picture, or the same view
PATCH = 13.0  # in a cut-out part, a block differing by at least this much ...
STANDS_OUT = 25.0  # ... and by this many times the middle block is a real change, not resizing noise
NEAR = 6  # two dhash values this close (of 64 bits) are worth a full comparison
WHERE = (("upper", "middle", "lower"), ("left", "centre", "right"))


def fingerprint(picture: Image.Image) -> bytes:
    """Two bytes of size, then the grey pixels. About 12 KB; nothing of the camera's data is in it."""
    grey = picture.convert("L")
    grey.thumbnail((SIDE, SIDE), Image.LANCZOS)
    return bytes(grey.size) + grey.tobytes()


def pixels(print_: bytes) -> np.ndarray:
    w, h = print_[0], print_[1]
    return np.frombuffer(print_, dtype=np.uint8, offset=2).reshape(h, w).astype(np.float32)


def has_detail(print_: bytes) -> bool:
    """False for a picture with nothing in it (one flat colour): it would "match" every other such picture."""
    return float(pixels(print_).std()) >= 4.0


def quality(picture: Image.Image) -> dict:
    """How sharp and how bright the photo is. A blurred or dark photo proves nothing either way."""
    g = np.asarray(picture.convert("L").resize((256, 256), Image.BILINEAR), dtype=np.float32)
    edges = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return {"sharpness": round(float(edges.var()), 1), "brightness": round(float(g.mean()), 1)}


def _resize(a: np.ndarray, w: int, h: int) -> np.ndarray:
    return np.asarray(Image.fromarray(a.astype(np.uint8)).resize((w, h), Image.BILINEAR), dtype=np.float32)


def _window_sums(a: np.ndarray, h: int, w: int) -> np.ndarray:
    """The sum of every h x w window of `a`, from a table of running sums."""
    table = np.pad(a, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    return table[h:, w:] - table[:-h, w:] - table[h:, :-w] + table[:-h, :-w]


def _best_place(part: np.ndarray, whole: np.ndarray) -> tuple[float, int, int]:
    """Where `part` fits best inside `whole`, by normalised cross-correlation. Returns (score, x, y)."""
    h, w = part.shape
    centred = part - part.mean()
    norm = float(np.sqrt((centred ** 2).sum()))
    if norm < 1e-3:
        return 0.0, 0, 0
    shape = (whole.shape[0] + h - 1, whole.shape[1] + w - 1)
    cross = np.fft.irfft2(np.fft.rfft2(whole, shape) * np.fft.rfft2(centred[::-1, ::-1], shape), shape)[h - 1:whole.shape[0], w - 1:whole.shape[1]]
    spread = _window_sums(whole ** 2, h, w) - _window_sums(whole, h, w) ** 2 / (h * w)
    score = cross / (np.sqrt(np.maximum(spread, 1e-3)) * norm)
    score[spread < 1.0] = 0.0  # a flat patch of sky or wall matches anything
    y, x = np.unravel_index(int(np.argmax(score)), score.shape)
    return float(score[y, x]), int(x), int(y)


def _smooth(a: np.ndarray) -> np.ndarray:
    """Each pixel becomes the mean of the 5 x 5 around it."""
    k = 5
    padded = np.pad(a, k // 2, mode="edge")
    return _window_sums(padded, k, k) / (k * k)


def _blocks(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Mean difference per block, after bringing both to the same brightness and contrast."""
    a = (a - a.mean()) / max(float(a.std()), 1.0)
    b = (b - b.mean()) / max(float(b.std()), 1.0)
    # Smoothed first: resizing leaves fine speckle everywhere, a real change is a patch that stays after smoothing.
    a, b = _smooth(a), _smooth(b)
    diff = np.abs(a - b) * 50.0  # back to roughly the 0..255 scale of an ordinary photo
    rows, cols = max(1, diff.shape[0] // BLOCK), max(1, diff.shape[1] // BLOCK)
    return np.array([[diff[r * diff.shape[0] // rows:(r + 1) * diff.shape[0] // rows, c * diff.shape[1] // cols:(c + 1) * diff.shape[1] // cols].mean()
                      for c in range(cols)] for r in range(rows)])


def _fit(part: np.ndarray, whole: np.ndarray) -> dict | None:
    """The best way to lay `part` over `whole`, trying `part` at several sizes. None if it never lines up."""
    best = None

    def attempt(scale: float) -> None:
        nonlocal best
        w = max(BLOCK * 2, round(whole.shape[1] * scale))
        h = max(BLOCK * 2, round(w * part.shape[0] / part.shape[1]))
        if h > whole.shape[0]:  # a taller part: let its height fill the whole instead
            h = max(BLOCK * 2, round(whole.shape[0] * scale))
            w = max(BLOCK * 2, round(h * part.shape[1] / part.shape[0]))
        if h > whole.shape[0] or w > whole.shape[1]:
            return
        small = _resize(part, w, h)
        score, x, y = _best_place(small, whole)
        if best is None or score > best["score"]:
            best = {"score": score, "scale": scale, "x": x, "y": y, "w": w, "h": h, "small": small}

    for scale in SCALES:
        attempt(scale)
    if best is None or best["score"] < ROUGHLY:
        return None
    for step in (-0.04, -0.03, -0.02, -0.01, 0.01, 0.02, 0.03, 0.04):  # the exact size, around the best rough one
        attempt(min(1.0, best["scale"] + step))
    if best["score"] < ALIGNED:
        return None
    region = whole[best["y"]:best["y"] + best["h"], best["x"]:best["x"] + best["w"]]
    best["blocks"] = _blocks(best.pop("small"), region)
    best["covers"] = best["w"] * best["h"] / (whole.shape[0] * whole.shape[1])
    return best


def compare(new: bytes, old: bytes) -> dict:
    """How the new photo relates to an older one.

    relation: `copy` (the same picture), `crop` (the new one is a cut-out part of the old one), `contains` (the old
    one is a cut-out part of the new one), `same_view` (same place from the same spot, with a visible change) or
    `different` (they do not line up; that alone says nothing about where either was taken)."""
    a, b = pixels(new), pixels(old)
    fits = [(f, kind) for f, kind in ((_fit(a, b), "crop"), (_fit(b, a), "contains")) if f]
    if not fits:
        return {"relation": "different", "score": 0.0}
    fit, kind = max(fits, key=lambda f: f[0]["score"])
    blocks = fit["blocks"]
    middle, usual, most = max(float(np.median(blocks)), 0.5), float(np.percentile(blocks, 95)), float(blocks.max())
    out = {"score": round(fit["score"], 2), "covers": round(fit["covers"], 2)}
    whole = fit["covers"] > 0.85  # the two frames lie on each other; otherwise one is a part of the other
    if whole and most < IDENTICAL:
        return out | {"relation": "copy"}
    sure = fit["score"] >= SURE
    if sure and ((whole and usual < ALIKE) or (most >= PATCH and most >= STANDS_OUT * middle)):
        # Alike nearly everywhere, with a patch that clearly is not: the same view, and something in it changed.
        changed = blocks > 0.6 * most
        rows, cols = np.nonzero(changed)
        where = f"{WHERE[0][min(2, int(rows.mean() * 3 / blocks.shape[0]))]} {WHERE[1][min(2, int(cols.mean() * 3 / blocks.shape[1]))]}"
        return out | {"relation": "same_view", "changed_share": round(float(changed.mean()), 2), "changed_where": where}
    if sure and not whole and usual < ALIKE:
        return out | {"relation": kind}
    return {"relation": "different", "score": out["score"]}  # lined up loosely, but differs all over


def dhash(print_: bytes) -> str:
    """A 64-bit summary of the whole picture, as 16 hex digits: the quick first test for a reused photo."""
    small = _resize(pixels(print_), 9, 8)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def distance(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def open_fingerprint(content: bytes) -> bytes:
    return fingerprint(Image.open(io.BytesIO(content)))
