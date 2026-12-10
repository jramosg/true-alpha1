import Toybox.Lang;
import Toybox.System;
import Toybox.Test;

// Test-only code (test.jungle): feeds the DFA test vectors to the real
// Alpha1Engine and compares every output with what research/dfa/dfa_f32.py
// (the independent float32 port) produced. See scripts/gen_test_data.py for
// the data format. Output lines are prefixed A1VEC / A1TEST / A1TIME / A1MEM.
module Harness {
    // alpha1 may differ from the float32 port by this much (SPEC section 10:
    // Math.ln may differ by an ulp); everything else must be identical.
    const ALPHA_TOL = 1.0e-4f;

    function hex32(f as Float) as String {
        var ba = new [4]b;
        ba.encodeNumber(f, Lang.NUMBER_FORMAT_FLOAT,
                        {:offset => 0, :endianness => Lang.ENDIAN_BIG});
        var s = "";
        for (var i = 0; i < 4; i += 1) {
            s += (ba[i] as Number).format("%02x");
        }
        return s;
    }

    function hexToFloat(s as String) as Float {
        var ba = new [4]b;
        for (var i = 0; i < 4; i += 1) {
            var h = s.substring(2 * i, 2 * i + 2) as String;
            var b = h.toNumberWithBase(16);
            ba[i] = (b != null) ? b : 0;
        }
        return ba.decodeNumber(Lang.NUMBER_FORMAT_FLOAT,
            {:offset => 0, :endianness => Lang.ENDIAN_BIG}) as Float;
    }

    // As the receivers compute it.
    function rrOf(ticks as Number) as Float {
        return (ticks.toFloat() * 1000.0f) / 1024.0f;
    }

    function emit(logger as Test.Logger, line as String) as Void {
        System.println(line);
        logger.debug(line);
    }

    // Feeds a vector through the synchronous evaluation: after the beats the
    // vector names, startEvaluation() and every phase back to back.
    function runVector(idx as Number, logger as Test.Logger) as Boolean {
        var v = Vectors.load(idx);
        var s = new Session(v);
        var ticks = v["ticks"] as Array<Number>;
        var gaps = v["gaps"] as Array<Number>;
        var gapMs = v["gapMs"] as Array<Number>;
        var eAfter = v["eAfter"] as Array<Number>;
        var gi = 0;
        var ei = 0;
        for (var i = 0; i < ticks.size(); i += 1) {
            while (gi < gaps.size() && gaps[gi] == i) {
                s.gap(gapMs[gi]);
                gi += 1;
            }
            s.beat(ticks[i]);
            if (ei < eAfter.size() && eAfter[ei] == i) {
                s.evaluateNow(ei);
                ei += 1;
            }
        }
        s.t.num("evaluations run", ei, eAfter.size());
        s.finish();
        return s.report(v["name"] as String, ticks.size(), eAfter.size(),
                        logger);
    }

    // Feeds the stream the way the data field does: the beats of each second,
    // then one tick() (one phase). Checks that every evaluation completes on
    // the tick the SPEC says, with the value the float32 port gives for the
    // window at its first phase, although beats keep arriving meanwhile.
    function runStream(v as Dictionary, logger as Test.Logger) as Boolean {
        var s = new Session(v);
        var ticks = v["ticks"] as Array<Number>;
        var gaps = v["gaps"] as Array<Number>;
        var gapMs = v["gapMs"] as Array<Number>;
        var perTick = v["perTick"] as Array<Number>;
        var eDone = v["eDone"] as Array<Number>;
        var eTick = v["eTick"] as Array<Number>;
        var gi = 0;
        var bi = 0;
        var ei = 0;
        var e = s.eng;
        for (var c = 0; c < perTick.size(); c += 1) {
            for (var k = 0; k < perTick[c]; k += 1) {
                while (gi < gaps.size() && gaps[gi] == bi) {
                    s.gap(gapMs[gi]);
                    gi += 1;
                }
                s.beat(ticks[bi]);
                bi += 1;
            }
            var before = e.getEvalCount();
            var phase = e.getTickPhase();
            s.t.num("tick " + c + " phase", phase, c % Limits.ENGINE_PERIOD);
            e.tick();
            s.sync();
            var done = e.getEvalCount() - before;
            if (done > 1) {
                s.t.bad("tick " + c + ": " + done + " evaluations completed");
            }
            if (done == 1) {
                if (ei >= eDone.size()) {
                    s.t.bad("tick " + c + ": unexpected evaluation");
                } else {
                    s.t.num("evaluation " + ei + " (first phase at tick "
                            + eTick[ei] + ") done tick", c, eDone[ei]);
                    s.compareEval(ei, "eval " + ei);
                    ei += 1;
                }
            }
        }
        s.t.num("evaluations completed", ei, eDone.size());
        s.t.num("beats fed", bi, ticks.size());
        s.finish();
        return s.report(v["name"] as String, ticks.size(), ei, logger);
    }
}

class Tally {
    public var checks as Number = 0;
    public var fails as Number = 0;
    public var first as String = "";

    public function bad(msg as String) as Void {
        if (fails == 0) {
            first = msg;
        }
        fails += 1;
    }

    public function num(name as String, got as Number, want as Number)
            as Void {
        checks += 1;
        if (got != want) {
            bad(name + ": got " + got + ", want " + want);
        }
    }

    // Float within tol of want (for averages, where the exact bits are not
    // the point).
    public function near(name as String, got as Float, want as Float,
                         tol as Float) as Void {
        checks += 1;
        var d = got - want;
        if (d > tol || d < -tol) {
            bad(name + ": got " + got + ", want " + want);
        }
    }

    public function flt(name as String, got as Float, wantHex as String)
            as Void {
        checks += 1;
        var h = Harness.hex32(got);
        if (!h.equals(wantHex)) {
            bad(name + ": got " + h + ", want " + wantHex);
        }
    }

    public function report(name as String, logger as Test.Logger) as Boolean {
        Harness.emit(logger, "A1TEST|" + name + "|checks=" + checks
                     + "|fails=" + fails
                     + ((fails > 0) ? "|first=" + first : ""));
        return fails == 0;
    }
}

// One engine fed from one vector, with the expected outputs alongside.
class Session {
    public var eng as Alpha1Engine = new Alpha1Engine();
    public var t as Tally = new Tally();
    public var alphaChecked as Number = 0;
    public var alphaExact as Number = 0;
    public var alphaMaxDiff as Float = 0.0f;

    private var _v as Dictionary;
    private var _raw as Array<Number>;
    private var _cHex as String;
    private var _cFlags as Array<Number>;
    private var _got as Array<Number>;
    private var _rawN as Number = 0;
    private var _gapMarks as Number = 0;
    private var _cSeen as Number = 0;

    public function initialize(v as Dictionary) {
        _v = v;
        _raw = v["raw"] as Array<Number>;
        _cHex = v["cHex"] as String;
        _cFlags = v["cFlags"] as Array<Number>;
        _got = new [_raw.size()] as Array<Number>;
        for (var i = 0; i < _got.size(); i += 1) {
            _got[i] = -1;
        }
        // A vector recorded with the optional low-HR rule on (SPEC 4.4.2,
        // config.LOWHR_ENABLED in its JSON) is replayed with it on; the
        // others use the engine's own default.
        if (v.hasKey("lowHr")) {
            eng.setLowHrForTest((v["lowHr"] as Number) == 1);
        }
    }

    public function beat(ticks as Number) as Void {
        eng.addBeat(Harness.rrOf(ticks));
        sync();
    }

    // gapMs: the length of the hole in ms, -1 when unknown (SPEC 4.6, 4.6.1).
    public function gap(gapMs as Number) as Void {
        eng.markGap(gapMs);
        sync();
    }

    // Collects what the engine produced since the last call: the verdicts of
    // raw beats (queue) and the corrected beats appended (ring), comparing
    // the corrected ones with the expected series as they appear.
    public function sync() as Void {
        var e = eng;
        while (e.clsSize() > 0) {
            var f = e.clsFlag();
            if (f == BeatFlag.GAP) {
                _gapMarks += 1;
            } else {
                if (_rawN < _got.size()) {
                    _got[_rawN] = f;
                }
                _rawN += 1;
            }
            e.clsPop();
        }
        var c = e.correctedCount();
        var k = c - _cSeen;
        for (var j = k - 1; j >= 0; j -= 1) {
            var idx = c - 1 - j;
            if (idx >= _cFlags.size()) {
                t.bad("corrected[" + idx + "] beyond the expected "
                      + _cFlags.size());
                continue;
            }
            t.checks += 1;
            var want = _cHex.substring(8 * idx, 8 * idx + 8) as String;
            var got = Harness.hex32(e.correctedBack(j));
            if (!got.equals(want)) {
                t.bad("corrected[" + idx + "]: got " + got + ", want "
                      + want);
            }
            t.num("corrected flag[" + idx + "]", e.correctedFlagBack(j),
                  _cFlags[idx]);
        }
        _cSeen = c;
    }

    // Synchronous evaluation: P0, then P1..P4 back to back.
    public function evaluateNow(k as Number) as Void {
        eng.startEvaluation();
        var steps = 0;
        while (eng.isEvaluating()) {
            eng.stepEvaluation();
            steps += 1;
        }
        t.checks += 1;
        if (steps >= Limits.ENGINE_PERIOD) {
            t.bad("evaluation " + k + " took " + steps + " steps");
        }
        compareEval(k, "eval " + k + " (after beat "
                    + (_v["eAfter"] as Array<Number>)[k] + ")");
    }

    public function compareEval(k as Number, label as String) as Void {
        var e = eng;
        var reason = (_v["eReason"] as Array<Number>)[k];
        t.num(label + " reason", e.getReason(), reason);
        t.num(label + " n", e.getWindowBeats(),
              (_v["eN"] as Array<Number>)[k]);
        t.flt(label + " artifact %", e.getArtifactPct(),
              (_v["eArt"] as Array<String>)[k]);
        t.num(label + " transitional", e.isTransitional() ? 1 : 0,
              (_v["eTrans"] as Array<Number>)[k]);
        t.num(label + " show", e.isValid() ? 1 : 0, (reason == 0) ? 1 : 0);
        var wantHex = (_v["eAlpha"] as Array<String>)[k];
        if (wantHex.length() > 0) {
            alphaChecked += 1;
            var got = e.getAlpha1();
            if (Harness.hex32(got).equals(wantHex)) {
                alphaExact += 1;
            }
            var d = (got - Harness.hexToFloat(wantHex)).abs();
            if (d > alphaMaxDiff) {
                alphaMaxDiff = d;
            }
            t.checks += 1;
            if (!(d <= Harness.ALPHA_TOL)) {
                t.bad(label + " alpha1: got " + Harness.hex32(got)
                      + ", want " + wantHex + ", diff " + d);
            }
        }
    }

    // After the last beat: every raw verdict, and the beats still pending
    // (the SPEC does not flush them: the vectors expect OK for them).
    public function finish() as Void {
        sync();
        var pend = eng.pendingCount();
        t.num("raw beats classified + pending", _rawN + pend, _raw.size());
        for (var i = 0; i < _raw.size(); i += 1) {
            if (i < _rawN) {
                t.num("raw flag[" + i + "]", _got[i], _raw[i]);
            } else {
                t.num("pending raw flag[" + i + "]", _raw[i], 0);
            }
        }
        t.num("corrected beats", _cSeen, _cFlags.size());
        var gaps = _v["gaps"] as Array<Number>;
        t.num("gap markers", _gapMarks, gaps.size());
    }

    public function report(name as String, beats as Number, evals as Number,
                           logger as Test.Logger) as Boolean {
        Harness.emit(logger, "A1VEC|" + name + "|beats=" + beats
                     + "|evals=" + evals + "|alpha=" + alphaChecked
                     + "|alphaBitExact=" + alphaExact
                     + "|maxAlphaDiff=" + alphaMaxDiff.format("%.3e")
                     + "|checks=" + t.checks + "|fails=" + t.fails
                     + ((t.fails > 0) ? "|first=" + t.first : "")
                     + "|" + ((t.fails == 0) ? "PASS" : "FAIL"));
        return t.fails == 0;
    }
}
