#!/usr/bin/env python3
"""Shrink a simulator screen capture for docs/img: resize to SIZE px, mask
the corners of a round display and quantise to 48 colours (small PNG).

  crop_shot.py in.png out.png [size] [round]

Needs Pillow.
"""
import sys

from PIL import Image, ImageDraw


def main():
    src, out = sys.argv[1], sys.argv[2]
    size = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 300
    rnd = "round" in sys.argv[3:]
    im = Image.open(src).convert("RGB")
    w, h = im.size
    sc = size / max(w, h)
    im = im.resize((round(w * sc), round(h * sc)), Image.LANCZOS)
    if rnd:
        big = size * 4
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
        mask = mask.resize((size, size), Image.LANCZOS)
        bg = Image.new("RGB", (size, size), (255, 255, 255))
        bg.paste(im, (0, 0), mask)
        im = bg
    im = im.quantize(colors=48, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    im.save(out, optimize=True)


if __name__ == "__main__":
    main()
