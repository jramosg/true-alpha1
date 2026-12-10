import Toybox.Lang;
import Toybox.Math;

// DEBUG BUILDS ONLY (the (:debug) annotation keeps this class out of release
// builds). A deterministic synthetic strap so the field runs in the simulator
// without a real one. It drives the same SensorManager entry points as the
// ANT+ receiver, so the lock, queue and gap handling are all exercised, and
// the real Alpha1Engine computes alpha1 from what it sends.
//
// The RR series: a heart rate profile, AR(1) noise with coefficient phi
// (phi > 0 smooth and persistent = high alpha1, phi < 0 anti-persistent = low
// alpha1), quantised to 1/1024 s as a strap does, plus the artifacts of the
// scenario. The property debugScenario picks one (resources-debug):
//
//   0 demo         HR ramp 120 -> 170 bpm over 7 min, respiration, rare
//                  artifacts, one 5 s signal gap at 6 min (shorter than
//                  G_SOFT_MS: the window is kept and the value gets a ~)
//   1 aerobic      steady 140 bpm, alpha1 around 1.0
//   2 anaerobic    steady 172 bpm, alpha1 around 0.3
//   3 transitional HR step 125 -> 175 bpm 40 s before "now"
//   4 warm-up      steady, window empty at the start
//   5 artifacts    steady, an artifact pair every 12 beats
//   6 gap          steady, 8 s signal gap 12 s after "now" (longer than
//                  G_SOFT_MS: the window starts again)
//
// Scenarios 1, 2, 3, 5 and 6 first feed 130 s of beats straight into the
// engine ("pre-roll", so the screenshots do not wait two minutes), then go on
// live through the strap path. The pre-roll takes PREROLL_PER_CALL beats per
// compute() (the simulator's watchdog trips at about 90 beats in one call).
(:debug)
class ReplaySource {
    private const MAX_BEATS_PER_CALL = 16;
    private const RAMP_MS = 420000;
    private const PREROLL_MS = 130000;
    private const PREROLL_PER_CALL = 24;
    private const GAP_LEN_MS = 5000;

    private var _sensors as SensorManager;
    private var _engine as Alpha1Engine;
    private var _scn as Number;
    private var _t0 as Number = -1;
    private var _nextBeatMs as Number = 0;
    private var _beatIdx as Number = 0;
    private var _seed as Number = 4242;
    private var _ar as Float = 0.0f;
    private var _pause as Float = 0.0f;
    private var _gapDone as Boolean = false;
    private var _live as Boolean = true;

    public function initialize(sensors as SensorManager,
                               engine as Alpha1Engine) {
        _sensors = sensors;
        _engine = engine;
        _scn = Settings.number("debugScenario", 0);
        if (_scn >= 1 && _scn <= 6 && _scn != 4) {
            _nextBeatMs = -PREROLL_MS;
            _live = false;
        }
    }

    // Generates every beat that ended up to nowMs (timer ms).
    public function advance(nowMs as Number) as Void {
        if (_t0 < 0) {
            _t0 = nowMs;
            _sensors.onAntBattery(87);
        }
        if (_nextBeatMs < 0) {
            var fed = 0;
            while (_nextBeatMs < 0 && fed < PREROLL_PER_CALL) {
                emit();
                fed += 1;
            }
            if (_nextBeatMs < 0) {
                return;
            }
            // Live time starts now, after the pre-roll.
            _t0 = nowMs;
            _live = true;
        }
        var elapsed = nowMs - _t0;
        if (elapsed - _nextBeatMs > 5000) {
            // The clock jumped (simulator paused, host asleep): do not replay
            // the missed minutes in a burst, restart after a gap.
            _sensors.onAntBeatGap();
            _nextBeatMs = elapsed;
        }
        var calls = 0;
        while (_nextBeatMs <= elapsed && calls < MAX_BEATS_PER_CALL) {
            calls += 1;
            emit();
        }
    }

    // A speed in m/s that follows the HR (2.8 -> 4.2 m/s), so the pace
    // readout can be checked without GPS.
    public function speed() as Float {
        return 2.8f + 1.4f * ((hrAt(_nextBeatMs) - 120.0f) / 50.0f);
    }

    // Power in W that follows the HR like speed() does (150 -> 300 W), with a
    // little wobble, so the bike set has numbers in the simulator.
    public function power() as Number {
        // The wobble comes from the beat index, not noise(): that would
        // advance the RR generator's seed and change the replayed beats.
        return (150.0f + (speed() - 2.8f) * 107.0f
                + ((_beatIdx % 7) - 3) * 2).toNumber();
    }

    // Synthetic cadence (88..96 rpm) without touching the RR PRNG seed.
    public function cadence() as Number {
        return (88.0f + (speed() - 2.8f) * 5.0f
                + ((_beatIdx % 5) - 2)).toNumber();
    }

    private function noise() as Float {
        _seed = (_seed * 75 + 74) % 65537;
        return ((_seed % 2001) - 1000).toFloat() / 1000.0f;
    }

    // Heart rate (bpm) at t ms from "now".
    private function hrAt(t as Number) as Float {
        if (_scn == 0) {
            var frac = (t >= RAMP_MS) ? 1.0f : (t < 0) ? 0.0f
                : t.toFloat() / RAMP_MS;
            return 120.0f + 50.0f * frac;
        }
        if (_scn == 3) {
            // 125 bpm until -55 s, linear to 175 bpm at -40 s, then 175.
            var f = (t + 55000).toFloat() / 15000.0f;
            return 125.0f + 50.0f * ((f < 0.0f) ? 0.0f : (f > 1.0f) ? 1.0f : f);
        }
        return (_scn == 2) ? 172.0f : ((_scn == 1) ? 140.0f : 150.0f);
    }

    private function emit() as Void {
        var t = _nextBeatMs;
        var hr = hrAt(t);
        var base = 60000.0f / hr;
        var phi = (_scn == 2) ? -0.5f : ((_scn == 0) ? 0.4f : 0.5f);
        var amp = (_scn == 2) ? 0.025f : 0.018f;
        _ar = phi * _ar + noise();
        var rr = base * (1.0f + amp * _ar);
        if (_scn == 0) {
            var phase = 2.0f * Math.PI.toFloat() * t / 4000.0f;
            rr = rr * (1.0f + 0.03f * Math.sin(phase));
        }
        // One tick = 1/1024 s, as the strap sends it.
        rr = (((rr * 1.024f) + 0.5f).toNumber() * 1000.0f) / 1024.0f;
        _beatIdx += 1;

        if (_pause > 0.0f) {
            rr = _pause;
            _pause = 0.0f;
        } else if (_live && _scn == 0 && t >= 360000 && !_gapDone) {
            _gapDone = true;
            _sensors.onAntBeatGap();
            _nextBeatMs += GAP_LEN_MS;
            return;
        } else if (_live && _scn == 6 && t >= 12000 && !_gapDone) {
            _gapDone = true;
            _sensors.onAntBeatGap();
            _nextBeatMs += 8000;
            return;
        } else if (_scn == 0 && _beatIdx % 263 == 0) {
            rr = rr * 2.0f;
        } else if ((_scn == 0 && _beatIdx % 131 == 0)
                || (_scn == 5 && _beatIdx % 12 == 0)) {
            rr = rr * 0.62f;
            _pause = base * 1.38f;
        }
        if (_live) {
            _sensors.onAntBeat((hr + 0.5f).toNumber(), rr);
        } else {
            _engine.addBeat(rr);
        }
        _nextBeatMs += (rr + 0.5f).toNumber();
    }
}
