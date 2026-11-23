"""App icons, drawn in pure Python at runtime.

The repo allows no binary files except licensed exercise images, so the PNG icons that iOS
and the web app manifest need are rendered on demand (a lime stretching figure on charcoal)
and cached in memory.
"""

from __future__ import annotations

import math
import struct
import zlib
from functools import lru_cache

BG = (20, 20, 20)
FG = (182, 242, 58)

# Shapes in a unit square: capsules (x0, y0, x1, y1, radius) and the head circle.
CAPSULES = [
    (0.50, 0.40, 0.50, 0.60, 0.060),  # torso
    (0.50, 0.42, 0.30, 0.20, 0.040),  # arms reaching up
    (0.50, 0.42, 0.70, 0.20, 0.040),
    (0.50, 0.60, 0.36, 0.84, 0.045),  # legs
    (0.50, 0.60, 0.64, 0.84, 0.045),
]
HEAD = (0.50, 0.29, 0.070)
CORNER = 0.0  # full-bleed square; iOS and launchers apply their own mask


def _seg_dist(px, py, x0, y0, x1, y1):
    dx, dy = x1 - x0, y1 - y0
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def _coverage(px, py, aa):
    d = math.hypot(px - HEAD[0], py - HEAD[1]) - HEAD[2]
    for x0, y0, x1, y1, r in CAPSULES:
        d = min(d, _seg_dist(px, py, x0, y0, x1, y1) - r)
    return max(0.0, min(1.0, 0.5 - d / aa))


def _png(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + row for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


@lru_cache(maxsize=8)
def icon_png(size: int) -> bytes:
    if not 16 <= size <= 1024:
        raise ValueError("icon size out of range")
    aa = 1.2 / size
    rows = []
    for y in range(size):
        py = (y + 0.5) / size
        row = bytearray()
        for x in range(size):
            px = (x + 0.5) / size
            c = _coverage(px, py, aa)
            row += bytes(round(BG[i] + (FG[i] - BG[i]) * c) for i in range(3))
        rows.append(bytes(row))
    return _png(size, size, rows)
