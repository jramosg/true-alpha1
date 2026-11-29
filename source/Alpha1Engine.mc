import Toybox.Lang;

// Per-beat verdict, also written to the FIT file (developer field rr_flag).
module BeatFlag {
    const OK = 0;         // used as received
    const CORRECTED = 1;  // the engine corrected it (rr_ms keeps the raw value)
    const REJECTED = 2;   // not used by the engine
    const GAP = 3;        // not a beat: the signal was lost here (rr_ms = 0)
}

// Why getAlpha1() is not valid right now (drives the text under the "--").
module Alpha1Reason {
    const NONE = 0;       // valid
    const WARMUP = 1;     // not enough beats in the window yet
    const ARTIFACTS = 2;  // too many artifacts in the window
    const GAP = 3;        // a signal gap is still inside the window
}

// =========================================================================
// STUB. NOT A DFA. This only fixes the interface the rest of the app uses,
// with a cheap deterministic stand-in so the field, FIT recording and the
// simulator replay all work end to end:
//
//   alpha1 = clamp((meanRR - 250 ms) / 250 ms, 0, 1.5)  over the last 64
//   accepted beats, valid after 30 beats, never during a gap, and not when
//   more than 20 % of the last 64 beats were rejected.
//
// The validated algorithm (research/dfa/, with the causal artifact
// correction) replaces the body of this class later. Keep the public
// methods, their meaning and the call pattern:
//
//   addBeat(rrMs, tMs)  once per beat, O(1)-light, from compute();
//   addGap()            the receivers lost beats: never bridge over it;
//   tick()              once per compute() (1 Hz): the place for the spread
//                       out heavy work, so one compute() stays short;
//   getBeatFlag()       verdict for the beat just added (BeatFlag.*).
//
// tMs is a monotonic ms time axis of the beat ends (beat clock re-anchored
// across gaps), not a wall clock.
// =========================================================================
class Alpha1Engine {
    private const MIN_BEATS = 30;
    private const MAX_ARTIFACT_PCT = 20.0f;
    private const MIN_RR_MS = 300.0f;
    private const MAX_RR_MS = 2000.0f;

    private var _ring as Array<Float> =
        new [Limits.ENGINE_WINDOW] as Array<Float>;
    private var _bad as Array<Boolean> =
        new [Limits.ENGINE_WINDOW] as Array<Boolean>;
    private var _n as Number = 0;          // beats seen (capped at the window)
    private var _next as Number = 0;       // next ring slot
    private var _totalBeats as Number = 0;
    private var _gapLeft as Number = 0;    // beats still to skip after a gap
    private var _flag as Number = BeatFlag.OK;
    private var _alpha1 as Float = 0.0f;
    private var _artifactPct as Float = 0.0f;
    private var _reason as Number = Alpha1Reason.WARMUP;

    public function initialize() {
        for (var i = 0; i < Limits.ENGINE_WINDOW; i += 1) {
            _ring[i] = 0.0f;
            _bad[i] = false;
        }
    }

    public function reset() as Void {
        _n = 0;
        _next = 0;
        _totalBeats = 0;
        _gapLeft = 0;
        _flag = BeatFlag.OK;
        _alpha1 = 0.0f;
        _artifactPct = 0.0f;
        _reason = Alpha1Reason.WARMUP;
    }

    public function addBeat(rrMs as Float, tMs as Number) as Void {
        var bad = (rrMs < MIN_RR_MS || rrMs > MAX_RR_MS);
        _flag = bad ? BeatFlag.REJECTED : BeatFlag.OK;
        _ring[_next] = rrMs;
        _bad[_next] = bad;
        _next = (_next + 1) % Limits.ENGINE_WINDOW;
        if (_n < Limits.ENGINE_WINDOW) {
            _n += 1;
        }
        _totalBeats += 1;
        if (_gapLeft > 0) {
            _gapLeft -= 1;
        }
    }

    public function addGap() as Void {
        _gapLeft = MIN_BEATS;
    }

    public function tick() as Void {
        var sum = 0.0f;
        var good = 0;
        var bad = 0;
        for (var i = 0; i < _n; i += 1) {
            if (_bad[i]) {
                bad += 1;
            } else {
                sum += _ring[i];
                good += 1;
            }
        }
        _artifactPct = (_n > 0) ? (100.0f * bad / _n) : 0.0f;
        if (_gapLeft > 0) {
            _reason = Alpha1Reason.GAP;
        } else if (_n < MIN_BEATS || good == 0) {
            _reason = Alpha1Reason.WARMUP;
        } else if (_artifactPct > MAX_ARTIFACT_PCT) {
            _reason = Alpha1Reason.ARTIFACTS;
        } else {
            _reason = Alpha1Reason.NONE;
            var a = (sum / good - 250.0f) / 250.0f;
            _alpha1 = (a < 0.0f) ? 0.0f : ((a > 1.5f) ? 1.5f : a);
        }
    }

    public function isValid() as Boolean {
        return _reason == Alpha1Reason.NONE;
    }

    public function getReason() as Number {
        return _reason;
    }

    // Only meaningful while isValid().
    public function getAlpha1() as Float {
        return _alpha1;
    }

    // Percent of the beats in the current window that were rejected or
    // corrected.
    public function getArtifactPct() as Float {
        return _artifactPct;
    }

    public function getBeatFlag() as Number {
        return _flag;
    }

    public function getTotalBeats() as Number {
        return _totalBeats;
    }
}
