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
// Colour is never the only cue: the zone is also printed (AER / TRN / ANA,
// with * when the window has more than ART_WARN_PCT % artifacts) and an
// invalid alpha1 is "--" with the reason.
module Layouts {
    const TIER_S = 0;
    const TIER_M = 1;
    const TIER_L = 2;

    const ART_WARN_PCT = 5.0f;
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

    function colorFor(a as Float, st as FieldState, light as Boolean)
            as Number {
        if (a >= st.vt1) {
            return green(light);
        }
        return (a >= st.vt2) ? amber(light) : red(light);
    }

    function zoneText(st as FieldState) as String {
        if (!st.valid) {
            return st.statusText;
        }
        var z = (st.alpha1 >= st.vt1) ? st.sZoneAer
            : ((st.alpha1 >= st.vt2) ? st.sZoneTrn : st.sZoneAna);
        return (st.artifactPct >= ART_WARN_PCT) ? z + "*" : z;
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

    function ink(st as FieldState, light as Boolean) as Number {
        return st.valid ? colorFor(st.alpha1, st, light) : grey(light);
    }

    // The alpha1 value (or "--") centred in a box; returns the width drawn.
    function putAlpha(dc as Graphics.Dc, st as FieldState, light as Boolean,
                      cx as Number, cy as Number, maxW as Number,
                      maxH as Number) as Number {
        var s = st.valid ? st.alphaText : "--";
        var font = fit(dc, s, st.valid ? NUM_FONTS : TXT_FONTS, maxW, maxH);
        dc.setColor(ink(st, light), Graphics.COLOR_TRANSPARENT);
        put(dc, cx, cy, font, s);
        return dc.getTextWidthInPixels(s, font);
    }

    // The zone marker (or the reason) centred in a box.
    function putZone(dc as Graphics.Dc, st as FieldState, light as Boolean,
                     cx as Number, cy as Number, maxW as Number,
                     maxH as Number) as Void {
        var s = zoneText(st);
        if (s.length() > 0) {
            dc.setColor(ink(st, light), Graphics.COLOR_TRANSPARENT);
            put(dc, cx, cy, fit(dc, s, SMALL_FONTS, maxW, maxH), s);
        }
    }

    // alpha1 over its marker/reason: the stack used by S, tall M and the
    // top of L when alpha1 is "--" (the reason needs the room beside it).
    function putAlphaStack(dc as Graphics.Dc, st as FieldState, g as Geom,
                           light as Boolean, t as Number, h as Number,
                           withZone as Boolean) as Void {
        g.band(t, t + h);
        var w = g.r - g.l;
        var cx = g.l + w / 2;
        if (withZone) {
            var vh = h * 64 / 100;
            putAlpha(dc, st, light, cx, t + vh / 2, w, vh * 94 / 100);
            putZone(dc, st, light, cx, t + vh + (h - vh) / 2, w, h - vh);
        } else {
            putAlpha(dc, st, light, cx, t + h / 2, w, h * 94 / 100);
        }
    }

    // A value with a small caption under it.
    function putValue(dc as Graphics.Dc, fg as Number, light as Boolean,
                      cx as Number, top as Number, w as Number, h as Number,
                      value as String, caption as String) as Void {
        var vh = h * 62 / 100;
        dc.setColor(fg, Graphics.COLOR_TRANSPARENT);
        put(dc, cx, top + vh / 2, fit(dc, value, NUM_FONTS, w * 94 / 100, vh),
            value);
        dc.setColor(grey(light), Graphics.COLOR_TRANSPARENT);
        put(dc, cx, top + vh + (h - vh) / 2,
            fit(dc, caption, SMALL_FONTS, w * 94 / 100, h - vh), caption);
    }

    function drawS(dc as Graphics.Dc, st as FieldState, g as Geom,
                   light as Boolean) as Void {
        var h = g.bottom - g.top;
        putAlphaStack(dc, st, g, light, g.top, h, h >= 56);
    }

    function drawM(dc as Graphics.Dc, st as FieldState, g as Geom,
                   fg as Number, light as Boolean, w as Number) as Void {
        var t = g.top;
        var h = g.bottom - g.top;
        if (w >= h * 3 / 2) {
            // Wide: alpha1 | HR | pace side by side.
            g.band(t, t + h);
            var l = g.l;
            var uw = g.r - g.l;
            var aw = uw * 42 / 100;
            var cw = (uw - aw) / 2;
            var vh = h * 62 / 100;
            putAlpha(dc, st, light, l + aw / 2, t + vh / 2, aw, vh * 94 / 100);
            putZone(dc, st, light, l + aw / 2, t + vh + (h - vh) / 2, aw,
                    h - vh);
            putValue(dc, fg, light, l + aw + cw / 2, t, cw, h, st.hrText,
                     st.sUnitBpm);
            putValue(dc, fg, light, l + aw + cw + cw / 2, t, cw, h,
                     st.paceText, st.paceUnit);
        } else {
            // Tall: alpha1 on top, HR and pace side by side below.
            var th = h * 56 / 100;
            putAlphaStack(dc, st, g, light, t, th, true);
            g.band(t + th, t + h);
            var bw = (g.r - g.l) / 2;
            putValue(dc, fg, light, g.l + bw / 2, t + th, bw, h - th, st.hrText,
                     st.sUnitBpm);
            putValue(dc, fg, light, g.l + bw + bw / 2, t + th, bw, h - th,
                     st.paceText, st.paceUnit);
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
        var l = g.l;
        var lbl = (g.r - g.l >= 150) ? dc.getTextWidthInPixels("0.75",
            Graphics.FONT_XTINY) + 3 : 0;
        var pw = g.r - g.l - lbl;
        var span = SPARK_MAX - SPARK_MIN;
        var b = t + h;
        dc.setPenWidth(1);
        // Reference lines at VT1 and VT2.
        var refs = [st.vt1, st.vt2];
        for (var i = 0; i < 2; i += 1) {
            var y = b - ((refs[i] - SPARK_MIN) / span * h).toNumber();
            dc.setColor(grey(light), Graphics.COLOR_TRANSPARENT);
            dc.drawLine(l, y, l + pw, y);
            if (lbl > 0) {
                dc.drawText(l + pw + 2, y, Graphics.FONT_XTINY,
                            refs[i].format("%.2f"),
                            Graphics.TEXT_JUSTIFY_LEFT
                            | Graphics.TEXT_JUSTIFY_VCENTER);
            }
        }
        // The series, newest at the right edge; gaps stay gaps.
        dc.setPenWidth(h >= 50 ? 2 : 1);
        var n = st.sparkCount();
        var dx = pw.toFloat() / (Limits.SPARK_N - 1);
        var px = 0;
        var py = 0;
        var havePrev = false;
        for (var i = 0; i < n; i += 1) {
            var v = st.sparkAt(i);
            if (v < 0.0f) {
                havePrev = false;
            } else {
                var x = l + ((Limits.SPARK_N - n + i) * dx).toNumber();
                var vv = (v > SPARK_MAX) ? SPARK_MAX
                    : ((v < SPARK_MIN) ? SPARK_MIN : v);
                var y = b - ((vv - SPARK_MIN) / span * h).toNumber();
                dc.setColor(colorFor(v, st, light), Graphics.COLOR_TRANSPARENT);
                if (havePrev) {
                    dc.drawLine(px, py, x, y);
                } else {
                    dc.drawPoint(x, y);
                }
                px = x;
                py = y;
                havePrev = true;
            }
        }
        dc.setPenWidth(1);
    }

    function drawL(dc as Graphics.Dc, st as FieldState, g as Geom,
                   fg as Number, light as Boolean) as Void {
        var h = g.bottom - g.top;
        // Tall slots get two text rows (HR | pace, then artifacts | battery),
        // short ones a single row.
        var tall = h >= 170;
        var top = g.top;
        var ah = h * 36 / 100;
        var rh = h * (tall ? 15 : 18) / 100;
        var qh = tall ? h * 10 / 100 : 0;
        if (st.valid) {
            // Value in the middle, zone marker to its right when it fits.
            g.band(top, top + ah);
            var w = g.r - g.l;
            var cx = g.l + w / 2;
            var used = putAlpha(dc, st, light, cx, top + ah / 2, w * 60 / 100,
                                ah * 94 / 100);
            var zw = w / 2 - used / 2;
            if (zw > 20) {
                putZone(dc, st, light, cx + used / 2 + zw / 2, top + ah / 2,
                        zw, ah / 2);
            }
        } else {
            putAlphaStack(dc, st, g, light, top, ah, true);
        }
        var y = top + ah;
        if (tall) {
            putRow(dc, g, fg, y, rh,
                   [st.hrText + " " + st.sUnitBpm,
                    st.paceText + " " + st.paceUnit]);
            putRow(dc, g, fg, y + rh, qh, [st.artifactText, st.batteryText]);
        } else {
            putRow(dc, g, fg, y, rh,
                   [st.hrText, st.paceText, st.artifactText]);
        }
        y += rh + qh + 2;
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
            drawL(dc, st, g, fg, light);
        } else if (tier == TIER_M) {
            drawM(dc, st, g, fg, light, w);
        } else {
            drawS(dc, st, g, light);
        }
    }
}
