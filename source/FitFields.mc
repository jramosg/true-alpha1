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
//   2 (reserved)    was rr_ms UINT16[6] ms, rounded RR, in the builds before
//                   rr_ticks; not created any more, the id is never reused
//   3 rr_flag       UINT8[6]        BeatFlag of each of those beats
//   8 transitional  UINT8           1 = valid alpha1 over a sharp HR change
//  11 rr_ticks      UINT16[6] 1/1024 s
//                                  raw RR of the beats whose verdict became
//                                  final this second (about 5 beats late), in
//                                  the strap's own units, exact (ticksOf())
// The RECORD developer data is 4 + 4 + 1 + 12 + 6 = 27 bytes, the only size
// proven on a watch (fenix 7 Pro). The simulator crashed with 39 (rr_ms and
// rr_ticks together) and passed with 31; the watch's limit is unknown, so
// tests/verify_project.py fails above 31. Count before adding a RECORD field.
// A GAP marker (rr_ticks 0, flag 6) is the FIRST slot of the first
// recorded second after beats were lost: the activity timer was not running
// (no RECORD is written then, see VerdictFeed) or the engine's queue
// overflowed. The raw RR also needs the watch's recording set to "Every
// Second": with Smart Recording the records in between, and their arrays, are
// never written.
// SESSION (written once at the end, refreshed every few seconds):
//   4 alpha1_avg, 5 time_below_vt1_s, 6 time_below_vt2_s, 7 valid_pct,
//  12 warmup_a1, 13 warmup_readiness
// LAP (written once t_lap >= 120 s, reset on onTimerLap()):
//   9 lap_alpha1_avg, 10 lap_alpha1_end
//
// alpha1 and artifact_pct are written every second, with the sentinel when
// there is no value: the firmware repeats the last value of a field that was
// not updated (seen in the simulator, docs/FIT_FIELDS.md), and a stale alpha1
// must never look like a current one. The sentinel is the FIT invalid value
// of FLOAT32, 0xFFFFFFFF (default, "Compatible"; Connect draws -1.0 as an
// area) or, with fitInvalid off, -1.0 (Limits.FIT_NONE, "Audit"); also laps.
//// Arrays: DataField.createField() takes :count for array fields (SDK doc of
// createField). A shorter array is not relied on: the two arrays are always
// written at their full length, empty slots 0 (rr_ticks 0 = no beat). They are
// also written every second even when empty, so a firmware that repeats the
// last value of a field nobody updated can never duplicate beats. rr_ticks
// and rr_flag are two arrays of the same slots, written together (or none of
// them, with the writeFitRr setting off).
class FitFields {
    private var _alpha1 as FitContributor.Field? = null;
    private var _artifact as FitContributor.Field? = null;
    private var _flag as FitContributor.Field? = null;
    private var _ticks as FitContributor.Field? = null;
    private var _trans as FitContributor.Field? = null;
    private var _avg as FitContributor.Field? = null;
    private var _belowVt1 as FitContributor.Field? = null;
    private var _belowVt2 as FitContributor.Field? = null;
    private var _validPct as FitContributor.Field? = null;
    private var _lapAvg as FitContributor.Field? = null;
    private var _lapEnd as FitContributor.Field? = null;
    private var _warmupA1 as FitContributor.Field? = null;
    private var _warmupRdy as FitContributor.Field? = null;

    // The staged beats in whole ms: only for the unit tests (stagedRr()), not
    // written to the FIT since rr_ticks replaced rr_ms.
    private var _rrBuf as Array<Number> =
        new [Limits.RR_SLOTS] as Array<Number>;
    private var _flagBuf as Array<Number> =
        new [Limits.RR_SLOTS] as Array<Number>;
    private var _ticksBuf as Array<Number> =
        new [Limits.RR_SLOTS] as Array<Number>;
    private var _staged as Number = 0;
    private var _writeRr as Boolean = true;
    private var _failures as Number = 0;
    // The FIT invalid value is used instead of Limits.FIT_NONE.
    private var _compat as Boolean = false;
    private var _invalid as Float = Limits.FIT_NONE;

    // Builds the fields. Any failure leaves the app working without FIT data.
    // field == null (unit tests) creates no fields, only the staging arrays.
    public function initialize(field as WatchUi.DataField?,
                               writeRr as Boolean, compat as Boolean) {
        _writeRr = writeRr;
        if (compat) {
            var nan = invalidFloat();
            if (nan != null) {
                _invalid = nan;
                _compat = true;
            }
        }
        clearStage();
        if (field == null) {
            return;
        }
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
                _ticks = field.createField("rr_ticks", 11,
                    FitContributor.DATA_TYPE_UINT16,
                    { :mesgType => FitContributor.MESG_TYPE_RECORD,
                      :count => Limits.RR_SLOTS, :units => "1/1024 s" });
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
            _warmupA1 = field.createField("warmup_a1", 12,
                FitContributor.DATA_TYPE_FLOAT, ses);
            _warmupRdy = field.createField("warmup_readiness", 13,
                FitContributor.DATA_TYPE_FLOAT, ses);
            writeLap(Limits.FIT_NONE, Limits.FIT_NONE);
        } catch (ex) {
            _failures += 1;
        }
    }

    // The FLOAT32 invalid value of the FIT protocol, bytes FF FF FF FF (a
    // NaN). Built from its bytes: 0.0f / 0.0f aborts the app (Invalid Value)
    // and the quiet NaN 7FC00000 is written as is, which is not the invalid
    // value. Null if this VM does not keep the bit pattern (then the field
    // keeps writing -1.0).
    private function invalidFloat() as Float? {
        try {
            var ba = [0xFF, 0xFF, 0xFF, 0xFF]b;
            var opt = { :offset => 0, :endianness => Lang.ENDIAN_BIG };
            var v = ba.decodeNumber(Lang.NUMBER_FORMAT_FLOAT, opt) as Float;
            var back = [0, 0, 0, 0]b;
            back.encodeNumber(v, Lang.NUMBER_FORMAT_FLOAT, opt);
            for (var i = 0; i < 4; i += 1) {
                if (back[i] != 0xFF) {
                    return null;
                }
            }
            return v;
        } catch (ex) {
            return null;
        }
    }

    // What is written for v: Limits.FIT_NONE becomes the FIT invalid value
    // when the setting asks for it, every other value is unchanged.
    public function fitValue(v as Float) as Float {
        return (_compat && v == Limits.FIT_NONE) ? _invalid : v;
    }

    // For the debug log: "fields created / calls that threw".
    public function summary() as String {
        var made = [_alpha1, _artifact, _flag, _ticks, _trans, _avg,
                    _belowVt1, _belowVt2, _validPct, _lapAvg, _lapEnd,
                    _warmupA1, _warmupRdy];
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
            _ticksBuf[i] = 0;
        }
        _staged = 0;
    }

    public function hasRoom() as Boolean {
        return _staged < Limits.RR_SLOTS;
    }

    // The strap's own RR unit (1/1024 s) of an interval the receivers made
    // as (ticks * 1000.0f) / 1024.0f, or as a sum of whole ticks the same
    // way (AntHrmReceiver): the integer ticks, recovered exactly. Whole ms
    // (the old rr_ms field) cannot do it: 48 ms bins hold two ticks. rr is
    // exact in float32 and rr * 1.024f is ticks within two roundings (the
    // constant and the product), under 0.008 for ticks <= 65535, so adding
    // 0.5f and truncating never reaches a neighbour. Checked for every ticks
    // 1..65535 in numpy float32, and for 1..3072 on the VM by
    // t_fit_rr_ticks_roundtrip. 0 gives 0, which is what a GAP carries.
    public function ticksOf(rrMs as Float) as Number {
        return (rrMs * 1.024f + 0.5f).toNumber();
    }

    // Adds a beat (or a gap: rrMs 0) to this second's arrays if there is room.
    public function stage(rrMs as Float, flag as Number) as Void {
        if (_staged < Limits.RR_SLOTS) {
            _rrBuf[_staged] = (rrMs + 0.5f).toNumber();
            _ticksBuf[_staged] = ticksOf(rrMs);
            _flagBuf[_staged] = flag;
            _staged += 1;
        }
    }

    // What is staged for this second (unit tests).
    public function stagedCount() as Number {
        return _staged;
    }

    public function stagedRr(i as Number) as Number {
        return _rrBuf[i];
    }

    public function stagedFlag(i as Number) as Number {
        return _flagBuf[i];
    }

    public function stagedTicks(i as Number) as Number {
        return _ticksBuf[i];
    }

    // Every second: alpha1 and artifactPct are Limits.FIT_NONE when there is
    // no value (fitValue() may turn it into the FIT invalid value; setData is
    // never skipped, see the header); transitional is 1
    // only for a valid alpha1 over a sharp HR change.
    public function writeRecord(alpha1 as Float, artifactPct as Float,
                                transitional as Number) as Void {
        alpha1 = fitValue(alpha1);
        artifactPct = fitValue(artifactPct);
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
            var fl = _flag;
            var tk = _ticks;
            if (_writeRr && fl != null && tk != null) {
                tk.setData(_ticksBuf);
                fl.setData(_flagBuf);
            }
        } catch (ex) {
            _failures += 1;
        }
        clearStage();
    }

    public function writeSession(avg as Float, belowVt1 as Number,
                                 belowVt2 as Number, validPct as Float,
                                 warmupA1 as Float, warmupReadiness as Float)
            as Void {
        warmupA1 = fitValue(warmupA1);
        warmupReadiness = fitValue(warmupReadiness);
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
            var wa = _warmupA1;
            if (wa != null) {
                wa.setData(warmupA1);
            }
            var wr = _warmupRdy;
            if (wr != null) {
                wr.setData(warmupReadiness);
            }
        } catch (ex) {
            _failures += 1;
        }
    }

    public function writeLap(avg as Float, endAvg as Float) as Void {
        avg = fitValue(avg);
        endAvg = fitValue(endAvg);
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

// Which of the engine's final verdicts reach the FIT arrays. The engine keeps
// running while the activity timer is paused or stopped (the live alpha1 does
// not care), but the firmware writes no RECORD then: whatever was staged in
// such a second would be cleared and never written, and the analyzer would
// join the RR across the pause as if it were contiguous. So while the timer
// is not running the verdicts are drained and discarded, and the first second
// that is recorded again starts with a GAP marker, before any beat.
class VerdictFeed {
    // Beats were lost (or the timer stopped) since the last marker.
    private var _lost as Boolean = false;
    // Engine's clsLost() as of the last feed(): growth = beats overwritten in
    // its full queue, which also needs a marker.
    private var _lostSeen as Number = 0;

    // New activity (onTimerReset): the engine's counters start from 0 again.
    public function reset() as Void {
        _lost = false;
        _lostSeen = 0;
    }

    // The timer paused or stopped (callbacks): beats of the last recorded
    // second may or may not have reached the file, so mark the break in any
    // case. feed() notices a pause on its own too, this only closes the gap
    // when the pause is shorter than a verdict.
    public function markBreak() as Void {
        _lost = true;
    }

    // True when a marker is waiting for the next recorded second.
    public function markerDue() as Boolean {
        return _lost;
    }

    // Once per compute(), before FitFields.writeRecord(). Bounded: the engine
    // queue holds at most Limits.ENGINE_OUT verdicts, and so does the FIT
    // stage (Limits.RR_SLOTS per call).
    public function feed(timerOn as Boolean, e as Alpha1Engine,
                         fit as FitFields) as Void {
        var lost = e.clsLost();
        if (lost > _lostSeen) {
            _lost = true;
        }
        _lostSeen = lost;
        if (!timerOn) {
            if (e.clsSize() > 0) {
                _lost = true;
            }
            while (e.clsSize() > 0) {
                e.clsPop();
            }
            return;
        }
        if (_lost) {
            // The marker goes first and is never dropped for lack of room:
            // without room nothing is staged, so no beat can overtake it.
            if (!fit.hasRoom()) {
                return;
            }
            fit.stage(0.0f, BeatFlag.GAP);
            _lost = false;
        }
        while (fit.hasRoom() && e.clsSize() > 0) {
            fit.stage(e.clsRr(), e.clsFlag());
            e.clsPop();
        }
    }
}
