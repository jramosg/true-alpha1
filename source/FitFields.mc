import Toybox.FitContributor;
import Toybox.Lang;
import Toybox.WatchUi;

// FIT developer fields. Ids and names are documented in docs/FIT_FIELDS.md and
// must match resources/fitcontributions/fitcontributions.xml.
//
// RECORD (once per second, while the activity timer runs, always written):
//   0 alpha1        FLOAT           Limits.FIT_NONE (-1.0) when not valid
//   1 artifact_pct  FLOAT   %       corrected beats in the last window;
//                                   Limits.FIT_NONE while the window is empty
//   2 rr_ms         UINT16[6] ms    raw RR of the beats whose verdict became
//                                   final this second (about 5 beats late)
//   3 rr_flag       UINT8[6]        BeatFlag of each of those beats
//   8 transitional  UINT8           1 = valid alpha1 over a sharp HR change
// SESSION (written once at the end, refreshed every few seconds):
//   4 alpha1_avg, 5 time_below_vt1_s, 6 time_below_vt2_s, 7 valid_pct
// LAP (written once t_lap >= 120 s, reset on onTimerLap()):
//   9 lap_alpha1_avg, 10 lap_alpha1_end
//
// alpha1 and artifact_pct are written every second, with the sentinel when
// there is no value: the firmware may repeat the last value of a field that
// was not updated, and a stale alpha1 must never look like a current one.
//// Arrays: DataField.createField() takes :count for array fields (SDK doc of
// createField). A shorter array is not relied on: the two arrays are always
// written at their full length, empty slots 0 (rr_ms 0 = no beat). They are
// also written every second even when empty, so a firmware that repeats the
// last value of a field nobody updated can never duplicate beats.
class FitFields {
    private var _alpha1 as FitContributor.Field? = null;
    private var _artifact as FitContributor.Field? = null;
    private var _rr as FitContributor.Field? = null;
    private var _flag as FitContributor.Field? = null;
    private var _trans as FitContributor.Field? = null;
    private var _avg as FitContributor.Field? = null;
    private var _belowVt1 as FitContributor.Field? = null;
    private var _belowVt2 as FitContributor.Field? = null;
    private var _validPct as FitContributor.Field? = null;
    private var _lapAvg as FitContributor.Field? = null;
    private var _lapEnd as FitContributor.Field? = null;

    private var _rrBuf as Array<Number> =
        new [Limits.RR_SLOTS] as Array<Number>;
    private var _flagBuf as Array<Number> =
        new [Limits.RR_SLOTS] as Array<Number>;
    private var _staged as Number = 0;
    private var _writeRr as Boolean = true;
    private var _failures as Number = 0;

    // Builds the fields. Any failure leaves the app working without FIT data.
    public function initialize(field as WatchUi.DataField, writeRr as Boolean) {
        _writeRr = writeRr;
        clearStage();
        try {
            var rec = { :mesgType => FitContributor.MESG_TYPE_RECORD };
            var ses = { :mesgType => FitContributor.MESG_TYPE_SESSION };
            var lap = { :mesgType => FitContributor.MESG_TYPE_LAP };
            _alpha1 = field.createField("alpha1", 0,
                FitContributor.DATA_TYPE_FLOAT, rec);
            _artifact = field.createField("artifact_pct", 1,
                FitContributor.DATA_TYPE_FLOAT,
                { :mesgType => FitContributor.MESG_TYPE_RECORD,
                  :units => "%" });
            if (writeRr) {
                _rr = field.createField("rr_ms", 2,
                    FitContributor.DATA_TYPE_UINT16,
                    { :mesgType => FitContributor.MESG_TYPE_RECORD,
                      :count => Limits.RR_SLOTS, :units => "ms" });
                _flag = field.createField("rr_flag", 3,
                    FitContributor.DATA_TYPE_UINT8,
                    { :mesgType => FitContributor.MESG_TYPE_RECORD,
                      :count => Limits.RR_SLOTS });
            }
            _trans = field.createField("transitional", 8,
                FitContributor.DATA_TYPE_UINT8, rec);
            _avg = field.createField("alpha1_avg", 4,
                FitContributor.DATA_TYPE_FLOAT, ses);
            _belowVt1 = field.createField("time_below_vt1_s", 5,
                FitContributor.DATA_TYPE_UINT32,
                { :mesgType => FitContributor.MESG_TYPE_SESSION,
                  :units => "s" });
            _belowVt2 = field.createField("time_below_vt2_s", 6,
                FitContributor.DATA_TYPE_UINT32,
                { :mesgType => FitContributor.MESG_TYPE_SESSION,
                  :units => "s" });
            _validPct = field.createField("valid_pct", 7,
                FitContributor.DATA_TYPE_FLOAT,
                { :mesgType => FitContributor.MESG_TYPE_SESSION,
                  :units => "%" });
            _lapAvg = field.createField("lap_alpha1_avg", 9,
                FitContributor.DATA_TYPE_FLOAT, lap);
            _lapEnd = field.createField("lap_alpha1_end", 10,
                FitContributor.DATA_TYPE_FLOAT, lap);
            writeLap(Limits.FIT_NONE, Limits.FIT_NONE);
        } catch (ex) {
            _failures += 1;
        }
    }

    // For the debug log: "fields created / calls that threw".
    public function summary() as String {
        var made = [_alpha1, _artifact, _rr, _flag, _trans, _avg, _belowVt1,
                    _belowVt2, _validPct, _lapAvg, _lapEnd];
        var n = 0;
        for (var i = 0; i < made.size(); i += 1) {
            n += (made[i] != null) ? 1 : 0;
        }
        return n + "/" + _failures;
    }

    public function clearStage() as Void {
        for (var i = 0; i < Limits.RR_SLOTS; i += 1) {
            _rrBuf[i] = 0;
            _flagBuf[i] = 0;
        }
        _staged = 0;
    }

    public function hasRoom() as Boolean {
        return _staged < Limits.RR_SLOTS;
    }

    // Adds a beat (or a gap: rrMs 0) to this second's arrays if there is room.
    public function stage(rrMs as Float, flag as Number) as Void {
        if (_staged < Limits.RR_SLOTS) {
            _rrBuf[_staged] = (rrMs + 0.5f).toNumber();
            _flagBuf[_staged] = flag;
            _staged += 1;
        }
    }

    // Every second: alpha1 and artifactPct are Limits.FIT_NONE when there is
    // no value (setData is never skipped, see the header); transitional is 1
    // only for a valid alpha1 over a sharp HR change.
    public function writeRecord(alpha1 as Float, artifactPct as Float,
                                transitional as Number) as Void {
        try {
            var a = _alpha1;
            if (a != null) {
                a.setData(alpha1);
            }
            var p = _artifact;
            if (p != null) {
                p.setData(artifactPct);
            }
            var t = _trans;
            if (t != null) {
                t.setData(transitional);
            }
            var rr = _rr;
            var fl = _flag;
            if (_writeRr && rr != null && fl != null) {
                rr.setData(_rrBuf);
                fl.setData(_flagBuf);
            }
        } catch (ex) {
            _failures += 1;
        }
        clearStage();
    }

    public function writeSession(avg as Float, belowVt1 as Number,
                                 belowVt2 as Number, validPct as Float)
            as Void {
        try {
            var a = _avg;
            var b1 = _belowVt1;
            var b2 = _belowVt2;
            var v = _validPct;
            if (a != null && b1 != null && b2 != null && v != null) {
                a.setData(avg);
                b1.setData(belowVt1);
                b2.setData(belowVt2);
                v.setData(validPct);
            }
        } catch (ex) {
            _failures += 1;
        }
    }

    public function writeLap(avg as Float, endAvg as Float) as Void {
        try {
            var a = _lapAvg;
            var e = _lapEnd;
            if (a != null) {
                a.setData(avg);
            }
            if (e != null) {
                e.setData(endAvg);
            }
        } catch (ex) {
            _failures += 1;
        }
    }
}
