#!/usr/bin/env python3
"""Render Garmin Connect IQ Store assets for TrueAlpha1 into store/.

Generates standalone HTML/SVG scenes, renders them at 2x via headless Google
Chrome, downsamples with Lanczos to exact Garmin Store dimensions, strips alpha
(opaque RGB sRGB), and compresses strictly within Garmin Connect IQ limits:

  - cover_500x500.png              : 500x500   RGB PNG   (< 280 KB; limit 300 KB)
  - hero_en_1440x720.png           : 1440x720  RGB PNG   (< 1.5 MB; limit 2 MB)
  - hero_es_1440x720.png           : 1440x720  RGB PNG   (< 1.5 MB; limit 2 MB)
  - screen_1_aerobic_live.*        : 720x720   RGB PNG/JPG (< 140 KB; limit 150 KB)
  - screen_2_thresholds_step_test.*: 720x720   RGB PNG/JPG (< 140 KB; limit 150 KB)
  - screen_3_honest_quality_gate.* : 720x720   RGB PNG/JPG (< 140 KB; limit 150 KB)
  - screen_4_adaptive_layouts.*    : 720x720   RGB PNG/JPG (< 140 KB; limit 150 KB)
  - screen_5_fit_audit_dual_radio.*: 720x720   RGB PNG/JPG (< 140 KB; limit 150 KB)
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
STORE_DIR = ROOT / "store"
CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

COVER_MAX_BYTES = 280 * 1024
HERO_MAX_BYTES = 1500 * 1024
SCREEN_MAX_BYTES = 140 * 1024

# Authentic TrueAlpha1 palette from source/Layouts.mc
DARK_COLORS = {
    "bg": "#040609",
    "fg": "#FFFFFF",
    "muted": "#9E9E9E",
    "grid": "#4B5563",
    "green": "#00E676",
    "amber": "#FFB300",
    "red": "#FF5252",
    "grey": "#9E9E9E",
}

LIGHT_COLORS = {
    "bg": "#F7F9FA",
    "fg": "#0B0F14",
    "muted": "#707070",
    "grid": "#94A3B8",
    "green": "#008F3C",
    "amber": "#C77700",
    "red": "#D32F2F",
    "grey": "#707070",
}

BASE_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body {
  width: 100%;
  height: 100%;
  overflow: hidden;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Helvetica Neue", Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
  text-rendering: geometricPrecision;
  font-variant-numeric: tabular-nums;
  background: #070E17;
  color: #F8FAFC;
}
.canvas {
  position: relative;
  width: 100%;
  height: 100%;
  background:
    radial-gradient(ellipse 85% 75% at 72% 45%, rgba(0, 230, 118, 0.10) 0%, rgba(15, 30, 46, 0.0) 65%),
    radial-gradient(ellipse 65% 65% at 15% 85%, rgba(255, 179, 0, 0.06) 0%, rgba(15, 30, 46, 0.0) 60%),
    linear-gradient(145deg, #070E17 0%, #0C1826 55%, #0F1E2E 100%);
  overflow: hidden;
}
.grid-overlay {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(to right, rgba(148, 163, 184, 0.055) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(148, 163, 184, 0.055) 1px, transparent 1px);
  background-size: 36px 36px;
  mask-image: radial-gradient(circle at 50% 50%, rgba(0,0,0,0.95) 25%, rgba(0,0,0,0.25) 100%);
  -webkit-mask-image: radial-gradient(circle at 50% 50%, rgba(0,0,0,0.95) 25%, rgba(0,0,0,0.25) 100%);
  pointer-events: none;
}
"""


def color_for(val: float, palette: dict[str, str], vt1: float = 0.75, vt2: float = 0.50) -> str:
    if val >= vt1:
        return palette["green"]
    if val >= vt2:
        return palette["amber"]
    return palette["red"]


def trend_svg(cx: float, cy: float, size: float, direction: int, color: str, stroke_w: float = 2.4) -> str:
    """Crisp vector trend glyph matching Layouts.drawTrend."""
    r = size
    if direction > 0:
        return (
            f'<g stroke="{color}" stroke-width="{stroke_w}" stroke-linecap="round" '
            f'stroke-linejoin="round" fill="none">'
            f'<line x1="{cx:.1f}" y1="{cy + r:.1f}" x2="{cx:.1f}" y2="{cy - r:.1f}"/>'
            f'<polyline points="{cx - r * 0.78:.1f},{cy - r * 0.15:.1f} {cx:.1f},{cy - r:.1f} {cx + r * 0.78:.1f},{cy - r * 0.15:.1f}"/>'
            f'</g>'
        )
    if direction < 0:
        return (
            f'<g stroke="{color}" stroke-width="{stroke_w}" stroke-linecap="round" '
            f'stroke-linejoin="round" fill="none">'
            f'<line x1="{cx:.1f}" y1="{cy - r:.1f}" x2="{cx:.1f}" y2="{cy + r:.1f}"/>'
            f'<polyline points="{cx - r * 0.78:.1f},{cy + r * 0.15:.1f} {cx:.1f},{cy + r:.1f} {cx + r * 0.78:.1f},{cy + r * 0.15:.1f}"/>'
            f'</g>'
        )
    return (
        f'<line x1="{cx - r * 0.9:.1f}" y1="{cy:.1f}" x2="{cx + r * 0.9:.1f}" y2="{cy:.1f}" '
        f'stroke="{color}" stroke-width="{stroke_w}" stroke-linecap="round"/>'
    )


def sparkline_svg(
    samples: Iterable[float | None],
    x: float,
    y: float,
    w: float,
    h: float,
    palette: dict[str, str],
    vt1: float = 0.75,
    vt2: float = 0.50,
    show_labels: bool = True,
    stroke_w: float = 2.6,
) -> str:
    """Render 10-minute color-coded sparkline with 0.75 / 0.50 lines."""
    pts = list(samples)
    smin, smax = 0.20, 1.40
    span = smax - smin
    lbl_w = 34.0 if show_labels else 0.0
    pw = w - lbl_w
    out: list[str] = []

    def y_of(v: float) -> float:
        vv = max(smin, min(smax, v))
        return y + h - ((vv - smin) / span) * h

    for ref in (vt1, vt2):
        ry = y_of(ref)
        out.append(
            f'<line x1="{x:.1f}" y1="{ry:.1f}" x2="{x + pw:.1f}" y2="{ry:.1f}" '
            f'stroke="{palette["grid"]}" stroke-width="1.2" stroke-opacity="0.78"/>'
        )
        if show_labels:
            out.append(
                f'<text x="{x + pw + 5:.1f}" y="{ry + 3.5:.1f}" '
                f'fill="{palette["muted"]}" font-size="11.5" font-weight="600">{ref:.2f}</text>'
            )

    n = max(2, len(pts))
    dx = pw / (n - 1)
    prev_x: float | None = None
    prev_y: float | None = None
    for i, val in enumerate(pts):
        if val is None or val < 0:
            prev_x = None
            prev_y = None
            continue
        px = x + i * dx
        py = y_of(val)
        col = color_for(val, palette, vt1, vt2)
        if prev_x is not None and prev_y is not None:
            out.append(
                f'<line x1="{prev_x:.1f}" y1="{prev_y:.1f}" x2="{px:.1f}" y2="{py:.1f}" '
                f'stroke="{col}" stroke-width="{stroke_w:.1f}" stroke-linecap="round"/>'
            )
        else:
            out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{stroke_w * 0.5:.1f}" fill="{col}"/>')
        prev_x, prev_y = px, py

    return "\n".join(out)


def render_large_screen_content(
    cx: float,
    cy: float,
    r: float,
    alpha_str: str,
    zone_str: str,
    trend: int,
    hr_str: str,
    pace_str: str,
    pace_unit: str,
    row2_left: str,
    row2_right: str,
    spark_samples: list[float | None],
    valid: bool = True,
    alpha_val: float = 0.86,
    palette: dict[str, str] = DARK_COLORS,
    rect_box: tuple[float, float, float, float] | None = None,
) -> str:
    """Render TrueAlpha1 Large layout (Layouts.drawL) inside round or rect screen."""
    if rect_box is not None:
        bx, by, bw, bh = rect_box
        top_y = by + bh * 0.21
        val_size = bh * 0.21
        zone_size = bh * 0.082
        r1_y = by + bh * 0.45
        r2_y = by + bh * 0.59
        row_size = bh * 0.082
        sx, sy, sw, sh = bx + bw * 0.09, by + bh * 0.69, bw * 0.82, bh * 0.22
        col_dx = bw * 0.24
    else:
        top_y = cy - r * 0.44
        val_size = r * 0.36
        zone_size = r * 0.135
        r1_y = cy - r * 0.04
        r2_y = cy + r * 0.17
        row_size = r * 0.132
        sx, sy, sw, sh = cx - r * 0.62, cy + r * 0.31, r * 1.24, r * 0.38
        col_dx = r * 0.35

    ink = color_for(alpha_val, palette) if valid else palette["grey"]
    parts: list[str] = []

    if valid:
        # Center value + zone + trend arrow to the right (matches Layouts.drawL)
        val_x = cx - r * 0.16 if rect_box is None else cx - rect_box[2] * 0.17
        zone_x = cx + r * 0.42 if rect_box is None else cx + rect_box[2] * 0.24
        parts.append(
            f'<text x="{val_x:.1f}" y="{top_y:.1f}" text-anchor="middle" dominant-baseline="central" '
            f'fill="{ink}" font-size="{val_size:.1f}" font-weight="700" letter-spacing="-1.2">{alpha_str}</text>'
        )
        parts.append(
            f'<text x="{zone_x:.1f}" y="{top_y:.1f}" text-anchor="middle" dominant-baseline="central" '
            f'fill="{ink}" font-size="{zone_size:.1f}" font-weight="700">{zone_str}</text>'
        )
        arrow_x = zone_x + (r * 0.24 if len(zone_str) <= 3 else r * 0.28)
        if rect_box is not None:
            arrow_x = zone_x + rect_box[2] * 0.175
        parts.append(trend_svg(arrow_x, top_y, zone_size * 0.42, trend, ink, stroke_w=2.3))
    else:
        parts.append(
            f'<text x="{cx:.1f}" y="{top_y - r * 0.10:.1f}" text-anchor="middle" dominant-baseline="central" '
            f'fill="{ink}" font-size="{val_size * 0.90:.1f}" font-weight="700">{alpha_str}</text>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{top_y + r * 0.15:.1f}" text-anchor="middle" dominant-baseline="central" '
            f'fill="{ink}" font-size="{zone_size * 1.08:.1f}" font-weight="600">{zone_str}</text>'
        )

    # Row 1: HR & Pace
    parts.append(
        f'<text x="{cx - col_dx:.1f}" y="{r1_y:.1f}" text-anchor="middle" dominant-baseline="central" '
        f'fill="{palette["fg"]}" font-size="{row_size:.1f}" font-weight="600">{hr_str} bpm</text>'
    )
    parts.append(
        f'<text x="{cx + col_dx:.1f}" y="{r1_y:.1f}" text-anchor="middle" dominant-baseline="central" '
        f'fill="{palette["fg"]}" font-size="{row_size:.1f}" font-weight="600">{pace_str} {pace_unit}</text>'
    )
    # Row 2: Art % & Lap alpha1
    parts.append(
        f'<text x="{cx - col_dx:.1f}" y="{r2_y:.1f}" text-anchor="middle" dominant-baseline="central" '
        f'fill="{palette["fg"]}" font-size="{row_size:.1f}" font-weight="600">{row2_left}</text>'
    )
    parts.append(
        f'<text x="{cx + col_dx:.1f}" y="{r2_y:.1f}" text-anchor="middle" dominant-baseline="central" '
        f'fill="{palette["fg"]}" font-size="{row_size:.1f}" font-weight="600">{row2_right}</text>'
    )

    parts.append(
        sparkline_svg(
            spark_samples,
            sx,
            sy,
            sw,
            sh,
            palette,
            show_labels=(sw >= 135),
            stroke_w=3.0 if rect_box is None else 2.6,
        )
    )
    return "\n".join(parts)


def render_medium_mip_content(cx: float, cy: float, r: float) -> str:
    """Light MIP Fenix 7 Pro showing 3-field layout with TrueAlpha1 Medium in middle."""
    p = LIGHT_COLORS
    ink = p["green"]
    y_top_div = cy - r * 0.34
    y_bot_div = cy + r * 0.34
    x1 = cx - r * 0.88
    x2 = cx + r * 0.88

    parts = [
        # Subtle Garmin 3-field divider lines
        f'<line x1="{x1:.1f}" y1="{y_top_div:.1f}" x2="{x2:.1f}" y2="{y_top_div:.1f}" stroke="#CBD5E1" stroke-width="1.6"/>',
        f'<line x1="{x1:.1f}" y1="{y_bot_div:.1f}" x2="{x2:.1f}" y2="{y_bot_div:.1f}" stroke="#CBD5E1" stroke-width="1.6"/>',
        # Top slot: Timer
        f'<text x="{cx:.1f}" y="{cy - r * 0.68:.1f}" text-anchor="middle" fill="{p["muted"]}" font-size="{r * 0.115:.1f}" font-weight="700" letter-spacing="0.8">TIMER</text>',
        f'<text x="{cx:.1f}" y="{cy - r * 0.48:.1f}" text-anchor="middle" fill="{p["fg"]}" font-size="{r * 0.21:.1f}" font-weight="700">38:14</text>',
        # Middle slot: TrueAlpha1 wide M layout (alpha1 46%, HR 27%, Pace 27%)
        f'<text x="{cx - r * 0.47:.1f}" y="{cy - r * 0.08:.1f}" text-anchor="middle" dominant-baseline="central" fill="{ink}" font-size="{r * 0.26:.1f}" font-weight="800">0.89</text>',
        f'<text x="{cx - r * 0.52:.1f}" y="{cy + r * 0.16:.1f}" text-anchor="middle" dominant-baseline="central" fill="{ink}" font-size="{r * 0.12:.1f}" font-weight="700">AER</text>',
        trend_svg(cx - r * 0.31, cy + r * 0.16, r * 0.045, 0, ink, stroke_w=2.0),
        f'<text x="{cx + r * 0.12:.1f}" y="{cy - r * 0.08:.1f}" text-anchor="middle" dominant-baseline="central" fill="{p["fg"]}" font-size="{r * 0.20:.1f}" font-weight="700">134</text>',
        f'<text x="{cx + r * 0.12:.1f}" y="{cy + r * 0.16:.1f}" text-anchor="middle" dominant-baseline="central" fill="{p["muted"]}" font-size="{r * 0.11:.1f}" font-weight="600">bpm</text>',
        f'<text x="{cx + r * 0.60:.1f}" y="{cy - r * 0.08:.1f}" text-anchor="middle" dominant-baseline="central" fill="{p["fg"]}" font-size="{r * 0.20:.1f}" font-weight="700">5:12</text>',
        f'<text x="{cx + r * 0.60:.1f}" y="{cy + r * 0.16:.1f}" text-anchor="middle" dominant-baseline="central" fill="{p["muted"]}" font-size="{r * 0.11:.1f}" font-weight="600">/km</text>',
        # Bottom slot: Distance
        f'<text x="{cx:.1f}" y="{cy + r * 0.50:.1f}" text-anchor="middle" fill="{p["muted"]}" font-size="{r * 0.115:.1f}" font-weight="700" letter-spacing="0.8">DISTANCE</text>',
        f'<text x="{cx:.1f}" y="{cy + r * 0.72:.1f}" text-anchor="middle" fill="{p["fg"]}" font-size="{r * 0.21:.1f}" font-weight="700">7.42 km</text>',
    ]
    return "\n".join(parts)


def render_small_grid_content(cx: float, cy: float, r: float) -> str:
    """Dark AMOLED Forerunner 965 6-field data screen with TrueAlpha1 Small cell."""
    p = DARK_COLORS
    ink = p["green"]
    y1 = cy - r * 0.37
    y2 = cy + r * 0.37
    x1 = cx - r * 0.92
    x2 = cx + r * 0.92

    parts = [
        # Grid dividers
        f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y1:.1f}" stroke="#2A3748" stroke-width="1.5"/>',
        f'<line x1="{x1:.1f}" y1="{y2:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#2A3748" stroke-width="1.5"/>',
        f'<line x1="{cx:.1f}" y1="{y1:.1f}" x2="{cx:.1f}" y2="{y2:.1f}" stroke="#2A3748" stroke-width="1.5"/>',
        # Top slot: Timer
        f'<text x="{cx:.1f}" y="{cy - r * 0.69:.1f}" text-anchor="middle" fill="{p["muted"]}" font-size="{r * 0.105:.1f}" font-weight="700" letter-spacing="0.8">TIMER</text>',
        f'<text x="{cx:.1f}" y="{cy - r * 0.49:.1f}" text-anchor="middle" fill="{p["fg"]}" font-size="{r * 0.21:.1f}" font-weight="700">42:18</text>',
        # Middle-left highlight cell: TrueAlpha1 Small layout
        f'<rect x="{cx - r * 0.95:.1f}" y="{y1 + 2:.1f}" width="{r * 0.93:.1f}" height="{(y2 - y1) - 4:.1f}" fill="rgba(0,230,118,0.10)"/>',
        f'<text x="{cx - r * 0.44:.1f}" y="{cy - r * 0.08:.1f}" text-anchor="middle" dominant-baseline="central" fill="{ink}" font-size="{r * 0.27:.1f}" font-weight="800">0.89</text>',
        f'<text x="{cx - r * 0.50:.1f}" y="{cy + r * 0.17:.1f}" text-anchor="middle" dominant-baseline="central" fill="{ink}" font-size="{r * 0.12:.1f}" font-weight="700">AER</text>',
        trend_svg(cx - r * 0.29, cy + r * 0.17, r * 0.045, 1, ink, stroke_w=2.0),
        # Middle-right cell: HR
        f'<text x="{cx + r * 0.44:.1f}" y="{cy - r * 0.16:.1f}" text-anchor="middle" dominant-baseline="central" fill="{p["muted"]}" font-size="{r * 0.10:.1f}" font-weight="700">HR</text>',
        f'<text x="{cx + r * 0.44:.1f}" y="{cy + r * 0.09:.1f}" text-anchor="middle" dominant-baseline="central" fill="{p["fg"]}" font-size="{r * 0.24:.1f}" font-weight="700">134</text>',
        # Bottom slot: Pace
        f'<text x="{cx:.1f}" y="{cy + r * 0.52:.1f}" text-anchor="middle" fill="{p["muted"]}" font-size="{r * 0.105:.1f}" font-weight="700" letter-spacing="0.8">PACE /KM</text>',
        f'<text x="{cx:.1f}" y="{cy + r * 0.74:.1f}" text-anchor="middle" fill="{p["fg"]}" font-size="{r * 0.21:.1f}" font-weight="700">5:08</text>',
    ]
    return "\n".join(parts)


def round_watch_svg(
    uid: str,
    width: int,
    height: int,
    screen_content_fn,
    light_screen: bool = False,
    bezel_accent: str = "#1E293B",
) -> str:
    """Render a photorealistic round Garmin sports watch SVG."""
    cx, cy = width / 2, height / 2
    outer_r = min(width, height) * 0.435
    bezel_r = outer_r * 0.935
    screen_r = outer_r * 0.805
    screen_bg = LIGHT_COLORS["bg"] if light_screen else DARK_COLORS["bg"]

    # Side buttons (3 left, 2 right) placed accurately along the case edge
    buttons_left = [-32, 0, 32]
    buttons_right = [-24, 24]
    btn_svg: list[str] = []
    for deg in buttons_left:
        rad = math.radians(180 + deg)
        bx = cx + math.cos(rad) * (outer_r + 3)
        by = cy + math.sin(rad) * (outer_r + 3)
        btn_svg.append(
            f'<g transform="translate({bx:.1f},{by:.1f}) rotate({deg})">'
            f'<rect x="-7" y="-10" width="10" height="20" rx="3" fill="url(#btnGrad-{uid})" stroke="#0B1118" stroke-width="1"/>'
            f'</g>'
        )
    for deg in buttons_right:
        rad = math.radians(deg)
        bx = cx + math.cos(rad) * (outer_r + 3)
        by = cy + math.sin(rad) * (outer_r + 3)
        btn_svg.append(
            f'<g transform="translate({bx:.1f},{by:.1f}) rotate({deg})">'
            f'<rect x="-3" y="-11" width="10" height="22" rx="3" fill="url(#btnGrad-{uid})" stroke="#0B1118" stroke-width="1"/>'
            f'</g>'
        )

    # 60 subtle bezel tick marks
    ticks_svg: list[str] = []
    for i in range(60):
        ang = math.radians(i * 6 - 90)
        is_major = (i % 5 == 0)
        r_in = screen_r + (bezel_r - screen_r) * (0.28 if is_major else 0.48)
        r_out = bezel_r - (bezel_r - screen_r) * 0.16
        x1 = cx + math.cos(ang) * r_in
        y1 = cy + math.sin(ang) * r_in
        x2 = cx + math.cos(ang) * r_out
        y2 = cy + math.sin(ang) * r_out
        op = "0.45" if is_major else "0.18"
        sw = "1.6" if is_major else "0.9"
        ticks_svg.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="#CBD5E1" stroke-opacity="{op}" stroke-width="{sw}"/>'
        )

    content = screen_content_fn(cx, cy, screen_r)

    return f"""
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <clipPath id="clip-{uid}">
      <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{screen_r:.1f}"/>
    </clipPath>
    <linearGradient id="caseGrad-{uid}" x1="15%" y1="10%" x2="85%" y2="90%">
      <stop offset="0%" stop-color="#3B4756"/>
      <stop offset="45%" stop-color="#1D2530"/>
      <stop offset="100%" stop-color="#0D1219"/>
    </linearGradient>
    <linearGradient id="bezelGrad-{uid}" x1="20%" y1="10%" x2="80%" y2="90%">
      <stop offset="0%" stop-color="#273240"/>
      <stop offset="50%" stop-color="{bezel_accent}"/>
      <stop offset="100%" stop-color="#0F151E"/>
    </linearGradient>
    <linearGradient id="btnGrad-{uid}" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#475569"/>
      <stop offset="50%" stop-color="#1E293B"/>
      <stop offset="100%" stop-color="#0F172A"/>
    </linearGradient>
    <linearGradient id="glassGrad-{uid}" x1="0%" y1="0%" x2="65%" y2="65%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.11"/>
      <stop offset="45%" stop-color="#FFFFFF" stop-opacity="0.02"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.0"/>
    </linearGradient>
    <filter id="shadow-{uid}" x="-20%" y="-20%" width="140%" height="145%">
      <feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000000" flood-opacity="0.62"/>
      <feDropShadow dx="0" dy="4" stdDeviation="5" flood-color="#000000" flood-opacity="0.45"/>
    </filter>
  </defs>

  <!-- Subtle top & bottom lug stubs -->
  <g fill="#141B24" stroke="#283444" stroke-width="1">
    <path d="M {cx - outer_r * 0.48:.1f} {cy - outer_r * 0.86:.1f} L {cx - outer_r * 0.42:.1f} {cy - outer_r * 1.07:.1f} L {cx + outer_r * 0.42:.1f} {cy - outer_r * 1.07:.1f} L {cx + outer_r * 0.48:.1f} {cy - outer_r * 0.86:.1f} Z"/>
    <path d="M {cx - outer_r * 0.48:.1f} {cy + outer_r * 0.86:.1f} L {cx - outer_r * 0.42:.1f} {cy + outer_r * 1.07:.1f} L {cx + outer_r * 0.42:.1f} {cy + outer_r * 1.07:.1f} L {cx + outer_r * 0.48:.1f} {cy + outer_r * 0.86:.1f} Z"/>
  </g>

  {"".join(btn_svg)}

  <g filter="url(#shadow-{uid})">
    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{outer_r:.1f}" fill="url(#caseGrad-{uid})" stroke="#475569" stroke-opacity="0.45" stroke-width="1.2"/>
    <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{bezel_r:.1f}" fill="url(#bezelGrad-{uid})" stroke="#0B1118" stroke-width="1.4"/>
  </g>

  {"".join(ticks_svg)}

  <!-- Inner polished ring -->
  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{screen_r + 2:.1f}" fill="none" stroke="#64748B" stroke-opacity="0.35" stroke-width="1.2"/>

  <!-- Display -->
  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{screen_r:.1f}" fill="{screen_bg}"/>
  <g clip-path="url(#clip-{uid})">
    {content}
    <!-- Subtle crystal reflection -->
    <path d="M {cx - screen_r:.1f} {cy:.1f} A {screen_r:.1f} {screen_r:.1f} 0 0 1 {cx + screen_r * 0.72:.1f} {cy - screen_r * 0.69:.1f} Q {cx - screen_r * 0.1:.1f} {cy - screen_r * 0.15:.1f} {cx - screen_r:.1f} {cy:.1f} Z" fill="url(#glassGrad-{uid})"/>
  </g>
</svg>
"""


def rect_watch_svg(
    uid: str,
    width: int,
    height: int,
    spark_samples: list[float | None],
) -> str:
    """Render a rectangular Garmin watch (Venu Sq 2 style) with Large TrueAlpha1 layout."""
    cx, cy = width / 2, height / 2
    cw, ch = width * 0.78, height * 0.82
    x0, y0 = cx - cw / 2, cy - ch / 2
    sw, sh = cw * 0.85, ch * 0.86
    sx, sy = cx - sw / 2, cy - sh / 2

    content = render_large_screen_content(
        cx=cx,
        cy=cy,
        r=sw * 0.5,
        alpha_str="0.86",
        zone_str="AER",
        trend=1,
        hr_str="138",
        pace_str="4:56",
        pace_unit="/km",
        row2_left="Art 0%",
        row2_right="Lap 0.88",
        spark_samples=spark_samples,
        valid=True,
        alpha_val=0.86,
        palette=DARK_COLORS,
        rect_box=(sx, sy, sw, sh),
    )

    return f"""
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <clipPath id="clip-{uid}">
      <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="20"/>
    </clipPath>
    <linearGradient id="rcase-{uid}" x1="10%" y1="0%" x2="90%" y2="100%">
      <stop offset="0%" stop-color="#475569"/>
      <stop offset="50%" stop-color="#1E293B"/>
      <stop offset="100%" stop-color="#0F172A"/>
    </linearGradient>
    <linearGradient id="rglass-{uid}" x1="0%" y1="0%" x2="65%" y2="65%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.10"/>
      <stop offset="55%" stop-color="#FFFFFF" stop-opacity="0.01"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.0"/>
    </linearGradient>
    <filter id="rshadow-{uid}" x="-20%" y="-20%" width="140%" height="145%">
      <feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000000" flood-opacity="0.62"/>
    </filter>
  </defs>

  <!-- Top & bottom strap stubs -->
  <rect x="{cx - cw * 0.34:.1f}" y="{y0 - 16:.1f}" width="{cw * 0.68:.1f}" height="20" rx="4" fill="#141B24" stroke="#283444" stroke-width="1"/>
  <rect x="{cx - cw * 0.34:.1f}" y="{y0 + ch - 4:.1f}" width="{cw * 0.68:.1f}" height="20" rx="4" fill="#141B24" stroke="#283444" stroke-width="1"/>

  <!-- Right side buttons -->
  <rect x="{x0 + cw - 2:.1f}" y="{cy - ch * 0.25:.1f}" width="7" height="24" rx="3" fill="#334155" stroke="#0F172A"/>
  <rect x="{x0 + cw - 2:.1f}" y="{cy + ch * 0.12:.1f}" width="7" height="24" rx="3" fill="#334155" stroke="#0F172A"/>

  <g filter="url(#rshadow-{uid})">
    <rect x="{x0:.1f}" y="{y0:.1f}" width="{cw:.1f}" height="{ch:.1f}" rx="30" fill="url(#rcase-{uid})" stroke="#64748B" stroke-opacity="0.4" stroke-width="1.3"/>
    <rect x="{x0 + 4:.1f}" y="{y0 + 4:.1f}" width="{cw - 8:.1f}" height="{ch - 8:.1f}" rx="27" fill="#0A0F16"/>
  </g>

  <rect x="{sx:.1f}" y="{sy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="20" fill="{DARK_COLORS['bg']}" stroke="#334155" stroke-width="1"/>
  <g clip-path="url(#clip-{uid})">
    {content}
    <path d="M {sx:.1f} {sy:.1f} L {sx + sw:.1f} {sy:.1f} L {sx + sw * 0.35:.1f} {sy + sh * 0.55:.1f} L {sx:.1f} {sy + sh * 0.72:.1f} Z" fill="url(#rglass-{uid})"/>
  </g>
</svg>
"""


def build_cover_html() -> str:
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><style>{BASE_CSS}
.cover {{
  width: 500px;
  height: 500px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: radial-gradient(circle at 50% 48%, #152C44 0%, #0C1B2B 58%, #08121D 100%);
}}
</style></head>
<body>
<div class="cover">
  <svg xmlns="http://www.w3.org/2000/svg" width="500" height="500" viewBox="0 0 500 500">
    <defs>
      <linearGradient id="curveGrad" x1="82" y1="150" x2="412" y2="395" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stop-color="#00E676"/>
        <stop offset="44%" stop-color="#00E676"/>
        <stop offset="56%" stop-color="#FFB300"/>
        <stop offset="76%" stop-color="#FFB300"/>
        <stop offset="88%" stop-color="#FF5252"/>
        <stop offset="100%" stop-color="#FF5252"/>
      </linearGradient>
      <filter id="glow" x="-25%" y="-25%" width="150%" height="150%">
        <feGaussianBlur stdDeviation="8" result="blur"/>
        <feMerge>
          <feMergeNode in="blur"/>
          <feMergeNode in="SourceGraphic"/>
        </feMerge>
      </filter>
    </defs>

    <!-- Generous 42px+ outer safe margin: inner circle radius 194 -->
    <circle cx="250" cy="250" r="196" fill="none" stroke="rgba(148,163,184,0.14)" stroke-width="1.5"/>
    <circle cx="250" cy="250" r="180" fill="none" stroke="rgba(148,163,184,0.08)" stroke-width="1" stroke-dasharray="4 8"/>

    <!-- Subtle VT1 & VT2 threshold horizon lines -->
    <line x1="84" y1="216" x2="416" y2="216" stroke="rgba(148,163,184,0.34)" stroke-width="2" stroke-dasharray="6 6"/>
    <line x1="84" y1="308" x2="416" y2="308" stroke="rgba(148,163,184,0.34)" stroke-width="2" stroke-dasharray="6 6"/>

    <!-- Subtle threshold tags on left edge -->
    <text x="86" y="206" fill="#94A3B8" font-size="14.5" font-weight="700" letter-spacing="0.6">VT1</text>
    <text x="86" y="298" fill="#94A3B8" font-size="14.5" font-weight="700" letter-spacing="0.6">VT2</text>

    <!-- Soft glow + crisp falling DFA alpha1 curve -->
    <path d="M 92 146 C 148 144, 178 168, 224 216 C 266 260, 294 282, 326 308 C 356 333, 378 352, 408 366"
          fill="none" stroke="url(#curveGrad)" stroke-width="22" stroke-linecap="round" opacity="0.22" filter="url(#glow)"/>
    <path d="M 92 146 C 148 144, 178 168, 224 216 C 266 260, 294 282, 326 308 C 356 333, 378 352, 408 366"
          fill="none" stroke="url(#curveGrad)" stroke-width="16" stroke-linecap="round"/>

    <!-- VT1 & VT2 threshold crossing nodes -->
    <circle cx="224" cy="216" r="8.5" fill="#0B1726" stroke="#00E676" stroke-width="4"/>
    <circle cx="326" cy="308" r="8.5" fill="#0B1726" stroke="#FFB300" stroke-width="4"/>

    <!-- Clean unmistakable alpha1 emblem in top-right quadrant -->
    <g transform="translate(338, 128)">
      <text x="0" y="0" text-anchor="middle" dominant-baseline="central"
            fill="#F8FAFC" font-size="68" font-weight="800" letter-spacing="-2">α<tspan font-size="44" dy="10" fill="#00E676">1</tspan></text>
    </g>
  </svg>
</div>
</body>
</html>"""


def build_hero_html(lang: str) -> str:
    if lang == "es":
        eyebrow = "GARMIN CONNECT IQ · CAMPO DE DATOS"
        headline = "DFA α1 en Vivo para Correr"
        subtitle = "α1 en tiempo real frente a tus líneas VT1 / VT2."
        pills = ["Smoothness Priors λ=500", "α1 de Vuelta Limpio", "Alertas VT1 / VT2"]
        trust = "93 Relojes Garmin  ·  ANT+ y BLE Auto  ·  Auditoría RR FIT"
        badge = "λ = 500 · Puerta < 3%"
    else:
        eyebrow = "GARMIN CONNECT IQ · DATA FIELD"
        headline = "Live DFA α1 for Running"
        subtitle = "Real-time α1 against your VT1 / VT2 reference lines."
        pills = ["Smoothness Priors λ=500", "Clean Lap α1", "VT1 / VT2 Alerts"]
        trust = "93 Garmin Watches  ·  ANT+ & BLE Auto  ·  Raw RR FIT Audit"
        badge = "λ = 500 · < 3% Gate"

    spark = [1.22, 1.18, 1.12, 1.06, 1.00, 0.96, 0.92, 0.89, 0.87, 0.85, 0.84, 0.86, 0.86]
    watch = round_watch_svg(
        f"hero-{lang}",
        470,
        470,
        lambda cx, cy, r: render_large_screen_content(
            cx=cx,
            cy=cy,
            r=r,
            alpha_str="0.86",
            zone_str="AER",
            trend=1,
            hr_str="138",
            pace_str="4:56",
            pace_unit="/km",
            row2_left="Art 0%",
            row2_right="Lap 0.88",
            spark_samples=spark,
            valid=True,
            alpha_val=0.86,
            palette=DARK_COLORS,
        ),
    )

    pills_html = "\n".join(
        f'<span class="pill">{p}</span>' for p in pills
    )

    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><style>{BASE_CSS}
.hero {{
  width: 1440px;
  height: 720px;
  padding: 66px 78px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}}
.left {{
  width: 740px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  z-index: 2;
}}
.eyebrow {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  align-self: flex-start;
  padding: 8px 16px;
  border-radius: 999px;
  background: rgba(0, 230, 118, 0.10);
  border: 1px solid rgba(0, 230, 118, 0.28);
  color: #00E676;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 1.5px;
  margin-bottom: 24px;
}}
.dot {{
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #00E676;
}}
.brand-row {{
  display: flex;
  align-items: center;
  gap: 18px;
  margin-bottom: 18px;
}}
.logo-box {{
  width: 58px;
  height: 58px;
  border-radius: 15px;
  background: linear-gradient(145deg, #13283F 0%, #0A1623 100%);
  border: 1px solid rgba(148, 163, 184, 0.24);
  display: flex;
  align-items: center;
  justify-content: center;
}}
.wordmark {{
  font-size: 56px;
  font-weight: 800;
  letter-spacing: -1.4px;
  color: #FFFFFF;
}}
.wordmark span {{
  color: #00E676;
}}
h1 {{
  font-size: 40px;
  font-weight: 750;
  line-height: 1.14;
  letter-spacing: -0.8px;
  color: #F1F5F9;
  margin-bottom: 14px;
}}
.sub {{
  font-size: 22px;
  line-height: 1.42;
  color: #94A3B8;
  margin-bottom: 32px;
  max-width: 660px;
}}
.pills {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 42px;
}}
.pill {{
  padding: 10px 18px;
  border-radius: 12px;
  background: rgba(15, 30, 46, 0.85);
  border: 1px solid rgba(148, 163, 184, 0.20);
  color: #E2E8F0;
  font-size: 16px;
  font-weight: 600;
}}
.trust {{
  padding-top: 20px;
  border-top: 1px solid rgba(148, 163, 184, 0.16);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.4px;
  color: #94A3B8;
}}
.right {{
  position: relative;
  width: 500px;
  height: 560px;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2;
}}
.glow-ring {{
  position: absolute;
  width: 440px;
  height: 440px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(0,230,118,0.16) 0%, rgba(0,230,118,0.0) 70%);
  pointer-events: none;
}}
.float-badge {{
  position: absolute;
  bottom: 22px;
  right: 20px;
  padding: 9px 16px;
  border-radius: 999px;
  background: rgba(10, 20, 32, 0.92);
  border: 1px solid rgba(0, 230, 118, 0.34);
  color: #E2E8F0;
  font-size: 13.5px;
  font-weight: 650;
  letter-spacing: 0.3px;
  box-shadow: 0 10px 24px rgba(0,0,0,0.45);
}}
</style></head>
<body>
<div class="canvas hero">
  <div class="grid-overlay"></div>
  <div class="left">
    <div class="eyebrow"><span class="dot"></span>{eyebrow}</div>
    <div class="brand-row">
      <div class="logo-box">
        <svg width="42" height="42" viewBox="0 0 42 42">
          <defs>
            <linearGradient id="lg" x1="4" y1="8" x2="38" y2="34" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="#00E676"/>
              <stop offset="52%" stop-color="#FFB300"/>
              <stop offset="100%" stop-color="#FF5252"/>
            </linearGradient>
          </defs>
          <line x1="4" y1="16" x2="38" y2="16" stroke="#334155" stroke-width="1.2" stroke-dasharray="3 3"/>
          <line x1="4" y1="27" x2="38" y2="27" stroke="#334155" stroke-width="1.2" stroke-dasharray="3 3"/>
          <path d="M 5 10 C 13 10, 17 14, 21 19 C 25 24, 29 29, 37 32" fill="none" stroke="url(#lg)" stroke-width="4" stroke-linecap="round"/>
        </svg>
      </div>
      <div class="wordmark">True<span>Alpha1</span></div>
    </div>
    <h1>{headline}</h1>
    <p class="sub">{subtitle}</p>
    <div class="pills">{pills_html}</div>
    <div class="trust">{trust}</div>
  </div>
  <div class="right">
    <div class="glow-ring"></div>
    {watch}
    <div class="float-badge">{badge}</div>
  </div>
</div>
</body>
</html>"""


def screen_shell(title: str, subtitle: str, body_html: str, footer_html: str, accent: str = "#00E676") -> str:
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><style>{BASE_CSS}
.screen {{
  width: 720px;
  height: 720px;
  padding: 36px 38px 30px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: center;
}}
.hdr {{
  width: 100%;
  text-align: center;
  z-index: 2;
}}
.hdr-title {{
  font-size: 23px;
  font-weight: 800;
  letter-spacing: 1.0px;
  color: #FFFFFF;
  margin-bottom: 6px;
}}
.hdr-title span {{
  color: {accent};
}}
.hdr-sub {{
  font-size: 14.5px;
  font-weight: 500;
  color: #94A3B8;
}}
.stage {{
  position: relative;
  width: 100%;
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2;
}}
.ftr {{
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  z-index: 2;
}}
.ftr-pill {{
  padding: 8px 15px;
  border-radius: 999px;
  background: rgba(15, 30, 46, 0.90);
  border: 1px solid rgba(148, 163, 184, 0.22);
  color: #E2E8F0;
  font-size: 13px;
  font-weight: 600;
}}
.dual-row {{
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-evenly;
  gap: 14px;
}}
.watch-col {{
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}}
.watch-cap {{
  font-size: 14px;
  font-weight: 700;
  color: #E2E8F0;
  letter-spacing: 0.2px;
}}
.watch-cap-sub {{
  font-size: 12px;
  font-weight: 500;
  color: #94A3B8;
  margin-top: -6px;
}}
</style></head>
<body>
<div class="canvas screen">
  <div class="grid-overlay"></div>
  <div class="hdr">
    <div class="hdr-title">{title}</div>
    <div class="hdr-sub">{subtitle}</div>
  </div>
  <div class="stage">{body_html}</div>
  <div class="ftr">{footer_html}</div>
</div>
</body>
</html>"""


def build_screen_1_html() -> str:
    spark = [1.22, 1.18, 1.12, 1.06, 1.00, 0.95, 0.91, 0.88, 0.86, 0.84, 0.85, 0.86, 0.86]
    watch = round_watch_svg(
        "s1",
        470,
        470,
        lambda cx, cy, r: render_large_screen_content(
            cx=cx,
            cy=cy,
            r=r,
            alpha_str="0.86",
            zone_str="AER",
            trend=1,
            hr_str="138",
            pace_str="4:56",
            pace_unit="/km",
            row2_left="Art 0%",
            row2_right="Lap 0.88",
            spark_samples=spark,
            valid=True,
            alpha_val=0.86,
            palette=DARK_COLORS,
        ),
    )
    footer = (
        '<span class="ftr-pill">Zone + Trend Arrow</span>'
        '<span class="ftr-pill">VT1 0.75 / VT2 0.50</span>'
        '<span class="ftr-pill">10s Refresh</span>'
    )
    return screen_shell(
        "LIVE <span>DFA α1</span> & 10-MIN SPARKLINE",
        "Smoothness Priors (λ=500) · Real-Time Trend & Lap α1",
        watch,
        footer,
        accent="#00E676",
    )


def build_screen_2_html() -> str:
    spark_trn = [1.14, 1.06, 0.97, 0.88, 0.80, 0.74, 0.69, 0.65, 0.63, 0.62, 0.61]
    spark_ana = [1.04, 0.93, 0.82, 0.73, 0.64, 0.56, 0.50, 0.46, 0.44, 0.43, 0.42]

    w_left = round_watch_svg(
        "s2l",
        318,
        318,
        lambda cx, cy, r: render_large_screen_content(
            cx=cx,
            cy=cy,
            r=r,
            alpha_str="0.61",
            zone_str="TRN",
            trend=-1,
            hr_str="158",
            pace_str="4:18",
            pace_unit="/km",
            row2_left="Art 1%",
            row2_right="Lap 0.64",
            spark_samples=spark_trn,
            valid=True,
            alpha_val=0.61,
            palette=DARK_COLORS,
        ),
    )
    w_right = round_watch_svg(
        "s2r",
        318,
        318,
        lambda cx, cy, r: render_large_screen_content(
            cx=cx,
            cy=cy,
            r=r,
            alpha_str="0.42",
            zone_str="ANA",
            trend=-1,
            hr_str="172",
            pace_str="3:56",
            pace_unit="/km",
            row2_left="Art 2%",
            row2_right="Lap 0.44",
            spark_samples=spark_ana,
            valid=True,
            alpha_val=0.42,
            palette=DARK_COLORS,
        ),
    )
    body = f"""
    <div class="dual-row">
      <div class="watch-col">
        {w_left}
        <div class="watch-cap" style="color:#FFB300">VT1 Crossed · Transition</div>
        <div class="watch-cap-sub">0.50 ≤ α1 &lt; 0.75</div>
      </div>
      <div class="watch-col">
        {w_right}
        <div class="watch-cap" style="color:#FF5252">Below VT2 · Anaerobic</div>
        <div class="watch-cap-sub">α1 &lt; 0.50</div>
      </div>
    </div>
    """
    footer = '<span class="ftr-pill">Smart Vibration Alerts · 3-Eval Hysteresis · 60s Cooldown</span>'
    return screen_shell(
        "STEP TESTS & <span>VT1 / VT2</span> ZONES",
        "Uncontaminated Lap α1 (First 120s Discarded) · Haptic Alerts",
        body,
        footer,
        accent="#FFB300",
    )


def build_screen_3_html() -> str:
    spark_surge = [0.76, 0.71, 0.68, 0.71, 0.76, 0.80, 0.82, 0.83, 0.82]
    spark_gap = [1.06, 1.00, 0.94, 0.88, None, None, None, 0.82, 0.80]

    w_left = round_watch_svg(
        "s3l",
        318,
        318,
        lambda cx, cy, r: render_large_screen_content(
            cx=cx,
            cy=cy,
            r=r,
            alpha_str="0.82",
            zone_str="AER~",
            trend=1,
            hr_str="154",
            pace_str="4:12",
            pace_unit="/km",
            row2_left="Art 1%",
            row2_right="Lap 0.80",
            spark_samples=spark_surge,
            valid=True,
            alpha_val=0.82,
            palette=DARK_COLORS,
        ),
    )
    w_right = round_watch_svg(
        "s3r",
        318,
        318,
        lambda cx, cy, r: render_large_screen_content(
            cx=cx,
            cy=cy,
            r=r,
            alpha_str="--",
            zone_str="Gap",
            trend=-2,
            hr_str="146",
            pace_str="4:42",
            pace_unit="/km",
            row2_left="Art 4%",
            row2_right="Lap 0.79",
            spark_samples=spark_gap,
            valid=False,
            alpha_val=0.0,
            palette=DARK_COLORS,
        ),
    )
    body = f"""
    <div class="dual-row">
      <div class="watch-col">
        {w_left}
        <div class="watch-cap" style="color:#00E676">Sharp HR Surge (~)</div>
        <div class="watch-cap-sub">Flags transient α1 inflation</div>
      </div>
      <div class="watch-col">
        {w_right}
        <div class="watch-cap" style="color:#CBD5E1">&lt; 3% Gate · Gap Protected</div>
        <div class="watch-cap-sub">A gap over 6 s restarts the window</div>
      </div>
    </div>
    """
    footer = '<span class="ftr-pill">Causal Sum-Matching · Explicit Cause: Warm-up / Gap / Artifacts</span>'
    return screen_shell(
        "STRICT <span>ARTIFACT</span> & SURGE GUARD",
        "Hides α1 When Data Is Doubtful · Flags HR Surges (~)",
        body,
        footer,
        accent="#FF5252",
    )


def build_screen_4_html() -> str:
    spark = [1.18, 1.10, 1.02, 0.96, 0.91, 0.88, 0.86, 0.86]
    w_mip = round_watch_svg(
        "s4m",
        228,
        228,
        render_medium_mip_content,
        light_screen=True,
        bezel_accent="#26313E",
    )
    w_small = round_watch_svg(
        "s4s",
        244,
        244,
        render_small_grid_content,
        light_screen=False,
    )
    w_rect = rect_watch_svg("s4r", 214, 242, spark)

    body = f"""
    <div style="width:100%; display:flex; align-items:flex-end; justify-content:space-between; gap:4px; padding-bottom:6px;">
      <div class="watch-col" style="width:32%;">
        {w_mip}
        <div class="watch-cap">Medium · Light MIP</div>
        <div class="watch-cap-sub">fenix 7 Pro</div>
      </div>
      <div class="watch-col" style="width:36%; margin-bottom:28px;">
        {w_small}
        <div class="watch-cap" style="color:#00E676;">Small · Multi-Field</div>
        <div class="watch-cap-sub">Forerunner 965</div>
      </div>
      <div class="watch-col" style="width:32%;">
        {w_rect}
        <div class="watch-cap">Large · Rectangular</div>
        <div class="watch-cap-sub">Venu Sq 2</div>
      </div>
    </div>
    """
    footer = (
        '<span class="ftr-pill">Auto-Scales to Any Slot</span>'
        '<span class="ftr-pill">Bezel-Aware Round Clipping</span>'
        '<span class="ftr-pill">EN / ES</span>'
    )
    return screen_shell(
        "<span>3 ADAPTIVE</span> LAYOUTS · 93 WATCHES",
        "Light MIP & Dark AMOLED · Round & Rectangular Screens",
        body,
        footer,
        accent="#00E676",
    )


def build_screen_5_html() -> str:
    body = """
    <div style="width:100%; display:flex; flex-direction:column; gap:16px;">
      <!-- Top pipeline bar -->
      <div style="display:flex; align-items:center; justify-content:space-between; padding:14px 18px; border-radius:16px; background:rgba(15,30,46,0.92); border:1px solid rgba(0,230,118,0.28);">
        <div style="text-align:center;">
          <div style="font-size:11px; font-weight:700; color:#00E676; letter-spacing:1px;">INPUT</div>
          <div style="font-size:14px; font-weight:700; color:#F8FAFC;">ANT+ / BLE Auto</div>
        </div>
        <div style="color:#64748B; font-size:18px; font-weight:700;">→</div>
        <div style="text-align:center;">
          <div style="font-size:11px; font-weight:700; color:#FFB300; letter-spacing:1px;">CORRECTION</div>
          <div style="font-size:14px; font-weight:700; color:#F8FAFC;">Causal Gate (&lt;3%)</div>
        </div>
        <div style="color:#64748B; font-size:18px; font-weight:700;">→</div>
        <div style="text-align:center;">
          <div style="font-size:11px; font-weight:700; color:#38BDF8; letter-spacing:1px;">ENGINE</div>
          <div style="font-size:14px; font-weight:700; color:#F8FAFC;">10-Phase LDL'</div>
        </div>
        <div style="color:#64748B; font-size:18px; font-weight:700;">→</div>
        <div style="text-align:center;">
          <div style="font-size:11px; font-weight:700; color:#00E676; letter-spacing:1px;">OUTPUT</div>
          <div style="font-size:14px; font-weight:700; color:#F8FAFC;">11 FIT Fields</div>
        </div>
      </div>

      <!-- RECORD 1 Hz card -->
      <div style="padding:16px 20px; border-radius:16px; background:rgba(13,25,39,0.90); border:1px solid rgba(148,163,184,0.20);">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <span style="font-size:13.5px; font-weight:800; color:#00E676; letter-spacing:0.8px;">RECORD (1 Hz)</span>
          <span style="font-size:12px; font-weight:600; color:#94A3B8;">Beat-by-Beat Audit Trail</span>
        </div>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px 18px; font-size:13.5px; color:#E2E8F0;">
          <div><strong style="color:#FFFFFF;">alpha1</strong> <span style="color:#94A3B8;">— float (FIT-invalid if none)</span></div>
          <div><strong style="color:#FFFFFF;">artifact_pct</strong> <span style="color:#94A3B8;">— 120s window %</span></div>
          <div><strong style="color:#FFFFFF;">transitional</strong> <span style="color:#94A3B8;">— 0 / 1 HR surge flag</span></div>
          <div><strong style="color:#FFFFFF;">rr_ticks[6]</strong> <span style="color:#94A3B8;">— raw RR (1/1024 s)</span></div>
        </div>
        <div style="margin-top:9px; padding-top:8px; border-top:1px solid rgba(148,163,184,0.12); font-size:12.5px; color:#CBD5E1;">
          <strong style="color:#FFFFFF;">rr_flag[6]</strong> verdicts:
          <span style="color:#00E676; font-weight:600;">OK</span> ·
          <span style="color:#FFB300; font-weight:600;">MISSED</span> ·
          <span style="color:#FFB300; font-weight:600;">EXTRA</span> ·
          <span style="color:#FF5252; font-weight:600;">ECTOPIC</span> ·
          <span style="color:#94A3B8; font-weight:600;">OUTLIER / GAP</span>
        </div>
      </div>

      <!-- LAP & SESSION row -->
      <div style="display:grid; grid-template-columns:1fr 1fr; gap:14px;">
        <div style="padding:15px 18px; border-radius:16px; background:rgba(13,25,39,0.90); border:1px solid rgba(148,163,184,0.20);">
          <div style="font-size:13.5px; font-weight:800; color:#FFB300; letter-spacing:0.8px; margin-bottom:8px;">LAP (STEP-TEST SAFE)</div>
          <div style="font-size:13px; color:#E2E8F0; line-height:1.55;">
            <div><strong style="color:#FFFFFF;">lap_alpha1_avg</strong><br><span style="color:#94A3B8;">Discards first 120s carryover</span></div>
            <div style="margin-top:6px;"><strong style="color:#FFFFFF;">lap_alpha1_end</strong><br><span style="color:#94A3B8;">Mean of last ~60s steady evals</span></div>
          </div>
        </div>
        <div style="padding:15px 18px; border-radius:16px; background:rgba(13,25,39,0.90); border:1px solid rgba(148,163,184,0.20);">
          <div style="font-size:13.5px; font-weight:800; color:#38BDF8; letter-spacing:0.8px; margin-bottom:8px;">SESSION SUMMARY</div>
          <div style="font-size:13px; color:#E2E8F0; line-height:1.52;">
            <div><strong style="color:#FFFFFF;">alpha1_avg</strong> <span style="color:#94A3B8;">— session mean</span></div>
            <div><strong style="color:#FFFFFF;">time_below_vt1_s</strong> <span style="color:#94A3B8;">— sec &lt; VT1</span></div>
            <div><strong style="color:#FFFFFF;">time_below_vt2_s</strong> <span style="color:#94A3B8;">— sec &lt; VT2</span></div>
            <div><strong style="color:#FFFFFF;">valid_pct</strong> <span style="color:#94A3B8;">— % valid window</span></div>
          </div>
        </div>
      </div>
    </div>
    """
    footer = '<span class="ftr-pill">FIT Invalid Value for Empty Seconds · float32 Port Checked in Simulator</span>'
    return screen_shell(
        "RAW RR <span>FIT AUDIT</span> & DUAL RADIO",
        "ANT+ & BLE Auto-Lock · 11 Developer FIT Fields",
        body,
        footer,
        accent="#38BDF8",
    )


def render_html_to_png(html: str, width: int, height: int, workdir: Path, name: str) -> Image.Image:
    html_path = workdir / f"{name}.html"
    raw_png = workdir / f"{name}_2x.png"
    profile_dir = workdir / f"profile_{name}"
    html_path.write_text(html, encoding="utf-8")

    cmd = [
        CHROME_BIN,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        f"--user-data-dir={profile_dir}",
        "--force-device-scale-factor=2",
        f"--window-size={width},{height}",
        f"--screenshot={raw_png}",
        f"file://{html_path}",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not raw_png.exists():
        raise RuntimeError(f"Chrome render failed for {name}: {res.stderr}")

    with Image.open(raw_png) as img:
        rgb = img.convert("RGB")
        if rgb.size != (width, height):
            rgb = rgb.resize((width, height), Image.Resampling.LANCZOS)
        return rgb


def save_png_checked(img: Image.Image, out_path: Path, max_bytes: int) -> Path:
    img.save(out_path, format="PNG", optimize=True)
    size = out_path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"{out_path.name} exceeds {max_bytes} bytes ({size} bytes)")
    return out_path


def save_screen_checked(img: Image.Image, stem_path: Path, max_bytes: int) -> Path:
    # Remove any prior variant for this stem
    for ext in (".png", ".jpg"):
        p = stem_path.with_suffix(ext)
        if p.exists():
            p.unlink()

    png_path = stem_path.with_suffix(".png")
    img.save(png_path, format="PNG", optimize=True)
    if png_path.stat().st_size <= max_bytes:
        return png_path

    png_path.unlink()
    jpg_path = stem_path.with_suffix(".jpg")
    for q in range(94, 72, -2):
        img.save(jpg_path, format="JPEG", quality=q, subsampling=0, optimize=True)
        if jpg_path.stat().st_size <= max_bytes:
            return jpg_path
    raise ValueError(f"Could not fit {stem_path.name} under {max_bytes} bytes")


def main() -> None:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="truealpha1_store_"))
    try:
        jobs = [
            ("cover_500x500", 500, 500, build_cover_html(), "png", COVER_MAX_BYTES),
            ("hero_en_1440x720", 1440, 720, build_hero_html("en"), "png", HERO_MAX_BYTES),
            ("hero_es_1440x720", 1440, 720, build_hero_html("es"), "png", HERO_MAX_BYTES),
            ("screen_1_aerobic_live", 720, 720, build_screen_1_html(), "screen", SCREEN_MAX_BYTES),
            ("screen_2_thresholds_step_test", 720, 720, build_screen_2_html(), "screen", SCREEN_MAX_BYTES),
            ("screen_3_honest_quality_gate", 720, 720, build_screen_3_html(), "screen", SCREEN_MAX_BYTES),
            ("screen_4_adaptive_layouts", 720, 720, build_screen_4_html(), "screen", SCREEN_MAX_BYTES),
            ("screen_5_fit_audit_dual_radio", 720, 720, build_screen_5_html(), "screen", SCREEN_MAX_BYTES),
        ]

        results: list[tuple[Path, tuple[int, int], str, int]] = []
        for name, w, h, html, kind, max_b in jobs:
            img = render_html_to_png(html, w, h, workdir, name)
            stem = STORE_DIR / name
            if kind == "png":
                out = save_png_checked(img, stem.with_suffix(".png"), max_b)
            else:
                out = save_screen_checked(img, stem, max_b)
            with Image.open(out) as chk:
                assert chk.size == (w, h), f"Size mismatch for {out}: {chk.size}"
                assert chk.mode == "RGB", f"Mode must be RGB for {out}: {chk.mode}"
            results.append((out, (w, h), "RGB", out.stat().st_size))

        print("Rendered Garmin Connect IQ Store assets:")
        for out, dims, mode, size in results:
            print(f"  - {out.relative_to(ROOT)} : {dims[0]}x{dims[1]} {mode} {size / 1024:.1f} KB")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
