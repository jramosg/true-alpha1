import Toybox.Lang;
import Toybox.Math;

// Per-beat verdicts (research/dfa/SPEC.md section 2). They are also written
// to the FIT file (rr_flag). GAP is not a beat: it marks where the signal was
// lost (the rr_ms next to it is 0).
module BeatFlag {
    const OK = 0;        // used as received
    const MISSED = 1;    // an interval split into k >= 2 beats
    const EXTRA = 2;     // several intervals merged into fewer beats
    const ECTOPIC = 3;   // same number of beats, redistributed
    const OUTLIER = 4;   // replaced by the median, or kept with no reference
    const DROPPED = 5;   // pending when a gap came: never classified
    const GAP = 6;       // marker, not a beat
}

// Why getAlpha1() is not valid (SPEC section 5, the gate, in order).
module Alpha1Reason {
    const OK = 0;
    const WARMUP = 1;      // no 120 s of corrected RR since the last gap
    const FEW_BEATS = 2;   // fewer than N_MIN beats in the window (HR < 50)
    const ARTIFACTS = 3;   // 3 % or more of the window was corrected
    const BURST = 4;       // more than RUN_MAX corrected beats in a row
    const DEGENERATE = 5;  // no fluctuation to measure (constant RR)
    const GAPS = 6;        // short signal gaps inside the window leave too
                           // little of it to measure (SPEC 4.6.1)
}

// DFA alpha1 of the last 120 s of RR, with the causal artifact corrector,
// ported line by line from research/dfa/SPEC.md (float32 reference:
// research/dfa/dfa_f32.py). Monkey C's Float is IEEE binary32 with no fused
// multiply-add and Math.ln(Float) returns a Float, so the operation order of
// the SPEC is kept; where a rewrite is bit-identical (see the comments) it is
// said so.
//
// Calls, all from compute() (1 Hz), none allocates and every loop is bounded:
//
//   addBeat(rrMs)  once per beat. The verdict of a raw beat needs LOOK = 5
//                  more beats, so it is final ~2 s later: read it from the
//                  classified queue (clsSize / clsRr / clsFlag / clsPop).
//   markGap(ms)    the signal was lost for ms (-1: unknown). Up to G_SOFT_MS
//                  the window is kept and the beat after the hole carries a
//                  junction mark (SPEC 4.6.1); in any other case nothing is
//                  bridged and the window starts again (SPEC 4.6).
//   tick()         once per compute(): one evaluation phase per call, an
//                  evaluation every ENGINE_PERIOD (10) calls. P0 = snapshot,
//                  transitional marker, gate and centring; P1 = LDL' of the
//                  smoothness priors and the forward solve; P2 = the backward
//                  solve and the profile; P3..P9 = the 13 DFA scales, two per
//                  phase. The SPEC (section 8) has 5 phases, the heaviest of
//                  15 k float operations; the simulator's watchdog trips when
//                  that one runs twice in one call, a margin too small to
//                  trust on a watch. Here no phase is more than about half
//                  as heavy, and the result is the same. The result replaces
//                  the shown one when the evaluation completes.
//   reset()        a new activity.
//
// Everything an evaluation needs lives in members, so a phase can be resumed
// by the next call; beats that arrive in between only touch the ring.
class Alpha1Engine {
    // --- SPEC section 2: constants. Not private on purpose: the unit tests
    // and tests/verify_project.py compare each one with the SPEC table. ---
    static const K = Limits.ENGINE_K;
    static const CAP = Limits.ENGINE_CAP;
    static const TAU_MIN = 0.15f;
    static const TAU_MATCH_MIN = 0.04f;
    static const TAU_MAX = 0.30f;
    // 4.4.1 compensated short-long pair rule: adopted. 4.4.2 low heart rate
    // opening of the TAU_MIN floor: implemented, validated, OFF by default
    // (it breaks the harmonic-lock test, SPEC 4.4.2). classify() reads the
    // pair flag here and the low-HR one from the member _lowHr (set from
    // LOWHR_ENABLED), which only the unit tests may change.
    static const PAIR_ENABLED = true;
    static const TAU_DIP = 0.08f;
    static const LOWHR_ENABLED = false;
    static const M_LOW = 600.0f;
    static const M_SPAN = 300.0f;
    static const TAU_OPEN = 0.10f;
    // 4.6.1 short signal gap: adopted (the window survives a hole of up to
    // G_SOFT_MS and every window with a junction is transitional).
    static const SOFT_GAP_ENABLED = true;
    static const G_SOFT_MS = 6000;
    static const JMAX = Limits.ENGINE_JMAX;
    static const VALID_NUM = 5;
    static const VALID_DEN = 6;
    // Bit 7 of the per-beat flag byte: "this beat follows a gap".
    static const JUNC = 0x80;
    static const MAD_K = 3.0f;
    static const TAU_SEED = 0.25f;
    static const TAU_PREV = 0.08f;
    static const TAU_WIDE = 0.30f;
    static const RR_MIN = 240.0f;
    static const RR_MAX = 2000.0f;
    static const KMAX = 5;
    static const LOOK = 5;
    static const SEED_N = 3;
    static const RESEED_N = 6;
    static const W_MS = 120000.0f;
    static const N_MIN = 100;
    static const ART_MAX_PCT = 3.0f;
    static const RUN_MAX = 9;
    static const TRANS_BLOCK_MS = 10000.0f;
    static const TRANS_HALF_MS = 5000.0f;
    static const TRANS_REL = 0.10f;
    static const MU = 250000.0f;
    static const MS_MIN = 1.0e-6f;
    static const A_END = 250001.0f;
    static const A_NEAR = 1250001.0f;
    static const A_MID = 1500001.0f;
    static const B_END = -500000.0f;
    static const B_MID = -1000000.0f;
    // Scales 4..16, one weight each (round-to-float32 of the float64 value).
    static const W = [
        -0.364198118f, -0.266899973f, -0.187401593f, -0.120186664f,
        -0.0619624518f, -0.010605053f, 0.0353357047f, 0.0768941715f,
        0.114834085f, 0.149735421f, 0.182049006f, 0.212132245f,
        0.240273222f
    ] as Array<Float>;
    // The scale loop: box size = SCALE_MIN + index, SCALES_PER_PHASE of them
    // per phase (P3: 4 and 5, ..., P8: 14 and 15, P9: 16).
    private const SCALE_MIN = 4;
    private const SCALE_LAST = 12;
    private const SCALES_PER_PHASE = 2;

    // --- corrector (SPEC 3, 4) ---
    private var _ref as Array<Float> = new [Limits.ENGINE_K] as Array<Float>;
    private var _sort as Array<Float> = new [Limits.ENGINE_K] as Array<Float>;
    private var _refN as Number = 0;
    private var _refHead as Number = 0;
    private var _pend as Array<Float> =
        new [Limits.ENGINE_PEND] as Array<Float>;
    private var _pendN as Number = 0;
    private var _prev as Float = 0.0f;
    private var _hasPrev as Boolean = false;
    private var _outRun as Number = 0;
    // The next corrected beat follows a short gap (SPEC 4.6.1).
    private var _juncPending as Boolean = false;
    // SPEC 4.4.2 switch: LOWHR_ENABLED, i.e. off in the product.
    private var _lowHr as Boolean = LOWHR_ENABLED;

    // Corrected beats (ring) and the time they cover.
    private var _ring as Array<Float> = new [Limits.ENGINE_CAP] as Array<Float>;
    private var _flags as ByteArray = new [Limits.ENGINE_CAP]b;
    private var _ringHead as Number = 0;
    private var _ringN as Number = 0;
    private var _elapsed as Float = 0.0f;
    private var _full as Boolean = false;
    private var _afterGap as Boolean = false;
    private var _outTotal as Number = 0;

    // Evaluation work arrays: the window, then the factorisation (d, l1) and
    // the forward solution (u).
    private var _x as Array<Float> = new [Limits.ENGINE_CAP] as Array<Float>;
    private var _d as Array<Float> = new [Limits.ENGINE_CAP] as Array<Float>;
    private var _l1 as Array<Float> = new [Limits.ENGINE_CAP] as Array<Float>;
    private var _u as Array<Float> = new [Limits.ENGINE_CAP] as Array<Float>;

    // Raw beats with a final verdict, for the FIT arrays.
    private var _clsRr as Array<Float> = new [Limits.ENGINE_OUT] as Array<Float>;
    private var _clsFlag as ByteArray = new [Limits.ENGINE_OUT]b;
    private var _clsHead as Number = 0;
    private var _clsN as Number = 0;
    private var _clsLost as Number = 0;

    // Evaluation in progress: phase to run next (0 = none) and what it keeps.
    private var _phase as Number = 0;
    private var _tickN as Number = 0;
    private var _en as Number = 0;
    // Junctions of the window being evaluated (indices into it), taken in P0
    // and read by the scale phases.
    private var _junc as Array<Number> =
        new [Limits.ENGINE_JMAX] as Array<Number>;
    private var _jn as Number = 0;
    private var _eArt as Float = 0.0f;
    private var _eTrans as Boolean = false;
    private var _scale as Number = 0;
    private var _acc as Float = 0.0f;

    // What the field shows: the last completed evaluation.
    private var _valid as Boolean = false;
    private var _alpha1 as Float = 0.0f;
    private var _reason as Number = Alpha1Reason.WARMUP;
    private var _n as Number = 0;
    private var _artPct as Float = 0.0f;
    private var _trans as Boolean = false;
    private var _evalCount as Number = 0;

    private var _totalBeats as Number = 0;
    private var _lastFlag as Number = BeatFlag.OK;

    public function initialize() {
        for (var i = 0; i < K; i += 1) {
            _ref[i] = 0.0f;
            _sort[i] = 0.0f;
        }
        for (var i = 0; i < Limits.ENGINE_PEND; i += 1) {
            _pend[i] = 0.0f;
        }
        for (var i = 0; i < CAP; i += 1) {
            _ring[i] = 0.0f;
            _x[i] = 0.0f;
            _d[i] = 0.0f;
            _l1[i] = 0.0f;
            _u[i] = 0.0f;
        }
        for (var i = 0; i < Limits.ENGINE_OUT; i += 1) {
            _clsRr[i] = 0.0f;
        }
        for (var i = 0; i < Limits.ENGINE_JMAX; i += 1) {
            _junc[i] = 0;
        }
    }

    // A new activity: everything starts again, the beat counter included.
    public function reset() as Void {
        clearStream();
        _clsHead = 0;
        _clsN = 0;
        _clsLost = 0;
        _tickN = 0;
        _evalCount = 0;
        _outTotal = 0;
        _totalBeats = 0;
        _lastFlag = BeatFlag.OK;
        _afterGap = false;
        showNothing();
    }

    // TEST ONLY ((:debug): not in the release build): the vectors recorded
    // with the optional low-HR rule on (config.LOWHR_ENABLED, SPEC 4.4.2) need
    // it. Nothing in source/ calls it, so the product keeps LOWHR_ENABLED.
    (:debug)
    public function setLowHrForTest(on as Boolean) as Void {
        _lowHr = on;
    }

    // --- per beat (SPEC 4) ---

    // rrMs: one RR in ms, (ticks * 1000) / 1024 as the receivers compute it.
    public function addBeat(rrMs as Float) as Void {
        _totalBeats += 1;
        _pend[_pendN] = rrMs;
        _pendN += 1;
        // pendN <= LOOK + 1 here, so a beat costs at most one classify().
        while (_pendN > LOOK) {
            classify();
        }
    }

    // SPEC 4.6 and 4.6.1. The signal was lost for gapMs ms (-1: unknown, e.g.
    // a reconnection). The pending raw beats are dropped and a GAP marker goes
    // to the FIT queue in every case. A hole of at most G_SOFT_MS with a window
    // to keep (4.6.1) is a junction: the window, the reference and the clock
    // of the window stay, the next corrected beat is marked, whatever is
    // shown stays shown with the transitional mark and an evaluation in
    // progress goes on (its snapshot is independent; its result is marked
    // too, it arrives after the hole). Anything else is the hard reset: the
    // window is emptied, an evaluation in progress is thrown away and nothing
    // is interpolated.
    public function markGap(gapMs as Number) as Void {
        for (var j = 0; j < _pendN; j += 1) {
            clsPush(_pend[j], BeatFlag.DROPPED);
        }
        clsPush(0.0f, BeatFlag.GAP);
        if (SOFT_GAP_ENABLED && gapMs >= 0 && gapMs <= G_SOFT_MS
                && _ringN > 0) {
            _pendN = 0;
            _hasPrev = false;
            _outRun = 0;
            _juncPending = true;
            _trans = true;
            _eTrans = true;
            return;
        }
        clearStream();
        _afterGap = true;
        showNothing();
    }

    private function clearStream() as Void {
        _refN = 0;
        _refHead = 0;
        _pendN = 0;
        _hasPrev = false;
        _outRun = 0;
        _ringN = 0;
        _ringHead = 0;
        _elapsed = 0.0f;
        _full = false;
        _juncPending = false;
        _phase = 0;
    }

    // Nothing to show: no window, so "warm-up".
    private function showNothing() as Void {
        _valid = false;
        _alpha1 = 0.0f;
        _reason = Alpha1Reason.WARMUP;
        _n = 0;
        _artPct = 0.0f;
        _trans = false;
    }

    // SPEC 4.1: median of src[0..cnt-1] (of |src[i] - m| when dev) by
    // insertion sort into _sort.
    private function medianOf(src as Array<Float>, cnt as Number,
                              dev as Boolean, m as Float) as Float {
        var b = _sort;
        for (var i = 0; i < cnt; i += 1) {
            var v = src[i];
            if (dev) {
                v = (v - m).abs();
            }
            var j = i - 1;
            while (j >= 0 && b[j] > v) {
                b[j + 1] = b[j];
                j -= 1;
            }
            b[j + 1] = v;
        }
        var h = cnt / 2;
        return ((cnt % 2) == 1) ? b[h] : ((b[h - 1] + b[h]) * 0.5f);
    }

    // SPEC 4.2 from the unclamped tolerance.
    private function clampTol(t as Float, floor as Float) as Float {
        var r = (t < floor) ? floor : t;
        return (r > TAU_MAX) ? TAU_MAX : r;
    }

    // SPEC 4.4: the verdict on the oldest pending beat.
    private function classify() as Void {
        var pend = _pend;
        var r0 = pend[0];
        if (_refN < SEED_N) {
            var g = (_pendN < SEED_N) ? _pendN : SEED_N;
            var gm = medianOf(pend, g, false, 0.0f);
            var seedOk = true;
            for (var j = 0; j < g; j += 1) {
                var v = pend[j];
                if (v < RR_MIN || v > RR_MAX
                        || (v - gm).abs() > TAU_SEED * gm) {
                    seedOk = false;
                }
            }
            if (seedOk) {
                _prev = r0;
                _hasPrev = true;
                accept(1, r0, 1, BeatFlag.OK);
            } else {
                outlier(false, 0.0f);
            }
            return;
        }
        var m = medianOf(_ref, _refN, false, 0.0f);
        // 4.4.2: the floor of the normal tolerance opens at low heart rate.
        var floor = TAU_MIN;
        if (_lowHr && m > M_LOW) {
            var u = (m - M_LOW) / M_SPAN;
            if (u > 1.0f) {
                u = 1.0f;
            }
            floor = TAU_MIN + (TAU_OPEN * u);
        }
        // tol() of the SPEC three times (floor, TAU_MATCH_MIN, TAU_DIP) with
        // one MAD: same values, two sorts less (SPEC 4.2).
        var seeded = (_refN < K);
        var tb = TAU_SEED;
        var t = TAU_SEED;
        if (!seeded) {
            tb = (MAD_K * medianOf(_ref, _refN, true, m)) / m;
            t = clampTol(tb, floor);
        }
        var tm = seeded ? TAU_SEED : clampTol(tb, TAU_MATCH_MIN);
        var lo = (1.0f - t) * m;
        var hi = (1.0f + t) * m;
        var mlo = (1.0f - tm) * m;
        var mhi = (1.0f + tm) * m;
        // 4.4.1 compensated pair: a dip below the normal band followed by a
        // rise above it whose mean keeps the period is one ectopic pair.
        if (PAIR_ENABLED && _pendN >= 2) {
            var td = seeded ? TAU_SEED : clampTol(tb, TAU_DIP);
            var r1 = pend[1];
            if (r0 < (1.0f - td) * m && r1 > (1.0f + td) * m) {
                var pv = (r0 + r1) / 2.0f;
                if (pv >= mlo && pv <= mhi) {
                    accept(2, pv, 2, BeatFlag.ECTOPIC);
                    return;
                }
            }
        }
        var ok = (r0 >= lo && r0 <= hi);
        if (!ok && _hasPrev) {
            ok = ((r0 - _prev).abs() <= TAU_PREV * _prev)
                && ((r0 - m).abs() <= TAU_WIDE * m);
        }
        if (ok && r0 >= RR_MIN && r0 <= RR_MAX) {
            _prev = r0;
            _hasPrev = true;
            accept(1, r0, 1, BeatFlag.OK);
            return;
        }
        // Reconstruction by sums.
        var acc = 0.0f;
        var last = (_pendN < LOOK + 1) ? _pendN : (LOOK + 1);
        for (var j = 0; j < last; j += 1) {
            acc = acc + pend[j];
            var k = ((acc / m) + 0.5f).toNumber();
            if (k < 1 || k > KMAX || (j == 0 && k < 2)) {
                continue;
            }
            var v = acc / k.toFloat();
            if (v >= mlo && v <= mhi) {
                var flag = BeatFlag.MISSED;
                if (j > 0) {
                    flag = (k < j + 1) ? BeatFlag.EXTRA
                        : ((k == j + 1) ? BeatFlag.ECTOPIC : BeatFlag.MISSED);
                }
                accept(j + 1, v, k, flag);
                return;
            }
        }
        outlier(true, m);
    }

    // SPEC 4.5: c raw beats become k corrected ones of value v.
    private function accept(c as Number, v as Float, k as Number,
                            flag as Number) as Void {
        consume(c, flag);
        for (var i = 0; i < k; i += 1) {
            appendOut(v, flag);
        }
        if (flag == BeatFlag.OK) {
            refPush(v);
            _outRun = 0;
        } else {
            // SPEC 4.5: only an ECTOPIC reconstruction (same number of
            // beats, v inside the match band) goes back into the reference,
            // k times, before the reseed check: if that fires, ref is empty.
            // MISSED, EXTRA and OUTLIER never enter it.
            if (flag == BeatFlag.ECTOPIC) {
                for (var i = 0; i < k; i += 1) {
                    refPush(v);
                }
            }
            _outRun += 1;
            if (_outRun >= RESEED_N) {
                _refN = 0;
                _refHead = 0;
                _outRun = 0;
            }
        }
    }

    private function outlier(hasM as Boolean, m as Float) as Void {
        _outRun += 1;
        if (_outRun >= RESEED_N) {
            _refN = 0;
            _refHead = 0;
            _outRun = 0;
        }
        var r0 = _pend[0];
        consume(1, BeatFlag.OUTLIER);
        appendOut(hasM ? m : r0, BeatFlag.OUTLIER);
    }

    // The c oldest raw beats get their verdict and leave the pending list.
    private function consume(c as Number, flag as Number) as Void {
        var pend = _pend;
        for (var j = 0; j < c; j += 1) {
            clsPush(pend[j], flag);
        }
        for (var j = c; j < _pendN; j += 1) {
            pend[j - c] = pend[j];
        }
        _pendN -= c;
        _lastFlag = flag;
    }

    private function refPush(v as Float) as Void {
        _ref[_refHead] = v;
        _refHead += 1;
        if (_refHead == K) {
            _refHead = 0;
        }
        if (_refN < K) {
            _refN += 1;
        }
    }

    private function appendOut(v as Float, flag as Number) as Void {
        _ring[_ringHead] = v;
        _flags[_ringHead] = _juncPending ? (flag | JUNC) : flag;
        _juncPending = false;
        _ringHead += 1;
        if (_ringHead == CAP) {
            _ringHead = 0;
        }
        if (_ringN < CAP) {
            _ringN += 1;
        }
        if (!_full) {
            _elapsed = _elapsed + v;
            if (_elapsed >= W_MS) {
                _full = true;
                _afterGap = false;
            }
        }
        _outTotal += 1;
    }

    // The queue never grows: when the field is slow to drain it the oldest
    // entry goes (counted).
    private function clsPush(rr as Float, flag as Number) as Void {
        if (_clsN == Limits.ENGINE_OUT) {
            _clsHead = (_clsHead + 1) % Limits.ENGINE_OUT;
            _clsN -= 1;
            _clsLost += 1;
        }
        var at = (_clsHead + _clsN) % Limits.ENGINE_OUT;
        _clsRr[at] = rr;
        _clsFlag[at] = flag;
        _clsN += 1;
    }

    // --- evaluation (SPEC 5, 6, 8) ---

    // One phase per call, an evaluation every ENGINE_PERIOD calls.
    public function tick() as Void {
        var c = _tickN;
        _tickN = (c + 1) % Limits.ENGINE_PERIOD;
        if (c == 0) {
            startEvaluation();
        } else if (_phase != 0) {
            stepEvaluation();
        }
    }

    public function isEvaluating() as Boolean {
        return _phase != 0;
    }

    // The phase the next tick() will run: 0 = P0 (start), 1..9 = P1..P9.
    public function getTickPhase() as Number {
        return _tickN;
    }

    // Phase P0: snapshot of the window (newest beats whose sum is at most
    // W_MS), % of corrected beats, longest run, junctions (4.6.1),
    // transitional marker (5.1), the gate (steps 1 to 4 and 4b) and, if it
    // passes, the centring (E1).
    public function startEvaluation() as Void {
        var ring = _ring;
        var flags = _flags;
        var x = _x;
        var acc = 0.0f;
        var n = 0;
        var p = _ringHead;
        while (n < _ringN) {
            p = (p == 0) ? (CAP - 1) : (p - 1);
            var t = acc + ring[p];
            if (t > W_MS) {
                break;
            }
            acc = t;
            n += 1;
        }
        // p is now the newest excluded beat or the oldest kept one; start
        // from the oldest kept one.
        p = _ringHead - n;
        if (p < 0) {
            p += CAP;
        }
        var nf = 0;
        var run = 0;
        var best = 0;
        var bt = 0.0f;
        var bc = 0;
        var tt = 0.0f;
        var tc = 0;
        var hi = -1.0f;
        var lo = 1.0e9f;
        var jn = 0;
        var jover = false;
        for (var j = 0; j < n; j += 1) {
            var v = ring[p];
            x[j] = v;
            var fl = flags[p];
            if ((fl & JUNC) != 0 && j > 0) {
                if (jn < JMAX) {
                    _junc[jn] = j;
                    jn += 1;
                } else {
                    jover = true;
                }
            }
            if ((fl & 0x7F) != BeatFlag.OK) {
                nf += 1;
                run += 1;
                if (run > best) {
                    best = run;
                }
            } else {
                run = 0;
            }
            bt = bt + v;
            bc += 1;
            if (bt >= TRANS_BLOCK_MS) {
                var hr = (60000.0f * bc.toFloat()) / bt;
                if (hr > hi) {
                    hi = hr;
                }
                if (hr < lo) {
                    lo = hr;
                }
                tt = tt + bt;
                tc += bc;
                bt = 0.0f;
                bc = 0;
            }
            p += 1;
            if (p == CAP) {
                p = 0;
            }
        }
        if (bt >= TRANS_HALF_MS) {
            var hr = (60000.0f * bc.toFloat()) / bt;
            if (hr > hi) {
                hi = hr;
            }
            if (hr < lo) {
                lo = hr;
            }
        }
        var trans = false;
        if (hi >= 0.0f) {
            tt = tt + bt;
            tc += bc;
            var mean = (60000.0f * tc.toFloat()) / tt;
            trans = ((hi - lo) >= (TRANS_REL * mean));
        }
        // 4.6.1: a hole inside the window, or one right after its end.
        if (jn > 0 || jover || _juncPending) {
            trans = true;
        }
        _jn = jn;
        var art = (n > 0) ? ((100.0f * nf.toFloat()) / n.toFloat()) : 100.0f;

        var reason = Alpha1Reason.OK;
        if (!_full) {
            reason = Alpha1Reason.WARMUP;
        } else if (n < N_MIN) {
            reason = Alpha1Reason.FEW_BEATS;
        } else if (art >= ART_MAX_PCT) {
            reason = Alpha1Reason.ARTIFACTS;
        } else if (best > RUN_MAX) {
            reason = Alpha1Reason.BURST;
        } else if (jover) {
            reason = Alpha1Reason.GAPS;
        }
        if (reason != Alpha1Reason.OK) {
            _phase = 0;
            publish(false, 0.0f, reason, n, art, trans);
            return;
        }

        // E1: centre the window.
        var s = 0.0f;
        for (var j = 0; j < n; j += 1) {
            s = s + x[j];
        }
        var mean = s / n.toFloat();
        for (var j = 0; j < n; j += 1) {
            x[j] = x[j] - mean;
        }
        _en = n;
        _eArt = art;
        _eTrans = trans;
        _scale = 0;
        _acc = 0.0f;
        _phase = 1;
    }

    // Runs the next phase (P1 to P9) of the evaluation in progress.
    public function stepEvaluation() as Void {
        var ph = _phase;
        if (ph == 1) {
            factorize();
            forwardSolve();
            _phase = 2;
        } else if (ph == 2) {
            backwardSolve();
            profile();
            _phase = 3;
        } else if (ph >= 3) {
            var last = _scale + SCALES_PER_PHASE - 1;
            if (scales((last > SCALE_LAST) ? SCALE_LAST : last)) {
                if (_scale > SCALE_LAST) {
                    _phase = 0;
                    publish(true, 0.5f * _acc, Alpha1Reason.OK, _en, _eArt,
                            _eTrans);
                } else {
                    _phase = ph + 1;
                }
            }
        }
    }

    private function publish(show as Boolean, alpha as Float, reason as Number,
                             n as Number, art as Float, trans as Boolean)
            as Void {
        _valid = show;
        _alpha1 = alpha;
        _reason = reason;
        _n = n;
        _artPct = art;
        _trans = trans;
        _evalCount += 1;
    }

    // E2 (SPEC 6): detrend x with smoothness priors, lambda = 500: LDL' of the
    // pentadiagonal I + MU * D2'D2 (factorize), L u = x (forwardSolve), then
    // L' t = D^-1 u and x = x - t (backwardSolve). The running locals start at
    // 0.0f so the first rows need no special case: x - (0 * 0) is x exactly,
    // so the values are the SPEC's. The final x - t is folded into the
    // backward pass (t is only read two rows on).
    private function factorize() as Void {
        var n = _en;
        var d = _d;
        var l1 = _l1;
        var dm1 = 0.0f;   // d[i-1]
        var dm2 = 0.0f;   // d[i-2]
        var qm1 = 0.0f;   // MU / d[i-1]
        var qm2 = 0.0f;   // MU / d[i-2]
        var lm1 = 0.0f;   // l1[i-1]
        var edge = n - 2;
        for (var i = 0; i < n; i += 1) {
            var a = A_MID;
            var b = B_MID;
            if (i < 2 || i >= edge) {
                a = (i == 0 || i == n - 1) ? A_END : A_NEAR;
                b = (i == 0 || i == edge) ? B_END : B_MID;
            }
            var di = a - ((lm1 * lm1) * dm1);
            di = di - ((qm2 * qm2) * dm2);
            d[i] = di;
            var bi = b - ((lm1 * dm1) * qm1);
            var li = bi / di;
            l1[i] = li;
            qm2 = qm1;
            dm2 = dm1;
            dm1 = di;
            qm1 = MU / di;
            lm1 = li;
        }
    }

    private function forwardSolve() as Void {
        var n = _en;
        var x = _x;
        var d = _d;
        var l1 = _l1;
        var u = _u;
        var um1 = 0.0f;   // u[i-1]
        var um2 = 0.0f;   // u[i-2]
        var lm1 = 0.0f;   // l1[i-1]
        var qm2 = 0.0f;   // MU / d[i-2]
        for (var i = 0; i < n; i += 1) {
            var ui = x[i] - (lm1 * um1);
            ui = ui - (qm2 * um2);
            u[i] = ui;
            um2 = um1;
            um1 = ui;
            lm1 = l1[i];
            if (i >= 1) {
                qm2 = MU / d[i - 1];
            }
        }
    }

    private function backwardSolve() as Void {
        var n = _en;
        var x = _x;
        var d = _d;
        var l1 = _l1;
        var u = _u;
        var t1 = 0.0f;   // t[i+1]
        var t2 = 0.0f;   // t[i+2]
        for (var i = n - 1; i >= 0; i -= 1) {
            var di = d[i];
            var ti = u[i] / di;
            ti = ti - (l1[i] * t1);
            ti = ti - ((MU / di) * t2);
            x[i] = x[i] - ti;
            t2 = t1;
            t1 = ti;
        }
    }

    // E3: profile y_k = sum (x_i - mean) over the detrended window.
    private function profile() as Void {
        var n = _en;
        var x = _x;
        var s = 0.0f;
        for (var j = 0; j < n; j += 1) {
            s = s + x[j];
        }
        var mean = s / n.toFloat();
        var y = 0.0f;
        for (var j = 0; j < n; j += 1) {
            y = y + (x[j] - mean);
            x[j] = y;
        }
    }

    // E4: scales _scale .. last (box sizes 4 + index). Returns false, with
    // the evaluation closed as "degenerate", if a fluctuation is not above
    // MS_MIN. Resumes where the previous phase stopped (_scale).
    private function scales(last as Number) as Boolean {
        var n = _en;
        var x = _x;
        var jn = _jn;
        while (_scale <= last) {
            var sc = _scale + SCALE_MIN;
            var nb = n / sc;
            var sxx = (sc * (sc * sc - 1)).toFloat() / 12.0f;
            var half = (sc - 1).toFloat() * 0.5f;
            var scf = sc.toFloat();
            var tot = 0.0f;
            var nbv = 0;
            for (var b = 0; b < nb; b += 1) {
                var base = b * sc;
                // 4.6.1: a box that straddles a junction is left out.
                var skip = false;
                for (var q = 0; q < jn; q += 1) {
                    var jj = _junc[q];
                    if (jj > base && jj < base + sc) {
                        skip = true;
                    }
                }
                if (skip) {
                    continue;
                }
                nbv += 1;
                var sy = 0.0f;
                for (var j = 0; j < sc; j += 1) {
                    sy = sy + x[base + j];
                }
                var ybar = sy / scf;
                var sxy = 0.0f;
                var syy = 0.0f;
                var xc = -half;   // j - half, exact: increments of 1.0
                for (var j = 0; j < sc; j += 1) {
                    var dl = x[base + j] - ybar;
                    sxy = sxy + (xc * dl);
                    syy = syy + (dl * dl);
                    xc = xc + 1.0f;
                }
                var res = syy - ((sxy * sxy) / sxx);
                if (res < 0.0f) {
                    res = 0.0f;
                }
                tot = tot + res;
            }
            // 4.6.1: at least VALID_NUM / VALID_DEN of the boxes must be left.
            if (nbv * VALID_DEN < nb * VALID_NUM) {
                _phase = 0;
                publish(false, 0.0f, Alpha1Reason.GAPS, n, _eArt, _eTrans);
                return false;
            }
            var ms = tot / (nbv * sc).toFloat();
            if (!(ms > MS_MIN)) {
                _phase = 0;
                publish(false, 0.0f, Alpha1Reason.DEGENERATE, n, _eArt,
                        _eTrans);
                return false;
            }
            _acc = _acc + (W[_scale] * Math.ln(ms).toFloat());
            _scale += 1;
        }
        return true;
    }

    // --- what the field reads ---

    public function isValid() as Boolean {
        return _valid;
    }

    // Alpha1Reason of the last completed evaluation.
    public function getReason() as Number {
        return _reason;
    }

    // Only meaningful while isValid().
    public function getAlpha1() as Float {
        return _alpha1;
    }

    // % of the beats of the last evaluated window that were corrected.
    public function getArtifactPct() as Float {
        return _artPct;
    }

    // Beats in the last evaluated window (0 right after a gap).
    public function getWindowBeats() as Number {
        return _n;
    }

    // A sharp heart-rate change inside the last evaluated window: the value
    // may be inflated (SPEC 5.1). Only meaningful while isValid().
    public function isTransitional() as Boolean {
        return _trans;
    }

    // True while the window is refilling after a gap (and not at the start of
    // an activity).
    public function isAfterGap() as Boolean {
        return _afterGap;
    }

    public function getTotalBeats() as Number {
        return _totalBeats;
    }

    // Verdict of the most recent raw beat that got one (the verdict of a beat
    // arrives LOOK beats after it).
    public function getBeatFlag() as Number {
        return _lastFlag;
    }

    // Evaluations completed since reset(), the gated-out ones included.
    public function getEvalCount() as Number {
        return _evalCount;
    }

    // Raw beats with a final verdict, oldest first (BeatFlag.GAP entries mark
    // a gap and have rr 0).
    public function clsSize() as Number {
        return _clsN;
    }

    public function clsRr() as Float {
        return _clsRr[_clsHead];
    }

    public function clsFlag() as Number {
        return _clsFlag[_clsHead];
    }

    public function clsPop() as Void {
        if (_clsN > 0) {
            _clsHead = (_clsHead + 1) % Limits.ENGINE_OUT;
            _clsN -= 1;
        }
    }

    public function clsLost() as Number {
        return _clsLost;
    }

    // --- read-only views for the tests ---

    public function pendingCount() as Number {
        return _pendN;
    }

    // Corrected beats appended since reset().
    public function correctedCount() as Number {
        return _outTotal;
    }

    // The k-th newest corrected beat in the ring (0 = newest).
    public function correctedBack(k as Number) as Float {
        return _ring[(_ringHead - 1 - k + CAP) % CAP];
    }

    // The verdict of the k-th newest corrected beat (JUNC masked off).
    public function correctedFlagBack(k as Number) as Number {
        return _flags[(_ringHead - 1 - k + CAP) % CAP] & 0x7F;
    }

    // Seconds of RR still needed to fill the 120 s window (0 once full).
    public function getWarmupRemainingSec() as Number {
        if (_full) {
            return 0;
        }
        var rem = ((W_MS - _elapsed) / 1000.0f + 0.5f).toNumber();
        return (rem > 0) ? rem : 0;
    }
}
