import Toybox.Graphics;
import Toybox.Lang;
import Toybox.WatchUi;

// Native Garmin DataFieldAlert banner (API Level 3.2.0+, like Garmin's built-in
// Performance Condition popup). Shown once when submaximal warm-up readiness
// locks, even if the athlete is viewing another data screen or using a Small /
// Medium data-field slot. Auto-dismisses per device firmware (~4-5 s).
class ReadinessAlert extends WatchUi.DataFieldAlert {
    private var _title as String;
    private var _valueText as String;
    private var _tierText as String;
    private var _detailText as String;
    private var _accent as Number;

    public function initialize(title as String, valueText as String,
                               tierText as String, detailText as String,
                               accent as Number) {
        DataFieldAlert.initialize();
        _title = title;
        _valueText = valueText;
        _tierText = tierText;
        _detailText = detailText;
        _accent = accent;
    }

    public function onUpdate(dc as Graphics.Dc) as Void {
        var w = dc.getWidth();
        var h = dc.getHeight();
        var cx = w / 2;

        // High-contrast dark notification card with colored status bar/ring
        dc.setColor(Graphics.COLOR_BLACK, Graphics.COLOR_BLACK);
        dc.clear();

        // Top accent bar (edge-friendly and crisp on round bezels too)
        var barH = (h / 16 < 6) ? 6 : h / 16;
        dc.setColor(_accent, Graphics.COLOR_TRANSPARENT);
        dc.fillRectangle(0, 0, w, barH);
        dc.fillRectangle(0, h - barH, w, barH);

        // Title
        dc.setColor(Graphics.COLOR_LT_GRAY, Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, (h * 14) / 100, Graphics.FONT_XTINY, _title,
                    Graphics.TEXT_JUSTIFY_CENTER | Graphics.TEXT_JUSTIFY_VCENTER);

        // Hero readiness score (or CAL n/3)
        var numFont = (_valueText.length() <= 3)
            ? Graphics.FONT_NUMBER_HOT : Graphics.FONT_LARGE;
        if (dc.getTextWidthInPixels(_valueText, numFont) > (w * 78) / 100) {
            numFont = Graphics.FONT_MEDIUM;
        }
        dc.setColor(_accent, Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, (h * 45) / 100, numFont, _valueText,
                    Graphics.TEXT_JUSTIFY_CENTER | Graphics.TEXT_JUSTIFY_VCENTER);

        // Tier + actionable cue
        var tierFont = Graphics.FONT_SMALL;
        if (dc.getTextWidthInPixels(_tierText, tierFont) > (w * 82) / 100) {
            tierFont = Graphics.FONT_XTINY;
        }
        dc.setColor(Graphics.COLOR_WHITE, Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, (h * 72) / 100, tierFont, _tierText,
                    Graphics.TEXT_JUSTIFY_CENTER | Graphics.TEXT_JUSTIFY_VCENTER);

        // Anchor telemetry (e.g. "a1 1.02 · 134 bpm")
        dc.setColor(Graphics.COLOR_LT_GRAY, Graphics.COLOR_TRANSPARENT);
        dc.drawText(cx, (h * 86) / 100, Graphics.FONT_XTINY, _detailText,
                    Graphics.TEXT_JUSTIFY_CENTER | Graphics.TEXT_JUSTIFY_VCENTER);
    }
}
