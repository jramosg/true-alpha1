import Toybox.Graphics;
import Toybox.Lang;
import Toybox.System;
import Toybox.Test;

// Layout render & font-fit verification across slot geometries (only compiled
// by test.jungle).

function makeTestBikeState(hasPwr as Boolean) as FieldState {
    var st = new FieldState();
    st.sBattery = "Batt";
    st.sArtifacts = "Art";
    st.sLap = "Lap";
    st.sZoneAer = "AER";
    st.sZoneTrn = "TRN";
    st.sZoneAna = "ANA";
    st.sSearching = "Searching";
    st.sWarmup = "Warm-up";
    st.sUnitBpm = "bpm";
    st.sUnitKmh = "km/h";
    st.sWatt = "W";
    st.sAlphaShort = "A1";
    st.sLabelHr = "HR";
    st.sLabelSpeed = "SPD";
    st.sUnitRpm = "rpm";
    st.bike = true;
    st.hasPower = hasPwr;
    st.valid = true;
    st.alpha1 = 1.03f;
    st.alphaText = "1.03";
    st.trend = 0;
    st.artifactPct = 0.0f;
    st.artifactText = "Art 0%";
    st.hrText = "140";
    st.wText = hasPwr ? "207" : "140";
    st.wCaption = hasPwr ? "W 3s" : "bpm";
    st.lapAlpha1 = 1.02f;
    st.alphaAvg = 0.97f;
    st.bikeCardLabels[0] = hasPwr ? "Lap W" : "SPD";
    st.bikeCardVals[0] = hasPwr ? "208" : "31.4";
    st.bikeCardColors[0] = 0;
    st.bikeCardLabels[1] = hasPwr ? "HR" : "Art";
    st.bikeCardVals[1] = hasPwr ? "140" : "0%";
    st.bikeCardColors[1] = hasPwr ? 0 : 4;
    st.bikeCardLabels[2] = "Lap A1";
    st.bikeCardVals[2] = "1.02";
    st.bikeCardColors[2] = 1;
    st.bikeCardLabels[3] = "A1 3m";
    st.bikeCardVals[3] = "0.97";
    st.bikeCardColors[3] = 2;
    st.bikeFooterLeft = "Art 0%";
    st.bikeFooterRight = "95 rpm";
    for (var i = 0; i < 40; i += 1) {
        st.pushSpark(0.80f + (i % 7) * 0.05f);
    }
    return st;
}

function makeBmpDc(w as Number, h as Number) as Graphics.BufferedBitmap {
    var opts = { :width => w, :height => h };
    if (Graphics has :createBufferedBitmap) {
        return Graphics.createBufferedBitmap(opts).get()
            as Graphics.BufferedBitmap;
    }
    return new Graphics.BufferedBitmap(opts);
}

function checkCardMetrics(logger as Test.Logger, t as Tally, dc as Graphics.Dc,
                          sw as Number, sh as Number,
                          isRound as Boolean) as Void {
    var minLh = dc.getFontHeight(Graphics.FONT_XTINY);
    var c1H = isRound ? (sh * 42 / 100) / 2 : (sh * 38 / 100) / 2;
    var c1Lh = c1H * 28 / 100;
    if (c1Lh < minLh) { c1Lh = minLh; }
    var c1Vh = (c1H - c1Lh) * 98 / 100;
    var c1W = (sw * 94 / 100 / 2) * 92 / 100;
    var fCard1 = Layouts.fit(dc, "208", Layouts.NUM_FONTS, c1W, c1Vh);
    var fCard1A = Layouts.fit(dc, "1.02", Layouts.NUM_FONTS, c1W, c1Vh);
    var fHeroA1 = Layouts.fit(dc, "1.57", Layouts.NUM_FONTS,
                              sw * 49 / 100, (sh * 30 / 100) * 64 / 100);

    var c2H = (sh / 2 - (sh / 2 * 39 / 100)) / 2;
    var c2Lh = c2H * 28 / 100;
    if (c2Lh < minLh) { c2Lh = minLh; }
    var c2Vh = (c2H - c2Lh) * 98 / 100;
    var fCard2 = Layouts.fit(dc, "208", Layouts.NUM_FONTS, c1W, c2Vh);

    Harness.emit(logger, "A1UI|screen=" + sw + "x" + sh
        + "|xtiny=" + minLh
        + "|tiny=" + dc.getFontHeight(Graphics.FONT_TINY)
        + "|small=" + dc.getFontHeight(Graphics.FONT_SMALL)
        + "|med=" + dc.getFontHeight(Graphics.FONT_MEDIUM)
        + "|large=" + dc.getFontHeight(Graphics.FONT_LARGE)
        + "|nmild=" + dc.getFontHeight(Graphics.FONT_NUMBER_MILD)
        + "|nmed=" + dc.getFontHeight(Graphics.FONT_NUMBER_MEDIUM)
        + "|nhot=" + dc.getFontHeight(Graphics.FONT_NUMBER_HOT)
        + "|card1_208=" + dc.getFontHeight(fCard1)
        + "(w=" + dc.getTextWidthInPixels("208", fCard1) + "/" + c1W + ")"
        + "|card1_102=" + dc.getFontHeight(fCard1A)
        + "|card2_208=" + dc.getFontHeight(fCard2)
        + "|heroA1=" + dc.getFontHeight(fHeroA1));

    t.checks += 1;
    if (!isRound && dc.getFontHeight(fCard1) <= minLh) {
        t.bad("1-Field center card font not larger than XTINY");
    }
    t.checks += 1;
    if (dc.getTextWidthInPixels("208", fCard1) > c1W
            || dc.getFontHeight(fCard1) > c1Vh) {
        t.bad("1-Field center card overflows box");
    }
}

(:test)
function t_layouts_render_and_fonts(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var ds = System.getDeviceSettings();
    var sw = ds.screenWidth;
    var sh = ds.screenHeight;
    var isRound = (ds.screenShape != System.SCREEN_SHAPE_RECTANGLE);
    var slots = [
        [sw, sh],
        [sw, sh / 2],
        [sw, sh / 3],
        [sw, sh / 4],
        [sw / 2, sh / 5]
    ] as Array<Array<Number> >;
    var stPwr = makeTestBikeState(true);
    var stNoPwr = makeTestBikeState(false);
    var stWarm = makeTestBikeState(true);
    stWarm.valid = false;
    stWarm.alphaText = "--";
    stWarm.statusText = "Warm-up 75s";

    for (var i = 0; i < slots.size(); i += 1) {
        var bmp = makeBmpDc(slots[i][0], slots[i][1]);
        var dc = bmp.getDc();
        if (i == 0) {
            checkCardMetrics(logger, t, dc, sw, sh, isRound);
        }
        Layouts.draw(dc, stPwr, Graphics.COLOR_WHITE, 0);
        Layouts.draw(dc, stPwr, Graphics.COLOR_BLACK, 0);
        Layouts.draw(dc, stNoPwr, Graphics.COLOR_WHITE, 0);
        Layouts.draw(dc, stWarm, Graphics.COLOR_WHITE, 0);
        t.checks += 1;
    }
    return t.report("layouts_render_and_fonts", logger);
}
