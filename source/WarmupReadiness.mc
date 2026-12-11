import Toybox.Lang;
import Toybox.Math;

// Live submaximal warm-up DFA alpha1 readiness tracker.
//
// Implements the exact same physiological protocol and HR-adjusted residual
// scoring curve as TrueAlpha1 Lab (`session_readiness.py` + `readiness.py`):
// - Active window: timerSec in [180, 720] (minutes 3..12 of the session)
// - Quality gate : valid, !transitional, artifactPct < 3%, HR in [100, hrCap]
// - Locks once 6 clean evaluations are collected, refines until minute 12
// - Pure scalar state (< 1 KB RAM, zero hot-path allocations)
// - Updates on-device EWMA baseline in Application.Storage at most once/session
class WarmupReadiness {
    private const WIN_START_S = 180;
    private const WIN_END_S = 720;
    private const MIN_EVALS = 6;
    private const MIN_HR = 100;
    private const DEFAULT_HR_CAP = 160;
    private const MAX_ART_PCT = 3.0f;
    private const HR_SLOPE = -0.005f;
    private const SD_FLOOR = 0.05f;
    private const EWMA_ALPHA = 0.20f;
    private const MIN_BASE_SESSIONS = 3;
    private const DISPLAY_HOLD_S = 60;

    private var _mode as Number = ReadinessMode.AUTO;
    private var _labBaseA1 as Float = 0.0f;
    private var _labBaseHr as Number = 0;
    private var _hrCap as Number = DEFAULT_HR_CAP;

    // On-device persisted baseline snapshot loaded at init/reset
    private var _baseA1 as Float = 0.0f;
    private var _baseHr as Float = 0.0f;
    private var _baseVar as Float = 0.0025f;
    private var _baseCount as Number = 0;

    // Current session warm-up accumulators
    private var _sumA1 as Float = 0.0f;
    private var _sumHr as Float = 0.0f;
    private var _count as Number = 0;
    private var _locked as Boolean = false;
    private var _frozen as Boolean = false;
    private var _persisted as Boolean = false;
    private var _lockSec as Number = -1;

    // Outputs
    private var _warmupA1 as Float = Limits.FIT_NONE;
    private var _warmupHr as Float = 0.0f;
    private var _score as Float = Limits.FIT_NONE;
    private var _zScore as Float = 0.0f;
    private var _calibrating as Boolean = false;

    public function initialize() {
        loadBaseline();
    }

    public function configure(cfg as SettingsData) as Void {
        _mode = cfg.readinessMode;
        _labBaseA1 = cfg.warmupBaseA1;
        _labBaseHr = cfg.warmupBaseHr;
        _hrCap = (cfg.hrVt1Cap >= 110 && cfg.hrVt1Cap <= 210)
            ? cfg.hrVt1Cap : DEFAULT_HR_CAP;
        if (_locked) {
            recomputeScore();
        }
    }

    public function reset() as Void {
        _sumA1 = 0.0f;
        _sumHr = 0.0f;
        _count = 0;
        _locked = false;
        _frozen = false;
        _persisted = false;
        _lockSec = -1;
        _warmupA1 = Limits.FIT_NONE;
        _warmupHr = 0.0f;
        _score = Limits.FIT_NONE;
        _zScore = 0.0f;
        _calibrating = false;
        loadBaseline();
    }

    public function loadBaseline() as Void {
        _baseA1 = Settings.getRdBaseA1();
        _baseHr = Settings.getRdBaseHr();
        _baseVar = Settings.getRdBaseVar();
        _baseCount = Settings.getRdCount();
    }

    // Exact shared asymmetric mapping with Python readiness.submax_z_to_score().
    public static function zToScore(z as Float) as Float {
        var val = 78.0f;
        if (z >= 0.0f) {
            val = 78.0f + 20.0f * (z / (z + 0.65f));
        } else {
            var neg = -z;
            val = 78.0f - 78.0f * (neg / (neg + 1.80f));
        }
        if (val < 5.0f) {
            return 5.0f;
        }
        if (val > 96.0f) {
            return 96.0f;
        }
        return val;
    }

    // Feed one new Alpha1Engine evaluation while the activity timer is running.
    // Returns true on the exact evaluation that first locks the verdict.
    public function onEval(timerSec as Number, nowSec as Number,
                           alpha1 as Float, artPct as Float,
                           transitional as Boolean, hr as Number) as Boolean {
        if (_mode == ReadinessMode.OFF || _frozen) {
            return false;
        }
        if (timerSec > WIN_END_S) {
            _frozen = true;
            commitBaseline();
            return false;
        }
        if (timerSec < WIN_START_S || transitional || artPct >= MAX_ART_PCT) {
            return false;
        }
        if (alpha1 < 0.20f || alpha1 > 1.80f || hr < MIN_HR || hr > _hrCap) {
            return false;
        }

        _sumA1 += alpha1;
        _sumHr += hr.toFloat();
        _count += 1;

        if (_count < MIN_EVALS) {
            return false;
        }

        var firstLock = !_locked;
        _locked = true;
        if (firstLock) {
            _lockSec = nowSec;
        }
        _warmupA1 = _sumA1 / _count.toFloat();
        _warmupHr = _sumHr / _count.toFloat();
        recomputeScore();
        return firstLock;
    }

    private function recomputeScore() as Void {
        var useLab = (_mode == ReadinessMode.LAB
                      && _labBaseA1 >= 0.30f && _labBaseHr >= 90);
        if (useLab) {
            _calibrating = false;
            var adj = _warmupA1 - HR_SLOPE * (_warmupHr - _labBaseHr.toFloat());
            _zScore = (adj - _labBaseA1) / 0.08f;
            _score = zToScore(_zScore);
            return;
        }
        if (_baseCount < MIN_BASE_SESSIONS || _baseA1 <= 0.0f) {
            _calibrating = true;
            _score = Limits.FIT_NONE;
            _zScore = 0.0f;
            return;
        }
        _calibrating = false;
        var sd = Math.sqrt(_baseVar).toFloat();
        if (sd < SD_FLOOR) {
            sd = SD_FLOOR;
        }
        var adjAuto = _warmupA1 - HR_SLOPE * (_warmupHr - _baseHr);
        _zScore = (adjAuto - _baseA1) / sd;
        _score = zToScore(_zScore);
    }

    // Persist on-device EWMA baseline once per session (flash-friendly).
    public function commitBaseline() as Void {
        if (_persisted || !_locked || _mode != ReadinessMode.AUTO) {
            return;
        }
        _persisted = true;
        if (_baseCount <= 0 || _baseA1 <= 0.0f) {
            _baseA1 = _warmupA1;
            _baseHr = _warmupHr;
            _baseVar = SD_FLOOR * SD_FLOOR;
            _baseCount = 1;
        } else {
            var adj = _warmupA1 - HR_SLOPE * (_warmupHr - _baseHr);
            var diff = adj - _baseA1;
            var a = (_baseCount < 5)
                ? (1.0f / (_baseCount + 1).toFloat()) : EWMA_ALPHA;
            _baseA1 = _baseA1 + a * diff;
            _baseHr = _baseHr + a * (_warmupHr - _baseHr);
            _baseVar = (1.0f - a) * _baseVar + a * (diff * diff);
            if (_baseVar < SD_FLOOR * SD_FLOOR) {
                _baseVar = SD_FLOOR * SD_FLOOR;
            }
            if (_baseVar > 0.09f) {
                _baseVar = 0.09f;
            }
            _baseCount += 1;
        }
        Settings.setRdBaseline(_baseA1, _baseHr, _baseVar, _baseCount);
    }

    public function isLocked() as Boolean {
        return _locked;
    }

    public function isCalibrating() as Boolean {
        return _calibrating;
    }

    public function shouldShow(nowSec as Number) as Boolean {
        return _mode != ReadinessMode.OFF && _locked && _lockSec >= 0
            && (nowSec - _lockSec) <= DISPLAY_HOLD_S;
    }

    public function getWarmupA1() as Float {
        return _warmupA1;
    }

    public function getScore() as Float {
        return _score;
    }

    public function getZScore() as Float {
        return _zScore;
    }

    // Short human label for row2 / Edge card, e.g. "RDY 88" or "RDY CAL".
    public function formatBadge(prefix as String, calLabel as String) as String {
        if (!_locked) {
            return "";
        }
        if (_calibrating || _score < 0.0f) {
            return prefix + " " + calLabel;
        }
        return prefix + " " + (_score + 0.5f).toNumber().toString();
    }

    // Color code matching Layouts: 1=green (prime/ready), 4=amber (caution), 5=red (recover), 3=grey (cal)
    public function colorCode() as Number {
        if (!_locked || _calibrating || _score < 0.0f) {
            return 3;
        }
        if (_score >= 65.0f) {
            return 1;
        }
        if (_score >= 45.0f) {
            return 4;
        }
        return 5;
    }
}
