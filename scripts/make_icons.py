#!/usr/bin/env python3
"""Render the launcher icon (a falling alpha1 curve) at every size needed.

stdlib only. Writes resources/drawables/launcher_icon.png (40x40) and, for
each other launcher size used by the target devices, a
resources-icon<N>/drawables/ folder that monkey.jungle points those devices
at (see scripts/gen_products.py --write). Run after gen_products.py --write.
"""

import math
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_products

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BG = (11, 22, 32)
GRID = (52, 66, 80)
# Polyline in unit square, y down: alpha1 falling as intensity rises.
CURVE = [(0.14, 0.26), (0.30, 0.30), (0.46, 0.42), (0.60, 0.58),
         (0.76, 0.70), (0.88, 0.80)]
GREEN, AMBER, RED = (46, 204, 113), (255, 176, 32), (231, 76, 60)


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def colour_at(x):
    return lerp(GREEN, AMBER, x / 0.5) if x < 0.5 else lerp(
        AMBER, RED, min(1.0, (x - 0.5) / 0.4))


def seg_dist(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy), t


def render(n):
    rows = []
    half = max(0.045, 1.6 / n)
    for j in range(n):
        row = bytearray([0])
        for i in range(n):
            x, y = (i + 0.5) / n, (j + 0.5) / n
            col = BG
            for gy in (0.38, 0.62):  # VT1 / VT2 reference lines
                if abs(y - gy) < 0.5 / n + 0.008:
                    col = lerp(col, GRID, 1.0)
            best, bt, bk = 9.0, 0.0, 0
            for k in range(len(CURVE) - 1):
                d, t = seg_dist(x, y, CURVE[k], CURVE[k + 1])
                if d < best:
                    best, bt, bk = d, t, k
            if best < half + 0.5 / n:
                cov = max(0.0, min(1.0, (half - best) * n + 0.5))
                cx = CURVE[bk][0] + (CURVE[bk + 1][0] - CURVE[bk][0]) * bt
                col = lerp(col, colour_at(cx), cov)
            row += bytes(int(round(c)) for c in col) + b"\xff"
        rows.append(bytes(row))
    return rows


def png(n):
    raw = b"".join(render(n))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


DRAWABLES = ('<resources>\n    <drawables>\n        <bitmap id="LauncherIcon" '
             'filename="launcher_icon.png"/>\n    </drawables>\n</resources>\n')


def write(n, folder):
    d = os.path.join(ROOT, folder, "drawables")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "launcher_icon.png"), "wb").write(png(n))
    open(os.path.join(d, "drawables.xml"), "w").write(DRAWABLES)


if __name__ == "__main__":
    write(gen_products.BASE_ICON, "resources")
    sizes = sorted(set(gen_products.icon_sizes().values()))
    for size in sizes:
        write(size, f"resources-icon{size}")
    print(f"icons written: {gen_products.BASE_ICON}, {sizes}")
