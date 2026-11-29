import Toybox.Lang;
import Toybox.Math;
import Toybox.System;
import Toybox.Test;

// Hand-written tests (the vector tests are generated, see
// scripts/gen_test_data.py). Run them with scripts/run_tests.sh.

// Float arithmetic as the SPEC assumes it: binary32, no fused multiply-add,
// Math.ln returns a Float.
(:test)
function t_float_semantics(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var e12 = 1.0f / 4096.0f;
    var a = 1.0f + e12;
    var c = 1.0f + 1.0f / 2048.0f;
    // a * a = 1 + 2^-11 + 2^-24: rounds to 1 + 2^-11 (a tie, to even). Fused,
    // the difference would be 2^-24 (0x33800000).
    t.flt("a*a - c is not fused", a * a - c, "00000000");
    t.flt("2^24 + 1 rounds to 2^24", 16777216.0f + 1.0f, "4b800000");
    t.flt("1/3", 1.0f / 3.0f, "3eaaaaab");
    t.flt("0.1 + 0.2", 0.1f + 0.2f, "3e99999a");
    t.flt("ticks 407 -> ms", Harness.rrOf(407), "43c6bb00");
    t.flt("(float)123456789", 123456789.toFloat(), "4ceb79a3");
    t.num("toNumber truncates", (2.99f).toNumber(), 2);
    t.num("Math.ln(Float) is a Float",
          (Math.ln(1.5f) instanceof Float) ? 1 : 0, 1);
    return t.report("float_semantics", logger);
}

// Math.ln against the correctly rounded float32 logarithm that dfa_f32.py
// uses, on a grid that spans the F^2 values of the DFA.
(:test)
function t_ln_matches_port(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var n = Vectors.LN_X.length() / 8;
    var exact = 0;
    var diffs = "";
    for (var i = 0; i < n; i += 1) {
        var xs = Vectors.LN_X.substring(8 * i, 8 * i + 8) as String;
        var x = Harness.hexToFloat(xs);
        var want = Vectors.LN_Y.substring(8 * i, 8 * i + 8) as String;
        var got = Harness.hex32(Math.ln(x).toFloat());
        t.checks += 1;
        if (got.equals(want)) {
            exact += 1;
        } else {
            diffs += " x=" + xs + " got=" + got + " want=" + want;
            // a different last bit is expected to be rare and tiny
            var d = (Harness.hexToFloat(got) - Harness.hexToFloat(want))
                .abs();
            if (d > 1.0e-6f) {
                t.bad("ln(" + xs + "): got " + got + ", want " + want);
            }
        }
    }
    Harness.emit(logger, "A1TEST|ln_table|points=" + n + "|bitExact=" + exact
                 + "|different=" + (n - exact) + diffs);
    return t.report("ln_matches_port", logger);
}

// A gap: pending raw beats are dropped (flag DROPPED, in order, before the
// GAP marker), the window is empty and nothing is shown.
(:test)
function t_gap_semantics(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var e = new Alpha1Engine();
    for (var i = 0; i < 12; i += 1) {
        e.addBeat(500.0f);
    }
    t.num("pending after 12 beats", e.pendingCount(), 5);
    t.num("corrected after 12 beats", e.correctedCount(), 7);
    e.addGap();
    var want = [0, 0, 0, 0, 0, 0, 0, 5, 5, 5, 5, 5, 6] as Array<Number>;
    t.num("queue size", e.clsSize(), want.size());
    for (var i = 0; i < want.size() && e.clsSize() > 0; i += 1) {
        t.num("queue[" + i + "]", e.clsFlag(), want[i]);
        t.flt("queue rr[" + i + "]", e.clsRr(),
              (want[i] == 6) ? "00000000" : "43fa0000");
        e.clsPop();
    }
    t.num("pending after gap", e.pendingCount(), 0);
    t.num("valid after gap", e.isValid() ? 1 : 0, 0);
    t.num("reason after gap", e.getReason(), Alpha1Reason.WARMUP);
    t.num("window after gap", e.getWindowBeats(), 0);
    t.num("after gap flag", e.isAfterGap() ? 1 : 0, 1);
    e.addBeat(500.0f);
    t.num("pending after the first beat", e.pendingCount(), 1);
    e.reset();
    t.num("reset: beats", e.getTotalBeats(), 0);
    t.num("reset: corrected", e.correctedCount(), 0);
    t.num("reset: after gap", e.isAfterGap() ? 1 : 0, 0);
    return t.report("gap_semantics", logger);
}

// A gap during an evaluation throws its result away: nothing is shown, no
// evaluation is counted, and a stray step does nothing.
(:test)
function t_gap_aborts_evaluation(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var v = Vectors.load(2);
    var ticks = v["ticks"] as Array<Number>;
    var e = new Alpha1Engine();
    for (var i = 0; i < ticks.size(); i += 1) {
        e.addBeat(Harness.rrOf(ticks[i]));
    }
    e.startEvaluation();
    t.num("gate passed: evaluating", e.isEvaluating() ? 1 : 0, 1);
    e.stepEvaluation();
    e.stepEvaluation();
    var evals = e.getEvalCount();
    t.num("still evaluating", e.isEvaluating() ? 1 : 0, 1);
    e.addGap();
    t.num("aborted", e.isEvaluating() ? 1 : 0, 0);
    t.num("valid after abort", e.isValid() ? 1 : 0, 0);
    t.num("reason after abort", e.getReason(), Alpha1Reason.WARMUP);
    e.stepEvaluation();
    t.num("a stray step completes nothing", e.getEvalCount(), evals);
    e.startEvaluation();
    t.num("evaluation after the gap: gated out", e.isEvaluating() ? 1 : 0, 0);
    t.num("reason", e.getReason(), Alpha1Reason.WARMUP);
    t.num("window", e.getWindowBeats(), 0);
    return t.report("gap_aborts_evaluation", logger);
}

// Hot path allocation: after one warm-up pass, feeding all the beats of a
// vector again and running evaluations leaves the used heap exactly where
// it was.
(:test)
function t_no_allocation_in_hot_path(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var v = Vectors.load(7);   // 08_ectopic_pairs: every correction path
    var ticks = v["ticks"] as Array<Number>;
    var e = new Alpha1Engine();
    var rr = new [ticks.size()] as Array<Float>;
    for (var i = 0; i < ticks.size(); i += 1) {
        rr[i] = Harness.rrOf(ticks[i]);
    }
    var used0 = 0;
    var used1 = 0;
    var ticksRun = 0;
    for (var pass = 0; pass < 2; pass += 1) {
        if (pass == 1) {
            used0 = System.getSystemStats().usedMemory;
        }
        for (var i = 0; i < rr.size(); i += 1) {
            e.addBeat(rr[i]);
            while (e.clsSize() > 0) {
                e.clsPop();
            }
            if (i % 5 == 4) {
                e.tick();
                ticksRun += 1;
            }
        }
        for (var k = 0; k < 10; k += 1) {
            e.startEvaluation();
            while (e.isEvaluating()) {
                e.stepEvaluation();
            }
        }
    }
    used1 = System.getSystemStats().usedMemory;
    Harness.emit(logger, "A1MEM|hot_path|used before=" + used0 + "|after="
                 + used1 + "|beats=" + (2 * rr.size()) + "|ticks=" + ticksRun
                 + "|evals=" + e.getEvalCount());
    t.num("used heap unchanged by the second pass", used1 - used0, 0);
    t.checks += 1;
    if (e.getEvalCount() < 20) {
        t.bad("too few evaluations ran: " + e.getEvalCount());
    }
    return t.report("no_allocation_in_hot_path", logger);
}

// Heap taken by the engine's fixed buffers (all of them are allocated in
// the constructor).
(:test)
function t_engine_memory(logger as Test.Logger) as Boolean {
    var before = System.getSystemStats().usedMemory;
    var e = new Alpha1Engine();
    var after = System.getSystemStats().usedMemory;
    Harness.emit(logger, "A1MEM|engine|bytes=" + (after - before)
                 + "|total=" + System.getSystemStats().totalMemory
                 + "|beats=" + e.getTotalBeats());
    var t = new Tally();
    t.checks += 1;
    if (after - before > 16384) {
        t.bad("the engine takes " + (after - before) + " bytes");
    }
    return t.report("engine_memory", logger);
}

// Time per phase at the largest window (vector 13: HR 238, the window holds
// the most beats) on the simulator. The simulator is NOT a watch: these
// numbers only compare the phases with each other.
(:test)
function t_phase_timing_worst_case(logger as Test.Logger) as Boolean {
    var v = Vectors.load(12);
    var ticks = v["ticks"] as Array<Number>;
    var e = new Alpha1Engine();
    var rr = new [ticks.size()] as Array<Float>;
    for (var i = 0; i < ticks.size(); i += 1) {
        rr[i] = Harness.rrOf(ticks[i]);
    }
    var t0 = System.getTimer();
    var beatMax = 0;
    for (var i = 0; i < rr.size(); i += 1) {
        var b0 = System.getTimer();
        e.addBeat(rr[i]);
        var bm = System.getTimer() - b0;
        if (bm > beatMax) {
            beatMax = bm;
        }
        while (e.clsSize() > 0) {
            e.clsPop();
        }
    }
    var beatsMs = System.getTimer() - t0;
    var reps = 30;
    var sum = new [Limits.ENGINE_PERIOD] as Array<Number>;
    var mx = new [Limits.ENGINE_PERIOD] as Array<Number>;
    for (var ph = 0; ph < Limits.ENGINE_PERIOD; ph += 1) {
        sum[ph] = 0;
        mx[ph] = 0;
    }
    for (var r = 0; r < reps; r += 1) {
        for (var ph = 0; ph < Limits.ENGINE_PERIOD; ph += 1) {
            var p0 = System.getTimer();
            if (ph == 0) {
                e.startEvaluation();
            } else {
                e.stepEvaluation();
            }
            var ms = System.getTimer() - p0;
            sum[ph] += ms;
            if (ms > mx[ph]) {
                mx[ph] = ms;
            }
        }
    }
    var line = "A1TIME|window=" + e.getWindowBeats() + "|valid="
        + e.isValid() + "|beats=" + rr.size() + " in " + beatsMs
        + " ms (worst addBeat " + beatMax + " ms)|reps=" + reps;
    for (var ph = 0; ph < Limits.ENGINE_PERIOD; ph += 1) {
        line += "|P" + ph + " mean=" + (sum[ph].toFloat() / reps).format("%.1f")
            + " max=" + mx[ph];
    }
    Harness.emit(logger, line);
    return true;
}

// Garbage in, no exception out, and the buffers stay inside their bounds:
// random RR (also far outside the physiological range), random gaps,
// evaluations through tick().
(:test)
function t_fuzz_robustness(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var e = new Alpha1Engine();
    var seed = 12345;
    var evals = 0;
    for (var i = 0; i < 6000; i += 1) {
        seed = (seed * 75 + 74) % 65537;
        var r = 400.0f + (seed % 101).toFloat();
        if (seed % 17 == 0) {
            r = (seed % 5000 + 1).toFloat();
        } else if (seed % 211 == 0) {
            r = 0.5f;
        } else if (seed % 313 == 0) {
            r = 100000.0f;
        }
        if (seed % 701 == 0) {
            e.addGap();
        }
        e.addBeat(r);
        if (i % 3 == 0) {
            e.tick();
        }
        if (e.clsSize() > Limits.ENGINE_OUT || e.pendingCount() > 5
                || e.getWindowBeats() > Limits.ENGINE_CAP) {
            t.bad("a buffer left its bounds at beat " + i);
        }
        if (e.clsSize() > 12) {
            while (e.clsSize() > 0) {
                e.clsPop();
            }
        }
        if (e.isValid()) {
            evals += 1;
        }
    }
    Harness.emit(logger, "A1TEST|fuzz|shown " + evals + " times|evals="
                 + e.getEvalCount() + "|queueLost=" + e.clsLost());
    t.checks += 1;
    return t.report("fuzz_robustness", logger);
}

// Mildly dirty data (0.4 % absurd values, a 400-500 ms texture) passes the
// gate now and then: the DFA runs on it and must give a finite number.
(:test)
function t_fuzz_light_dirty_data(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var e = new Alpha1Engine();
    var seed = 777;
    var shown = 0;
    var lo = 100.0f;
    var hi = -100.0f;
    for (var i = 0; i < 4000; i += 1) {
        seed = (seed * 75 + 74) % 65537;
        var r = 400.0f + (seed % 101).toFloat();
        if (seed % 251 == 0) {
            r = (seed % 3000 + 1).toFloat();
        }
        e.addBeat(r);
        if (i % 3 == 0) {
            e.tick();
        }
        while (e.clsSize() > 0) {
            e.clsPop();
        }
        if (e.isValid()) {
            shown += 1;
            var a = e.getAlpha1();
            t.checks += 1;
            if (!(a == a) || a < -1.0f || a > 3.0f) {
                t.bad("alpha1 out of range or NaN at beat " + i + ": " + a);
            }
            lo = (a < lo) ? a : lo;
            hi = (a > hi) ? a : hi;
        }
    }
    Harness.emit(logger, "A1TEST|fuzz_light|valid on " + shown
                 + " of 1334 ticks|alpha1 " + lo.format("%.3f") + ".."
                 + hi.format("%.3f") + "|evals=" + e.getEvalCount());
    t.checks += 1;
    if (shown == 0) {
        t.bad("the gate never passed: the DFA did not run");
    }
    return t.report("fuzz_light_dirty_data", logger);
}

// The strangest series possible: a constant RR (nothing to measure) passes
// the gate and must end as "degenerate", never as a number.
(:test)
function t_degenerate_constant_rr(logger as Test.Logger) as Boolean {
    var t = new Tally();
    var e = new Alpha1Engine();
    for (var i = 0; i < 400; i += 1) {
        e.addBeat(500.0f);
    }
    e.startEvaluation();
    while (e.isEvaluating()) {
        e.stepEvaluation();
    }
    t.num("constant RR: reason", e.getReason(), Alpha1Reason.DEGENERATE);
    t.num("constant RR: not shown", e.isValid() ? 1 : 0, 0);
    t.num("constant RR: window", e.getWindowBeats(), 240);
    t.num("constant RR: transitional", e.isTransitional() ? 1 : 0, 0);
    return t.report("degenerate_constant_rr", logger);
}
