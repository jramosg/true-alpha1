import Toybox.Graphics;
import Toybox.Lang;
import Toybox.Math;
import Toybox.System;
import Toybox.WatchUi;

// Drawing for every screen size: three tiers chosen from the size of the
// field slot relative to the screen, everything laid out in fractions of the
// slot (no per-device layout files).
//
//   S  small slot : alpha1 large and coloured, zone marker or reason below
//   M  medium     : alpha1 + heart rate + pace (columns if wide, else stacked)
//   L  large      : M plus artifact %, strap battery and a 10 min sparkline
//                   of alpha1 with the VT1 / VT2 reference lines
//
// With the bike set on (FieldState.bike, an Edge or any bike profile) heart
// rate and pace give way to the cycling cockpit:
//   - Rectangular 1-Field (Edge): 8 equal-size cards in a 4x2 grid above the
//     10 min sparkline (Row 0: alpha1 | power; Row 1: HR | Lap W; Row 2:
//     Lap A1 | A1 Nm; Row 3: Art % | RPM or Batt %). Without a power meter:
//     alpha1 | HR, Speed | Lap Speed, Lap A1 | A1 Nm, Art % | RPM or Batt %.
//   - Rectangular 2-Fields (Edge): 6 equal-size cards in a 3x2 grid (top 3 rows
//     without squashing the sparkline).
//   - Round L / M / S: adaptive hero + 2x2 or 1x2 cards, or alpha1 + power/HR.
//
// Colour is never the only cue: the zone is also printed (AER / TRN / ANA,
// followed by ~ when a sharp heart-rate change inside the window may have
// inflated the value) and an invalid alpha1 is "--" with the reason.
module Layouts {
    const TIER_S = 0;
    const TIER_M = 1;
    const TIER_L = 2;

    const SPARK_MIN = 0.2f;
    const SPARK_MAX = 1.4f;

    // Biggest first; the first one that fits the box is used. The digit
    // fonts look best but are large, so smaller text fonts follow them for
    // narrow slots.
    const NUM_FONTS = [
        Graphics.FONT_NUMBER_THAI_HOT, Graphics.FONT_NUMBER_HOT,
        Graphics.FONT_NUMBER_MEDIUM, Graphics.FONT_NUMBER_MILD,
        Graphics.FONT_MEDIUM, Graphics.FONT_SMALL, Graphics.FONT_TINY,
        Graphics.FONT_XTINY
    ];
    const TXT_FONTS = [
        Graphics.FONT_LARGE, Graphics.FONT_MEDIUM, Graphics.FONT_SMALL,
        Graphics.FONT_TINY, Graphics.FONT_XTINY
    ];
    const SMALL_FONTS = [
        Graphics.FONT_SMALL, Graphics.FONT_TINY, Graphics.FONT_XTINY
    ];

    // Where the slot sits on the screen, so a band of rows can be limited to
    // what the round bezel leaves visible. The position follows from the
    // OBSCURE_* flags (a slot touching the top edge sits at y = 0, and so on;
    // an unflagged axis is assumed centred).
    class Geom {
        public var l as Number = 0;  // result of band(): usable x range
        public var r as Number = 0;  // in slot coordinates
        public var top as Number = 0;     // rows with at least half the
        public var bottom as Number = 0;  // slot width visible: top..bottom

        private var _w as Number;
        private var _ox as Number = 0;
        private var _oy as Number = 0;
        private var _round as Boolean;
        private var _cx as Number;
        private var _cy as Number;
        private var _rad as Number;

        public function initialize(w as Number, h as Number, flags as Number) {
            var ds = System.getDeviceSettings();
            var sw = ds.screenWidth;
            var sh = ds.screenHeight;
            _w = w;
            _round = (ds.screenShape == System.SCREEN_SHAPE_ROUND
                      || ds.screenShape == System.SCREEN_SHAPE_SEMI_ROUND);
            _cx = sw / 2;
            _cy = sh / 2;
            _rad = sw / 2 - 2;
            var atLeft = (flags & WatchUi.DataField.OBSCURE_LEFT) != 0;
            var atRight = (flags & WatchUi.DataField.OBSCURE_RIGHT) != 0;
            var atTop = (flags & WatchUi.DataField.OBSCURE_TOP) != 0;
            var atBottom = (flags & WatchUi.DataField.OBSCURE_BOTTOM) != 0;
            _ox = (atLeft && !atRight) ? 0
                : ((atRight && !atLeft) ? sw - w : (sw - w) / 2);
            _oy = (atTop && !atBottom) ? 0
                : ((atBottom && !atTop) ? sh - h : (sh - h) / 2);
            top = 0;
            bottom = h;
            if (_round) {
                while (top < h / 2 && visible(top) < w / 2) {
                    top += 2;
                }
                while (bottom > h / 2 && visible(bottom - 1) < w / 2) {
                    bottom -= 2;
                }
            }
            band(top, bottom);
        }

        // Width of the slot row y (slot coordinates) that the bezel leaves.
        private function visible(y as Number) as Number {
            var dy = (_oy + y - _cy).abs();
            if (dy >= _rad) {
                return 0;
            }
            var half = Math.sqrt(_rad * _rad - dy * dy).toNumber();
            var xa = _cx - half - _ox;
            var xb = _cx + half - _ox;
            return ((xb > _w) ? _w : xb) - ((xa < 0) ? 0 : xa);
        }

        public function isRound() as Boolean {
            return _round;
        }

        // Sets l and r to the x range of the slot that is visible over the
        // whole height y0..y1 (slot coordinates), less a small margin.
        public function band(y0 as Number, y1 as Number) as Void {
            var xa = 0;
            var xb = _w;
            if (_round) {
                var dy0 = (_oy + y0 - _cy).abs();
                var dy1 = (_oy + y1 - _cy).abs();
                var dy = (dy0 > dy1) ? dy0 : dy1;
                var half = 0;
                if (dy < _rad) {
                    half = Math.sqrt(_rad * _rad - dy * dy).toNumber();
                }
                xa = _cx - half - _ox;
                xb = _cx + half - _ox;
                xa = (xa < 0) ? 0 : xa;
                xb = (xb > _w) ? _w : xb;
            }
            var m = _w * 3 / 100;
            l = xa + m;
            r = xb - m;
            if (r < l) {
                l = _w / 2;
                r = l;
            }
        }
    }

    // Tier from the slot size as a share of the screen.
    function tierFor(w as Number, h as Number) as Number {
        var ds = System.getDeviceSettings();
        var wp = w * 100 / ds.screenWidth;
        var hp = h * 100 / ds.screenHeight;
        if (hp >= 45 && wp >= 55) {
            return TIER_L;
        }
        if ((hp >= 28 && wp >= 45) || (hp >= 20 && wp >= 80)) {
            return TIER_M;
        }
        return TIER_S;
    }

    function green(light as Boolean) as Number {
        return light ? 0x008F3C : 0x00E676;
    }

    function amber(light as Boolean) as Number {
        return light ? 0xC77700 : 0xFFB300;
    }

    function red(light as Boolean) as Number {
        return light ? 0xD32F2F : 0xFF5252;
    }

    function grey(light as Boolean) as Number {
        return light ? 0x707070 : 0x9E9E9E;
    }

    function divider(light as Boolean) as Number {
        return light ? 0xCCCCCC : 0x383838;
    }

    function artifactInk(st as FieldState, fg as Number, light as Boolean)
            as Number {
        if (st.artifactPct >= 3.0f) {
            return red(light);
        }
        if (st.artifactPct >= 1.5f) {
            return amber(light);
        }
        return fg;
    }

    function cardInk(st as FieldState, code as Number, fg as Number,
                     light as Boolean) as Number {
        if (code == 1) {
            return (st.lapAlpha1 >= 0.0f)
                ? colorFor(st.lapAlpha1, st, light) : grey(light);
        }
        if (code == 2) {
            return (st.alphaAvg >= 0.0f)
                ? colorFor(st.alphaAvg, st, light) : grey(light);
        }
        if (code == 3) {
            return grey(light);
        }
        if (code == 4) {
            return artifactInk(st, fg, light);
        }
        if (code == 5) {
            return red(light);
        }
        return fg;
    }

    function colorFor(a as Float, st as FieldState, light as Boolean)
            as Number {
        if (a >= st.vt1) {
            return light ? 0x008F3C : 0x00E676;
        }
        if (a >= st.vt2) {
            return light ? 0xC77700 : 0xFFB300;
        }
        return light ? 0xD32F2F : 0xFF5252;
    }

    function zoneText(st as FieldState) as String {
        if (!st.valid) {
            return st.statusText;
        }
        var z = (st.alpha1 >= st.vt1) ? st.sZoneAer
            : ((st.alpha1 >= st.vt2) ? st.sZoneTrn : st.sZoneAna);
        return st.transitional ? z + "~" : z;
    }

    function fit(dc as Graphics.Dc, s as String,
                 fonts as Array<Graphics.FontType>, maxW as Number,
                 maxH as Number) as Graphics.FontType {
        var last = fonts.size() - 1;
        for (var i = 0; i < last; i += 1) {
            var f = fonts[i];
            if (dc.getFontHeight(f) <= maxH
                    && dc.getTextWidthInPixels(s, f) <= maxW) {
                return f;
            }
        }
        return fonts[last];
    }

    function put(dc as Graphics.Dc, x as Number, y as Number,
                 font as Graphics.FontType, s as String) as Void {
        dc.drawText(x, y, font, s,
                    Graphics.TEXT_JUSTIFY_CENTER | Graphics.TEXT_JUSTIFY_VCENTER);
    }

    // The alpha1 value (or "--") centred in a box; returns the width drawn.
    function putAlpha(dc as Graphics.Dc, st as FieldState, light as Boolean,
                      cx as Number, cy as Number, maxW as Number,
                      maxH as Number) as Number {
        var s = st.valid ? st.alphaText : "--";
        var font = fit(dc, s, st.valid ? NUM_FONTS : TXT_FONTS, maxW, maxH);
        dc.setColor(st.valid ? colorFor(st.alpha1, st, light) : grey(light),
                    Graphics.COLOR_TRANSPARENT);
        put(dc, cx, cy, font, s);
        return dc.getTextWidthInPixels(s, font);
    }

    // Small vector trend glyph (^, v, or -) so every watch renders it
    // cleanly without relying on Unicode font coverage.
    function drawTrend(dc as Graphics.Dc, cx as Number, cy as Number,
                       h as Number, dir as Number) as Void {
        var r = h * 26 / 100;
        if (r < 3) {
            r = 3;
        }
        dc.setPenWidth(2);
        if (dir > 0) {
            dc.drawLine(cx, cy + r, cx, cy - r);
            dc.drawLine(cx - r, cy, cx, cy - r);
            dc.drawLine(cx + r, cy, cx, cy - r);
        } else if (dir < 0) {
            dc.drawLine(cx, cy - r, cx, cy + r);
            dc.drawLine(cx - r, cy, cx, cy + r);
            dc.drawLine(cx + r, cy, cx, cy + r);
        } else {
            dc.drawLine(cx - r, cy, cx + r, cy);
        }
        dc.setPenWidth(1);
    }

    // The zone marker (or the reason) centred in a box, with trend arrow.
    function putZone(dc as Graphics.Dc, st as FieldState, light as Boolean,
                     cx as Number, cy as Number, maxW as Number,
                     maxH as Number) as Void {
        var s = zoneText(st);
        if (s.length() > 0) {
            dc.setColor(st.valid ? colorFor(st.alpha1, st, light) : grey(light),
                        Graphics.COLOR_TRANSPARENT);
            var font = fit(dc, s, SMALL_FONTS, maxW, maxH);
            if (st.valid && st.trend >= -1) {
                var fh = dc.getFontHeight(font);
                var tw = dc.getTextWidthInPixels(s, font);
                var aw = fh * 6 / 10;
                if (aw < 6) {
                    aw = 6;
                }
                var gap = 4;
                if (tw + gap + aw <= maxW) {
                    var left = cx - (tw + gap + aw) / 2;
                    dc.drawText(left, cy, font, s,
                                Graphics.TEXT_JUSTIFY_LEFT
                                | Graphics.TEXT_JUSTIFY_VCENTER);
                    drawTrend(dc, left + tw + gap + aw / 2, cy, fh, st.trend);
                    return;
                }
            }
            put(dc, cx, cy, font, s);
        }
    }

    // A box holds a value over a caption only if it is tall enough for two
    // lines of the smallest font; on high-resolution screens that is a lot
    // more pixels than on a 260 px one.
    function twoLines(dc as Graphics.Dc, h as Number) as Boolean {
        return h >= dc.getFontHeight(Graphics.FONT_XTINY) * 12 / 5;
    }

    // One line "0.84 AER" (or just the value when that does not fit).
    function putAlphaLine(dc as Graphics.Dc, st as FieldState,
                          light as Boolean, cx as Number, cy as Number,
                          maxW as Number, maxH as Number) as Void {
        var s = st.valid ? st.alphaText + " " + zoneText(st) : "--";
        var font = fit(dc, s, TXT_FONTS, maxW, maxH);
        if (st.valid && dc.getTextWidthInPixels(s, font) > maxW) {
            putAlpha(dc, st, light, cx, cy, maxW, maxH);
            return;
        }
        dc.setColor(st.valid ? colorFor(st.alpha1, st, light) : grey(light),
                    Graphics.COLOR_TRANSPARENT);
        put(dc, cx, cy, font, s);
    }

    // True only when s contains strictly digits and '.' so Garmin bitmap
    // NUMBER fonts never drop '-', 's', or '%'.
    function isNumericValue(s as String) as Boolean {
        var n = s.length();
        if (n == 0) {
            return false;
        }
        var chars = s.toCharArray();
        for (var i = 0; i < n; i += 1) {
            var c = chars[i];
            if (!((c >= '0' && c <= '9') || c == '.')) {
                return false;
            }
        }
        return true;
    }

    // Two-line metric card: compact muted label on top, LARGE value below.
    function putCard(dc as Graphics.Dc, label as String, val as String,
                     valColor as Number, light as Boolean,
                     cx as Number, t as Number, w as Number, h as Number)
            as Void {
        var minLh = dc.getFontHeight(Graphics.FONT_XTINY);
        var lh = h * 20 / 100;
        if (lh < minLh) {
            lh = minLh;
        }
        var maxLh = h * 45 / 100;
        if (lh > maxLh) {
            lh = maxLh;
        }
        var vh = h - lh;
        var maxW = w * 94 / 100;
        dc.setColor(grey(light), Graphics.COLOR_TRANSPARENT);
        put(dc, cx, t + lh / 2 + 1,
            fit(dc, label, SMALL_FONTS, maxW, lh), label);
        dc.setColor(valColor, Graphics.COLOR_TRANSPARENT);
        var fonts = isNumericValue(val) ? NUM_FONTS : TXT_FONTS;
        put(dc, cx, t + lh + vh / 2,
            fit(dc, val, fonts, maxW, vh * 98 / 100), val);
    }

    // Live alpha1 card sharing exact putCard geometry so Row 0 baselines align.
    function putAlphaCard(dc as Graphics.Dc, st as FieldState, light as Boolean,
                          cx as Number, t as Number, w as Number, h as Number)
            as Void {
        var lh = h * 20 / 100;
        var fh = dc.getFontHeight(Graphics.FONT_XTINY);
        if (lh < fh) {
            lh = fh;
        }
        if (lh > h * 45 / 100) {
            lh = h * 45 / 100;
        }
        var maxW = w * 94 / 100;
        var cy = t + lh / 2 + 1;
        if (st.valid) {
            dc.setColor(colorFor(st.alpha1, st, light),
                        Graphics.COLOR_TRANSPARENT);
            var lbl = st.sAlphaShort + " " + zoneText(st);
            var font = fit(dc, lbl, SMALL_FONTS, maxW, lh);
            var drewTrend = false;
            if (st.trend >= -1) {
                fh = dc.getFontHeight(font);
                var tw = dc.getTextWidthInPixels(lbl, font);
                var aw = fh * 6 / 10;
                if (aw < 6) {
                    aw = 6;
                }
                if (tw + 3 + aw > maxW) {
                    lbl = zoneText(st);
                    font = fit(dc, lbl, SMALL_FONTS, maxW, lh);
                    fh = dc.getFontHeight(font);
                    tw = dc.getTextWidthInPixels(lbl, font);
                    aw = fh * 6 / 10;
                    if (aw < 6) {
                        aw = 6;
                    }
                }
                if (tw + 3 + aw <= maxW) {
                    var left = cx - (tw + 3 + aw) / 2;
                    dc.drawText(left, cy, font, lbl,
                                Graphics.TEXT_JUSTIFY_LEFT
                                | Graphics.TEXT_JUSTIFY_VCENTER);
                    drawTrend(dc, left + tw + 3 + aw / 2, cy, fh, st.trend);
                    drewTrend = true;
                }
            }
            if (!drewTrend) {
                put(dc, cx, cy, font, lbl);
            }
        } else if (st.statusText.length() > 0) {
            dc.setColor(grey(light), Graphics.COLOR_TRANSPARENT);
            put(dc, cx, cy, fit(dc, st.statusText, SMALL_FONTS, maxW, lh),
                st.statusText);
        }
        var s = st.valid ? st.alphaText : "--";
        dc.setColor(st.valid ? colorFor(st.alpha1, st, light) : grey(light),
                    Graphics.COLOR_TRANSPARENT);
        put(dc, cx, t + lh + (h - lh) / 2,
            fit(dc, s, st.valid ? NUM_FONTS : TXT_FONTS, maxW,
                (h - lh) * 98 / 100),
            s);
    }

    // alpha1 over its marker/reason in the box (cx = centre, t..t+h), or on
    // one line when the box is too short for two.
    function putAlphaBox(dc as Graphics.Dc, st as FieldState, light as Boolean,
                         cx as Number, t as Number, w as Number, h as Number)
            as Void {
        if (twoLines(dc, h)) {
            var vh = h * 68 / 100;
            putAlpha(dc, st, light, cx, t + vh / 2, w, vh * 94 / 100);
            putZone(dc, st, light, cx, t + vh + (h - vh) / 2, w, h - vh);
        } else {
            putAlphaLine(dc, st, light, cx, t + h / 2, w, h * 94 / 100);
        }
    }

    // The same across the visible width of the rows t..t+h. Used by S, tall M
    // and the top of L when alpha1 is "--".
    function putAlphaBlock(dc as Graphics.Dc, st as FieldState, g as Geom,
                           light as Boolean, t as Number, h as Number)
            as Void {
        g.band(t, t + h);
        putAlphaBox(dc, st, light, (g.l + g.r) / 2, t, g.r - g.l, h);
    }

    // A value with a small caption under it (no caption in a short box).
    function putValue(dc as Graphics.Dc, fg as Number, light as Boolean,
                      cx as Number, top as Number, w as Number, h as Number,
                      value as String, caption as String) as Void {
        var two = twoLines(dc, h);
        var vh = two ? h * 68 / 100 : h;
        dc.setColor(fg, Graphics.COLOR_TRANSPARENT);
        var fonts = isNumericValue(value) ? NUM_FONTS : TXT_FONTS;
        put(dc, cx, top + vh / 2, fit(dc, value, fonts, w * 88 / 100, vh * 94 / 100),
            value);
        if (two) {
            dc.setColor(grey(light), Graphics.COLOR_TRANSPARENT);
            put(dc, cx, top + vh + (h - vh) / 2,
                fit(dc, caption, SMALL_FONTS, w * 88 / 100, h - vh), caption);
        }
    }

    function drawS(dc as Graphics.Dc, st as FieldState, g as Geom,
                   fg as Number, light as Boolean) as Void {
        var t = g.top;
        var h = g.bottom - g.top;
        var ds = System.getDeviceSettings();
        if (st.bike && dc.getWidth() * 100 >= ds.screenWidth * 70
                && dc.getWidth() >= h * 2) {
            // A wide, short slot (a bike computer's 4-5 field full-width row):
            // alpha1 and the power (or HR if no power) side by side.
            g.band(t, t + h);
            var uw = g.r - g.l;
            var aw = uw * 56 / 100;
            putAlphaBox(dc, st, light, g.l + aw / 2, t, aw, h);
            putValue(dc, fg, light, g.l + aw + (uw - aw) / 2, t, uw - aw, h,
                     st.wText, st.hasPower ? st.wCaption : st.sUnitBpm);
            return;
        }
        putAlphaBlock(dc, st, g, light, t, h);
    }

    // Cards for Bike M inside [x, x+w] x [t, t+h]: 2x2 when tall enough,
    // else 1x2 (slots 0..3: W/HR, HR/SPD, Lap W/Lap SPD, Lap A1).
    function putBikeMCards(dc as Graphics.Dc, st as FieldState, fg as Number,
                           light as Boolean, x as Number, w as Number,
                           t as Number, h as Number, twoCardRows as Boolean)
            as Void {
        var cw = w / 2;
        dc.setPenWidth(1);
        dc.setColor(divider(light), Graphics.COLOR_TRANSPARENT);
        dc.drawLine(x + cw, t + 4, x + cw, t + h - 4);
        if (twoCardRows) {
            var rh = h / 2;
            dc.drawLine(x + 4, t + rh, x + w - 4, t + rh);
            for (var r = 0; r < 2; r += 1) {
                for (var c = 0; c < 2; c += 1) {
                    var idx = r * 2 + c;
                    putCard(dc, st.bikeCardLabels[idx], st.bikeCardVals[idx],
                            cardInk(st, st.bikeCardColors[idx], fg, light),
                            light, x + c * cw + cw / 2, t + r * rh, cw, rh);
                }
            }
        } else {
            for (var c = 0; c < 2; c += 1) {
                putCard(dc, st.bikeCardLabels[c], st.bikeCardVals[c],
                        cardInk(st, st.bikeCardColors[c], fg, light), light,
                        x + c * cw + cw / 2, t, cw, h);
            }
        }
    }

    // Bike M: alpha1 beside large cards in a wide slot (Edge 3/4-field rows),
    // or alpha1 above cards in a tall slot.
    function drawBikeM(dc as Graphics.Dc, st as FieldState, g as Geom,
                       fg as Number, light as Boolean, w as Number) as Void {
        var t = g.top;
        var h = g.bottom - g.top;
        g.band(t, t + h);
        var l = g.l;
        var uw = g.r - g.l;
        var twoCardRows = h >= dc.getFontHeight(Graphics.FONT_XTINY) * 5;
        if (w >= h * 3 / 2) {
            var aw = uw * 42 / 100;
            putAlphaBox(dc, st, light, l + aw / 2, t, aw, h);
            dc.setPenWidth(1);
            dc.setColor(divider(light), Graphics.COLOR_TRANSPARENT);
            dc.drawLine(l + aw, t + 4, l + aw, t + h - 4);
            putBikeMCards(dc, st, fg, light, l + aw, uw - aw, t, h,
                          twoCardRows);
        } else {
            var th = h * 42 / 100;
            putAlphaBlock(dc, st, g, light, t, th);
            g.band(t + th, t + h);
            dc.setPenWidth(1);
            dc.setColor(divider(light), Graphics.COLOR_TRANSPARENT);
            dc.drawLine(g.l + 4, t + th, g.r - 4, t + th);
            putBikeMCards(dc, st, fg, light, g.l, g.r - g.l, t + th, h - th,
                          twoCardRows);
        }
    }

    // Wide M needs three columns (alpha1 46 %, HR and pace 27 % each), and a
    // value must fit 86 % of its column in the smallest font. A slot that is
    // wide on paper can be narrow where the bezel cuts it, so the visible
    // width decides, and the layout degrades to stacked and then to S.
    function drawM(dc as Graphics.Dc, st as FieldState, g as Geom,
                   fg as Number, light as Boolean, w as Number) as Void {
        var t = g.top;
        var h = g.bottom - g.top;
        var colMin = dc.getTextWidthInPixels("5:55",
                                             Graphics.FONT_XTINY);
        g.band(t, t + h);
        var l = g.l;
        var uw = g.r - g.l;
        if (w >= h * 3 / 2 && uw * 2322 >= colMin * 10000) {
            // Wide: alpha1 | HR | pace side by side.
            var aw = uw * 46 / 100;
            var cw = (uw - aw) / 2;
            putAlphaBox(dc, st, light, l + aw / 2, t, aw, h);
            putValue(dc, fg, light, l + aw + cw / 2, t, cw, h, st.hrText,
                     st.sUnitBpm);
            putValue(dc, fg, light, l + aw + cw + cw / 2, t, cw, h,
                     st.paceText, st.paceUnit);
        } else if (uw * 43 >= colMin * 100) {
            // Tall: alpha1 on top, HR and pace side by side below.
            var th = h * 56 / 100;
            putAlphaBlock(dc, st, g, light, t, th);
            g.band(t + th, t + h);
            var bw = (g.r - g.l) / 2;
            putValue(dc, fg, light, g.l + bw / 2, t + th, bw, h - th, st.hrText,
                     st.sUnitBpm);
            putValue(dc, fg, light, g.l + bw + bw / 2, t + th, bw, h - th,
                     st.paceText, st.paceUnit);
        } else {
            drawS(dc, st, g, fg, light);
        }
    }

    // One small text per column, evenly spaced; empty ones are skipped.
    function putRow(dc as Graphics.Dc, g as Geom, fg as Number, t as Number,
                    h as Number, items as Array<String>) as Void {
        g.band(t, t + h);
        var w = g.r - g.l;
        var n = items.size();
        dc.setColor(fg, Graphics.COLOR_TRANSPARENT);
        for (var i = 0; i < n; i += 1) {
            var s = items[i];
            if (s.length() > 0) {
                var f = fit(dc, s, SMALL_FONTS, w / n * 96 / 100, h);
                put(dc, g.l + w * (2 * i + 1) / (2 * n), t + h / 2, f, s);
            }
        }
    }

    function drawSpark(dc as Graphics.Dc, st as FieldState, g as Geom,
                       light as Boolean, t as Number, h as Number) as Void {
        g.band(t, t + h);
        var uw = g.r - g.l;
        var lbl = (uw >= 140
                && h >= 3 * dc.getFontHeight(Graphics.FONT_XTINY))
            ? dc.getTextWidthInPixels("0.75", Graphics.FONT_XTINY) + 4 : 0;
        var pw = uw - lbl;
        if (h < 14 || pw <= 0) {
            return;
        }
        var plotH = h - ((h >= 36) ? 8 : 4);
        var plotB = t + h - ((h >= 36) ? 4 : 2);

        var yMin = 0.25f;
        if (st.vt2 - 0.12f < yMin) {
            yMin = st.vt2 - 0.12f;
        }
        if (yMin < 0.05f) {
            yMin = 0.05f;
        }
        var yMax = 1.25f;
        if (st.vt1 + 0.20f > yMax) {
            yMax = st.vt1 + 0.20f;
        }
        var n = st.sparkCount();
        var maxV = 0.0f;
        var i = 0;
        var v = 0.0f;
        for (i = 0; i < n; i += 1) {
            v = st.sparkAt(i);
            if (v > maxV) {
                maxV = v;
            }
        }
        if (maxV > yMax - 0.08f) {
            yMax = (((maxV + 0.15f) * 4.0f).toNumber() + 1).toFloat() / 4.0f;
            if (yMax > 1.85f) {
                yMax = 1.85f;
            }
        }
        var span = yMax - yMin;

        dc.setPenWidth(1);
        // Reference lines at VT1 and VT2.
        var refs = [st.vt1, st.vt2];
        var y = 0;
        for (i = 0; i < 2; i += 1) {
            y = plotB - ((refs[i] - yMin) / span * plotH).toNumber();
            dc.setColor(grey(light), Graphics.COLOR_TRANSPARENT);
            dc.drawLine(g.l, y, g.l + pw, y);
            if (lbl > 0) {
                dc.drawText(g.l + pw + 3, y, Graphics.FONT_XTINY,
                            refs[i].format("%.2f"),
                            Graphics.TEXT_JUSTIFY_LEFT
                            | Graphics.TEXT_JUSTIFY_VCENTER);
            }
        }
        // The series, newest at the right edge; gaps stay gaps.
        dc.setPenWidth((uw >= 360) ? 3 : ((h >= 40) ? 2 : 1));
        var dx = pw.toFloat() / (Limits.SPARK_N - 1);
        var px = 0;
        var py = 0;
        var havePrev = false;
        var lastX = 0;
        var lastY = 0;
        var lastV = -1.0f;
        var x = 0;
        for (i = 0; i < n; i += 1) {
            v = st.sparkAt(i);
            if (v < 0.0f) {
                havePrev = false;
            } else {
                lastV = v;
                if (v > yMax) {
                    v = yMax;
                } else if (v < yMin) {
                    v = yMin;
                }
                x = g.l + ((Limits.SPARK_N - n + i) * dx).toNumber();
                y = plotB - ((v - yMin) / span * plotH).toNumber();
                dc.setColor(colorFor(lastV, st, light),
                            Graphics.COLOR_TRANSPARENT);
                if (havePrev) {
                    dc.drawLine(px, py, x, y);
                } else {
                    dc.drawPoint(x, y);
                }
                px = x;
                py = y;
                havePrev = true;
                lastX = x;
                lastY = y;
            }
        }
        dc.setPenWidth(1);
        if (lastV >= 0.0f) {
            dc.setColor(colorFor(lastV, st, light), Graphics.COLOR_TRANSPARENT);
            dc.fillCircle(lastX, lastY, (uw >= 360) ? 4 : 3);
        }
    }

    function drawBikeLRound(dc as Graphics.Dc, st as FieldState, g as Geom,
                            fg as Number, light as Boolean) as Void {
        var top = g.top;
        var h = g.bottom - g.top;
        var ah = h * 30 / 100;
        g.band(top, top + ah);
        var half = (g.r - g.l) / 2;
        putAlphaBox(dc, st, light, g.l + half / 2, top, half, ah);
        putValue(dc, fg, light, g.l + half + half / 2, top, half, ah,
                 st.wText, st.wCaption);
        var gh = h * 42 / 100;
        var rh = gh / 2;
        var y = top + ah;
        for (var r = 0; r < 2; r += 1) {
            g.band(y + r * rh, y + (r + 1) * rh);
            var cw = (g.r - g.l) / 2;
            for (var c = 0; c < 2; c += 1) {
                var idx = 1 + r * 2 + c;
                putCard(dc, st.bikeCardLabels[idx], st.bikeCardVals[idx],
                        cardInk(st, st.bikeCardColors[idx], fg, light),
                        light, g.l + c * cw + cw / 2, y + r * rh, cw, rh);
            }
        }
        y += gh + 2;
        drawSpark(dc, st, g, light, y, g.bottom - y);
    }

    function drawBikeL(dc as Graphics.Dc, st as FieldState, g as Geom,
                       fg as Number, light as Boolean) as Void {
        g.band(g.top, g.bottom);
        var rows = ((g.bottom - g.top) * 100
                    < System.getDeviceSettings().screenHeight * 75) ? 3 : 4;
        var cw = (g.r - g.l) / 2;
        var rh = ((rows == 3)
                  ? (g.bottom - g.top)
                  : ((g.bottom - g.top) * 78 / 100)) / rows;
        var y = g.top + rows * rh;

        dc.setPenWidth(1);
        dc.setColor(divider(light), Graphics.COLOR_TRANSPARENT);
        dc.drawLine(g.l + cw, g.top + 4, g.l + cw, y - 4);
        var r = 1;
        for (r = 1; r < rows; r += 1) {
            dc.drawLine(g.l + 4, g.top + r * rh, g.r - 4, g.top + r * rh);
        }
        if (rows == 4) {
            dc.drawLine(g.l + 4, y, g.r - 4, y);
        }

        putAlphaCard(dc, st, light, g.l + cw / 2, g.top, cw, rh);
        putCard(dc, st.bikeCardLabels[0], st.bikeCardVals[0],
                cardInk(st, st.bikeCardColors[0], fg, light), light,
                g.l + cw + cw / 2, g.top, cw, rh);
        var c = 0;
        for (r = 1; r < rows; r += 1) {
            for (c = 0; c < 2; c += 1) {
                putCard(dc, st.bikeCardLabels[r * 2 + c - 1],
                        st.bikeCardVals[r * 2 + c - 1],
                        cardInk(st, st.bikeCardColors[r * 2 + c - 1], fg,
                                light),
                        light, g.l + c * cw + cw / 2, g.top + r * rh, cw, rh);
            }
        }

        if (rows == 4) {
            drawSpark(dc, st, g, light, y + 2, g.bottom - (y + 2));
        }
    }

    function drawL(dc as Graphics.Dc, st as FieldState, g as Geom,
                   fg as Number, light as Boolean) as Void {
        // Row heights follow the font, not the slot, so the rows never
        // overlap on high-resolution screens. Tall slots get two text rows
        // (HR | pace, then artifacts | battery), short ones a single row.
        var h = g.bottom - g.top;
        var tr = dc.getFontHeight(Graphics.FONT_TINY);
        if (tr * 3 > h * 2 / 5) {
            tr = dc.getFontHeight(Graphics.FONT_XTINY);
        }
        var tall = h >= tr * 13 / 2;
        var rows = tall ? 2 : 1;
        var ah = (h - rows * tr) * 52 / 100;
        var top = g.top;
        if (st.valid) {
            // Value in the middle, zone marker to its right when it fits.
            g.band(top, top + ah);
            var w = g.r - g.l;
            var cx = g.l + w / 2;
            var used = putAlpha(dc, st, light, cx, top + ah / 2, w * 64 / 100,
                                ah * 94 / 100);
            var zw = w / 2 - used / 2;
            if (zw > 20) {
                putZone(dc, st, light, cx + used / 2 + zw / 2, top + ah / 2,
                        zw, ah / 2);
            }
        } else {
            putAlphaBlock(dc, st, g, light, top, ah);
        }
        var y = top + ah;
        if (tall) {
            putRow(dc, g, fg, y, tr,
                   [st.hrText + " " + st.sUnitBpm,
                    st.paceText + " " + st.paceUnit]);
            putRow(dc, g, artifactInk(st, fg, light), y + tr, tr,
                   [st.artifactText, ""]);
            putRow(dc, g, fg, y + tr, tr, ["", st.row2RightText]);
        } else {
            putRow(dc, g, fg, y, tr,
                   [st.hrText, st.paceText, st.artifactText]);
        }
        y += rows * tr + 2;
        drawSpark(dc, st, g, light, y, g.bottom - y);
    }

    // bg: the slot background (WHITE or BLACK), obscurity: the OBSCURE_* bits.
    function draw(dc as Graphics.Dc, st as FieldState, bg as Number,
                  obscurity as Number) as Void {
        var light = (bg == Graphics.COLOR_WHITE);
        var fg = light ? Graphics.COLOR_BLACK : Graphics.COLOR_WHITE;
        dc.setColor(fg, bg);
        dc.clear();

        var w = dc.getWidth();
        var h = dc.getHeight();
        var g = new Geom(w, h, obscurity);
        var tier = tierFor(w, h);
        if (tier == TIER_L) {
            if (st.bike) {
                if (g.isRound()) {
                    drawBikeLRound(dc, st, g, fg, light);
                } else {
                    drawBikeL(dc, st, g, fg, light);
                }
            } else {
                drawL(dc, st, g, fg, light);
            }
        } else if (tier == TIER_M) {
            if (st.bike) {
                drawBikeM(dc, st, g, fg, light, w);
            } else {
                drawM(dc, st, g, fg, light, w);
            }
        } else {
            drawS(dc, st, g, fg, light);
        }
    }
}
