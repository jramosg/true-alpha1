import Toybox.Lang;

// The cycling numbers next to alpha1, all in fixed-size buffers and none of
// them touching the radios or the engine, so they are unit-tested on their
// own (tests-mc/source/Tests.mc).
//
//   power(n)    mean of the last n seconds of power (1 = instantaneous, 3 =
//               the usual "3 s power"). A missing sample (no meter, dropout)
//               is skipped, a 0 (coasting) counts.
//   lap power   mean over the seconds of the lap in which the timer ran,
//               zeros included, like the head unit's own lap average.
//   alpha1 avg  mean of the valid, non-transitional alpha1 evaluations of the
//               last N minutes. An evaluation covers 120 s of RR, so this is
//               a smoothed view for pacing, not a more accurate alpha1.
class BikeMetrics {
    private const MISSING = -1;

    private var _pw as Array<Number> = new [Limits.POWER_BUF] as Array<Number>;
    private var _pwHead as Number = 0;   // slot of the oldest sample
    private var _pwCount as Number = 0;
    private var _everPower as Boolean = false;

    private var _lapSum as Number = 0;
    private var _lapCount as Number = 0;

    private var _aVal as Array<Float> =
        new [Limits.ALPHA_WIN_CAP] as Array<Float>;
    private var _aSec as Array<Number> =
        new [Limits.ALPHA_WIN_CAP] as Array<Number>;
    private var _aHead as Number = 0;
    private var _aCount as Number = 0;

    public function initialize() {
        reset();
    }

    // New activity.
    public function reset() as Void {
        for (var i = 0; i < Limits.POWER_BUF; i += 1) {
            _pw[i] = MISSING;
        }
        for (var i = 0; i < Limits.ALPHA_WIN_CAP; i += 1) {
            _aVal[i] = 0.0f;
            _aSec[i] = 0;
        }
        _pwHead = 0;
        _pwCount = 0;
        _everPower = false;
        _aHead = 0;
        _aCount = 0;
        lapReset();
    }

    public function lapReset() as Void {
        _lapSum = 0;
        _lapCount = 0;
    }

    // Once per second. null = no power this second (no meter, dropout).
    public function pushPower(p as Number?) as Void {
        var v = (p != null && p >= 0) ? p : MISSING;
        if (v >= 0) {
            _everPower = true;
        }
        if (_pwCount < Limits.POWER_BUF) {
            _pw[(_pwHead + _pwCount) % Limits.POWER_BUF] = v;
            _pwCount += 1;
        } else {
            _pw[_pwHead] = v;
            _pwHead = (_pwHead + 1) % Limits.POWER_BUF;
        }
    }

    // Once per second while the activity timer runs.
    public function lapAddPower(p as Number?) as Void {
        if (p != null && p >= 0) {
            _lapSum += p;
            _lapCount += 1;
        }
    }

    // Mean of the last n seconds, or -1 when none of them had power. The
    // seconds counted are the n most recent ones, whether or not they had
    // power, so a dropout shortens the average instead of stretching it back
    // in time.
    public function power(n as Number) as Float {
        var m = (n < 1) ? 1 : ((n > Limits.POWER_BUF) ? Limits.POWER_BUF : n);
        if (m > _pwCount) {
            m = _pwCount;
        }
        var sum = 0;
        var cnt = 0;
        for (var i = 0; i < m; i += 1) {
            var v = _pw[(_pwHead + _pwCount - 1 - i) % Limits.POWER_BUF];
            if (v >= 0) {
                sum += v;
                cnt += 1;
            }
        }
        return (cnt > 0) ? sum.toFloat() / cnt.toFloat() : -1.0f;
    }

    // True when the latest sample has power: a meter is sending.
    public function hasPower() as Boolean {
        return _pwCount > 0
            && _pw[(_pwHead + _pwCount - 1) % Limits.POWER_BUF] >= 0;
    }

    // True once any valid power sample has been seen in this activity.
    public function everHadPower() as Boolean {
        return _everPower;
    }

    // Mean power of the lap so far, or -1 before the first sample.
    public function lapPower() as Float {
        return (_lapCount > 0)
            ? _lapSum.toFloat() / _lapCount.toFloat() : -1.0f;
    }

    public function lapPowerSeconds() as Number {
        return _lapCount;
    }

    // One valid, non-transitional alpha1 evaluation, at second `sec`.
    public function pushAlpha(sec as Number, a as Float) as Void {
        if (_aCount < Limits.ALPHA_WIN_CAP) {
            var i = (_aHead + _aCount) % Limits.ALPHA_WIN_CAP;
            _aVal[i] = a;
            _aSec[i] = sec;
            _aCount += 1;
        } else {
            _aVal[_aHead] = a;
            _aSec[_aHead] = sec;
            _aHead = (_aHead + 1) % Limits.ALPHA_WIN_CAP;
        }
    }

    // Mean alpha1 over the evaluations of the last windowSec seconds up to
    // nowSec, or -1 with fewer than Limits.ALPHA_WIN_MIN of them (a mean of
    // one or two evaluations is just the live value).
    public function alphaAvg(nowSec as Number, windowSec as Number) as Float {
        var sum = 0.0f;
        var cnt = 0;
        for (var i = 0; i < _aCount; i += 1) {
            var k = (_aHead + i) % Limits.ALPHA_WIN_CAP;
            if (nowSec - _aSec[k] < windowSec) {
                sum += _aVal[k];
                cnt += 1;
            }
        }
        return (cnt >= Limits.ALPHA_WIN_MIN) ? sum / cnt.toFloat() : -1.0f;
    }
}
