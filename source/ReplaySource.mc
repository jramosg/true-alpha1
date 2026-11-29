import Toybox.Lang;
import Toybox.Math;

// DEBUG BUILDS ONLY (the (:debug) annotation keeps this class out of release
// builds). A deterministic synthetic strap so the field runs in the simulator
// without a real one. It drives the same SensorManager entry points as the
// ANT+ receiver, so the lock, queue, beat clock and gap handling are all
// exercised.
//
// The series: HR ramps 120 -> 170 bpm over RAMP_MS and then holds, with a
// 4 s respiratory modulation (15 breaths/min, +-4.5 %) and +-6 ms noise, plus
// artifacts: a premature beat followed by a compensatory pause (every 53rd
// beat), a single missed beat (every 131st) and a 5 s signal gap (every 307th).
(:debug)
class ReplaySource {
    private const RAMP_MS = 420000;
    private const HR_START = 120.0f;
    private const HR_END = 170.0f;
    private const MAX_BEATS_PER_CALL = 16;

    private var _sensors as SensorManager;
    private var _t0 as Number = -1;
    private var _nextBeatMs as Number = 0;
    private var _beatIdx as Number = 0;
    private var _seed as Number = 4242;
    private var _pause as Float = 0.0f;

    public function initialize(sensors as SensorManager) {
        _sensors = sensors;
    }

    // Generates every beat that ended up to nowMs (timer ms).
    public function advance(nowMs as Number) as Void {
        if (_t0 < 0) {
            _t0 = nowMs;
            _sensors.onAntBattery(87);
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

    // A speed in m/s that follows the HR ramp (2.8 -> 4.2 m/s, 5:57 -> 3:58
    // per km), so the pace readout can be checked without GPS.
    public function speed() as Float {
        var frac = (_nextBeatMs >= RAMP_MS) ? 1.0f
            : _nextBeatMs.toFloat() / RAMP_MS;
        return 2.8f + 1.4f * frac;
    }

    private function noise() as Number {
        _seed = (_seed * 75 + 74) % 65537;
        return (_seed % 13) - 6;
    }

    private function emit() as Void {
        var t = _nextBeatMs;
        var frac = (t >= RAMP_MS) ? 1.0f : t.toFloat() / RAMP_MS;
        var hr = HR_START + (HR_END - HR_START) * frac;
        var base = 60000.0f / hr;
        var phase = 2.0f * Math.PI.toFloat() * t / 4000.0f;
        var rr = base * (1.0f + 0.045f * Math.sin(phase));
        rr = (rr + noise()).toFloat();
        _beatIdx += 1;

        if (_pause > 0.0f) {
            rr = _pause;
            _pause = 0.0f;
        } else if (_beatIdx % 307 == 0) {
            _sensors.onAntBeatGap();
            _nextBeatMs += 5000;
            return;
        } else if (_beatIdx % 131 == 0) {
            rr = rr * 2.0f;
        } else if (_beatIdx % 53 == 0) {
            rr = rr * 0.62f;
            _pause = base * 1.38f;
        }
        _sensors.onAntBeat((hr + 0.5f).toNumber(), rr);
        _nextBeatMs += (rr + 0.5f).toNumber();
    }
}
