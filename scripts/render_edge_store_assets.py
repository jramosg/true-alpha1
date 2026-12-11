#!/usr/bin/env python3
"""Compose the Edge Connect IQ Store screen images from real simulator
captures (store/edge/*.png, made with scripts/screenshots.sh and RAW_OUT).

Each capture is enlarged with Lanczos onto a 720x720 canvas, with one factual
caption and a footnote saying that it is a simulator capture fed by the debug
replay (synthetic RR and power), as the upload guide requires. Output: opaque
RGB JPG under 150 KB, store/screen_<n>_edge_*.jpg.

  python3 scripts/render_edge_store_assets.py

Needs Pillow.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "store" / "edge"
OUT = ROOT / "store"
FONTS = ["/System/Library/Fonts/Helvetica.ttc",
         "/System/Library/Fonts/Supplemental/Arial.ttf"]
BG = (14, 17, 22)
LIMIT = 150 * 1024

SHOTS = [
    ("screen_6_edge_bike_aerobic.jpg", "edge840-1_Field-bike.png",
     "Edge 840: 8-field cockpit (α1, W 3s, HR, Lap W, RPM)"),
    ("screen_7_edge_bike_threshold.jpg", "edge540-1_Field-bike-ana.png",
     "α1 below 0.50 turns red (ANA zone)"),
    ("screen_8_edge_bike_quality_gate.jpg", "edge540-1_Field-bike-artifacts.png",
     "Artifacts 17%: α1 is hidden, power stays"),
    ("screen_9_edge_bike_two_fields.jpg", "edge540-2_Fields-bike.png",
     "Two data fields stacked on one Edge page"),
]


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def centered(d, y, text, f, fill):
    w = d.textlength(text, font=f)
    d.text(((720 - w) / 2, y), text, font=f, fill=fill)


def main():
    for name, src, caption in SHOTS:
        shot = Image.open(SRC / src).convert("RGB")
        scale = 1.75
        shot = shot.resize((round(shot.width * scale), round(shot.height * scale)),
                           Image.LANCZOS)
        canvas = Image.new("RGB", (720, 720), BG)
        d = ImageDraw.Draw(canvas)
        centered(d, 22, caption, font(26), (236, 240, 245))
        x, y = (720 - shot.width) // 2, 70
        d.rectangle((x - 6, y - 6, x + shot.width + 5, y + shot.height + 5),
                    outline=(60, 66, 76), width=3)
        canvas.paste(shot, (x, y))
        centered(d, 690, "Connect IQ simulator capture, replayed test data",
                 font(15), (140, 148, 160))
        out = OUT / name
        q = 90
        while True:
            canvas.save(out, "JPEG", quality=q, optimize=True)
            if out.stat().st_size <= LIMIT or q <= 40:
                break
            q -= 5
        print(out.name, canvas.size, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
