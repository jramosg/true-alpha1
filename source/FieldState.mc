import Toybox.Lang;

// Everything onUpdate() needs, prepared once per second by compute().
// Texts are built in compute(), so drawing allocates nothing.
class FieldState {
    // Strings loaded once.
    public var sBattery as String = "";
    public var sArtifacts as String = "";
    public var sLap as String = "";
    public var sZoneAer as String = "";
    public var sZoneTrn as String = "";
    public var sZoneAna as String = "";
    public var sSearching as String = "";
    public var sNoRr as String = "";
    public var sWarmup as String = "";
    public var sSignal as String = "";
    public var sArtifactsHigh as String = "";
    public var sGap as String = "";
    public var sLowHr as String = "";
    public var sFlat as String = "";
    public var sUnitBpm as String = "";
    public var sUnitPaceKm as String = "";
    public var sUnitPaceMi as String = "";
    public var sUnitKmh as String = "";
    public var sUnitMph as String = "";

    public var valid as Boolean = false;
    public var alpha1 as Float = 0.0f;
    // A sharp HR change inside the window: the value is shown, marked.
    public var transitional as Boolean = false;
    public var alphaText as String = "--";
    public var statusText as String = "";
    public var artifactPct as Float = 0.0f;
    public var artifactText as String = "";
    public var hrText as String = "--";
    public var paceText as String = "--:--";
    public var paceUnit as String = "";
    public var batteryText as String = "";
    public var lapText as String = "";
    public var row2RightText as String = "";
    // Trend over recent valid evaluations: -2 unknown, -1 down, 0 steady, 1 up.
    public var trend as Number = -2;
    public var vt1 as Float = 0.75f;
    public var vt2 as Float = 0.50f;

    // Bike set (Alpha1Field.refreshBike): used when `bike` is true.
    public var bike as Boolean = false;
    public var hasPower as Boolean = false;
    public var sWatt as String = "";
    public var sAlphaShort as String = "";
    public var sLabelHr as String = "";
    public var sLabelSpeed as String = "";
    public var sUnitRpm as String = "";
    public var sUnitPct as String = "";
    public var sLabelCadence as String = "";
    public var sLabelReadiness as String = "";
    public var sRdyCal as String = "";
    public var sRdyTitle as String = "";
    public var sRdyPrime as String = "";
    public var sRdyReady as String = "";
    public var sRdyCaution as String = "";
    public var sRdyRecover as String = "";
    public var sRdyCalDesc as String = "";
    public var wText as String = "--";
    // Caption under the large power: "W 3s" ("W" when not averaged).
    public var wCaption as String = "";
    // Row-major, two per row, in order of priority: power, lap power, heart
    // rate, lap alpha1, alpha1 of the last N minutes, artifacts / battery.
    public var cells as Array<String> =
        ["", "", "", "", "", ""] as Array<String>;
    // 4x2 bike grid cells after live alpha1 (slots 1..7): label, value,
    // color code (0=fg, 1=lapAlpha1 zone, 2=alphaAvg zone, 3=grey,
    // 4=artifact severity, 5=red).
    public var bikeCardLabels as Array<String> =
        ["", "", "", "", "", "", ""] as Array<String>;
    public var bikeCardVals as Array<String> =
        ["", "", "", "", "", "", ""] as Array<String>;
    public var bikeCardColors as Array<Number> =
        [0, 0, 0, 0, 0, 0, 0] as Array<Number>;
    // alpha1 behind cells 3 and 4 (coloured by zone), -1 = none yet.
    public var lapAlpha1 as Float = -1.0f;
    public var alphaAvg as Float = -1.0f;

    private var _spark as Array<Float> =
        new [Limits.SPARK_N] as Array<Float>;
    private var _head as Number = 0;   // slot of the oldest sample
    private var _count as Number = 0;

    public function initialize() {
        clearSpark();
    }

    public function clearSpark() as Void {
        for (var i = 0; i < Limits.SPARK_N; i += 1) {
            _spark[i] = Limits.SPARK_NONE;
        }
        _head = 0;
        _count = 0;
    }

    // Limits.SPARK_NONE records "no valid alpha1 at that moment".
    public function pushSpark(value as Float) as Void {
        if (_count < Limits.SPARK_N) {
            _spark[(_head + _count) % Limits.SPARK_N] = value;
            _count += 1;
        } else {
            _spark[_head] = value;
            _head = (_head + 1) % Limits.SPARK_N;
        }
    }

    public function sparkCount() as Number {
        return _count;
    }

    // i = 0 is the oldest sample.
    public function sparkAt(i as Number) as Float {
        return _spark[(_head + i) % Limits.SPARK_N];
    }
}
