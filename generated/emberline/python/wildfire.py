"""Simultaneous wind-driven heat propagation for Emberline."""

try:
    import numpy as _np
except ImportError:
    _np = None

_KERNEL = "auto"
_TILE_ROWS = 32


def _scalar(heat, wind):
    h, w = len(heat), len(heat[0])
    out = [row.copy() for row in heat]
    for y, row in enumerate(heat):
        for x, v in enumerate(row):
            if v == -1:
                continue
            value = v + 1 if v >= 4 else max(0, v - 1)
            if y and heat[y - 1][x] >= 5:
                value += 4 if wind == 3 else 2
            if x and row[x - 1] >= 5:
                value += 4 if wind == 2 else 2
            if y + 1 < h and heat[y + 1][x] >= 5:
                value += 4 if wind == 1 else 2
            if x + 1 < w and row[x + 1] >= 5:
                value += 4 if wind == 4 else 2
            out[y][x] = min(9, value)
    return out


def _tiled(heat, wind):
    cells = _np.asarray(heat, dtype=_np.int32)
    burning = _np.pad((cells >= 5).astype(_np.int32), 1)
    out = _np.empty_like(cells)
    for y in range(0, len(cells), _TILE_ROWS):
        a = cells[y:y + _TILE_ROWS]
        b = burning[y:y + len(a) + 2]
        total = _np.where(a >= 4, a + 1, _np.maximum(0, a - 1))
        total += b[:-2, 1:-1] * (4 if wind == 3 else 2)
        total += b[2:, 1:-1] * (4 if wind == 1 else 2)
        total += b[1:-1, :-2] * (4 if wind == 2 else 2)
        total += b[1:-1, 2:] * (4 if wind == 4 else 2)
        out[y:y + len(a)] = _np.where(a == -1, -1, _np.minimum(9, total))
    return out.tolist()


def forecast(heat: list[list[int]], wind: int) -> list[list[int]]:
    if _KERNEL == "scalar" or (_KERNEL == "auto" and (_np is None or len(heat) * len(heat[0]) < 512)):
        return _scalar(heat, wind)
    if _np is None:
        raise RuntimeError("The tiled forecast needs NumPy")
    return _tiled(heat, wind)
