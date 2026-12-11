import Toybox.Graphics;
import Toybox.Lang;
import Toybox.Math;
import Toybox.Time;

// Live submaximal warm-up DFA alpha1 readiness tracker.
//
// Implements the exact same physiological protocol and HR-adjusted residual
// scoring curve as TrueAlpha1 Lab (`session_readiness.py` + `readiness.py`):
// - Active window: timerSec in [180, 720] (minutes 3..12 of the session)
// - Quality gate : valid, !transitional, artifactPct < 3%, HR in [100, hrCap]
// - Locks once 6 clean evaluations are collected, refines until minute 12
// - Split-session protection: if a warm-up was already committed within the
//   last 6 hours (e.g. saved warm-up followed by a separate 3x10' workout),
//   the second activity is ignored so fatigued intervals never pollute the
//   fresh warm-up baseline or re-trigger a false alert
// - Pure scalar state (< 1 KB RAM, zero hot-path allocations)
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
    // Split-session cooldown: 6 hours (21600 s).
    public const SPLIT_COOLDOWN_S = 21600;
    // Max slope for on-foot warm-up evaluations (6% = 0.06 rise/run).
    private const MAX_RUN_GRADE = 0.06f;
    private const MIN_GRADE_DIST_M = 15.0f;
    // Acute altitude hypoxia guard: >= 1600 m and >= +600 m above home baseline.
    private const ALT_HYPOXIC_M = 1600.0f;
    private const ALT_DELTA_M = 600.0f;
    private const ALT_UNSET = -9999.0f;

    private var _mode as Number = ReadinessMode.AUTO;
    private var _labBaseA1 as Float = 0.0f;
    private var _labBaseHr as Number = 0;
    private var _hrCap as Number = DEFAULT_HR_CAP;
    private var _bikeProfile as Boolean = false;

    // On-device persisted baseline snapshot loaded at init/reset
    private var _baseA1 as Float = 0.0f;
    private var _baseHr as Float = 0.0f;
    private var _baseVar as Float = 0.0025f;
    private var _baseAlt as Float = ALT_UNSET;
    private var _baseCount as Number = 0;
    private var _lastBaseTs as Number = 0;

    // Current session warm-up accumulators
    private var _sumA1 as Float = 0.0f;
    private var _sumHr as Float = 0.0f;
    private var _sumAlt as Float = 0.0f;
    private var _altCount as Number = 0;
    private var _count as Number = 0;
    private var _locked as Boolean = false;
    private var _frozen as Boolean = false;
    private var _persisted as Boolean = false;
    private var _suppressed as Boolean = false;
    private var _hypoxic as Boolean = false;
    private var _lockSec as Number = -1;
    // Previous evaluation altitude / distance for on-foot slope gating
    private var _prevAlt as Float? = null;
    private var _prevDist as Float = -1.0f;

    // Outputs
    private var _warmupA1 as Float = Limits.FIT_NONE;
    private var _warmupHr as Float = 0.0f;
    private var _warmupAlt as Float = ALT_UNSET;
    private var _score as Float = Limits.FIT_NONE;
    private var _zScore as Float = 0.0f;
    private var _calibrating as Boolean = false;

    public function initialize() {
        loadBaseline();
        checkSplitSession(nowEpochSec());
    }

    private function nowEpochSec() as Number {
        try {
            return Time.now().value();
        } catch (ex) {
        }
        return 0;
    }

    public function checkSplitSession(nowTs as Number) as Void {
        if (_lastBaseTs > 0 && nowTs >= _lastBaseTs
                && (nowTs - _lastBaseTs) < SPLIT_COOLDOWN_S) {
            _suppressed = true;
        } else {
            _suppressed = false;
        }
    }

    // Test hook to exercise split-session cooldown without touching Storage.
    public function setLastBaseTsForTest(lastTs as Number, nowTs as Number) as Void {
        _lastBaseTs = lastTs;
        checkSplitSession(nowTs);
    }

    // Test hook to set home altitude baseline without touching Storage.
    public function setBaseAltForTest(baseAlt as Float) as Void {
        _baseAlt = baseAlt;
    }

    public function isSuppressed() as Boolean {
        return _suppressed;
    }

    public function isHypoxic() as Boolean {
        return _hypoxic;
    }

    public function getWarmupAlt() as Float {
        return _warmupAlt;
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
        _sumAlt = 0.0f;
        _altCount = 0;
        _count = 0;
        _locked = false;
        _frozen = false;
        _persisted = false;
        _hypoxic = false;
        _lockSec = -1;
        _prevAlt = null;
        _prevDist = -1.0f;
        _warmupA1 = Limits.FIT_NONE;
        _warmupHr = 0.0f;
        _warmupAlt = ALT_UNSET;
        _score = Limits.FIT_NONE;
        _zScore = 0.0f;
        _calibrating = false;
        loadBaseline();
        checkSplitSession(nowEpochSec());
    }

    public function setBikeProfile(isBike as Boolean) as Void {
        if (isBike != _bikeProfile) {
            _bikeProfile = isBike;
            if (!_locked) {
                loadBaseline();
            }
        }
    }

    public function isBikeProfile() as Boolean {
        return _bikeProfile;
    }

    public function loadBaseline() as Void {
        _baseA1 = Settings.getRdBaseA1(_bikeProfile);
        _baseHr = Settings.getRdBaseHr(_bikeProfile);
        _baseVar = Settings.getRdBaseVar(_bikeProfile);
        _baseAlt = Settings.getRdBaseAlt();
        _baseCount = Settings.getRdCount(_bikeProfile);
        _lastBaseTs = Settings.getRdLastTs();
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
    // For on-foot activities (skipGradeCheck == false), skips evaluations on
    // steep climbs/descents (|grade| > 6%) when altitude & distance are valid.
    // Cycling with watts passes skipGradeCheck == true (watts include gravity).
    // Returns true on the exact evaluation that first locks the verdict.
    public function onEval(timerSec as Number, nowSec as Number,
                           alpha1 as Float, artPct as Float,
                           transitional as Boolean, hr as Number) as Boolean {
        return onEvalWithTerrain(timerSec, nowSec, alpha1, artPct,
                                 transitional, hr, null, -1.0f, true);
    }

    public function onEvalWithTerrain(timerSec as Number, nowSec as Number,
                                      alpha1 as Float, artPct as Float,
                                      transitional as Boolean, hr as Number,
                                      altM as Float?, distM as Float,
                                      skipGradeCheck as Boolean) as Boolean {
        var steep = false;
        if (!skipGradeCheck && altM != null && distM >= 0.0f) {
            var pa = _prevAlt;
            if (pa != null && _prevDist >= 0.0f) {
                var dd = distM - _prevDist;
                if (dd >= MIN_GRADE_DIST_M) {
                    var grade = (altM - pa).abs() / dd;
                    if (grade > MAX_RUN_GRADE) {
                        steep = true;
                    }
                }
            }
            _prevAlt = altM;
            _prevDist = distM;
        }
        if (_mode == ReadinessMode.OFF || _frozen || _suppressed || steep) {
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
        // Skip altitude accumulation on indoor sessions (no distance progress)
        // so trainer/virtual altitudes never pollute home altitude or trigger hypoxia.
        if (altM != null && distM > 0.0f && altM >= -450.0f && altM <= 6500.0f) {
            _sumAlt += altM;
            _altCount += 1;
        }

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
        if (_altCount > 0) {
            _warmupAlt = _sumAlt / _altCount.toFloat();
            _hypoxic = (_warmupAlt >= ALT_HYPOXIC_M
                && _baseAlt > -500.0f
                && (_warmupAlt - _baseAlt) >= ALT_DELTA_M);
        }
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

    // Persist on-device EWMA baseline (and split-session timestamp) once/session.
    public function commitBaseline() as Void {
        if (_persisted || !_locked || _suppressed || _mode == ReadinessMode.OFF) {
            return;
        }
        _persisted = true;
        var ts = nowEpochSec();
        // Do not pollute sea-level baseline during acute hypoxic altitude trips;
        // still persist lastTs so split-session protection holds at altitude.
        if (_mode == ReadinessMode.AUTO && !_hypoxic) {
            if (_baseCount <= 0 || _baseA1 <= 0.0f) {
                _baseA1 = _warmupA1;
                _baseHr = _warmupHr;
                _baseVar = SD_FLOOR * SD_FLOOR;
                if (_altCount > 0) {
                    _baseAlt = _warmupAlt;
                }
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
                if (_altCount > 0) {
                    _baseAlt = (_baseAlt > -500.0f)
                        ? (_baseAlt + a * (_warmupAlt - _baseAlt))
                        : _warmupAlt;
                }
                _baseCount += 1;
            }
        }
        _lastBaseTs = ts;
        Settings.setRdBaseline(_bikeProfile, _baseA1, _baseHr, _baseVar,
                               _baseCount, ts, _baseAlt);
    }

    public function isLocked() as Boolean {
        return _locked;
    }

    public function isCalibrating() as Boolean {
        return _calibrating;
    }

    public function shouldShow(nowSec as Number) as Boolean {
        return _mode != ReadinessMode.OFF && !_suppressed && _locked
            && _lockSec >= 0 && (nowSec - _lockSec) <= DISPLAY_HOLD_S;
    }

    public function getWarmupA1() as Float {
        return _warmupA1;
    }

    public function getWarmupHr() as Float {
        return _warmupHr;
    }

    public function getBaseCount() as Number {
        return _baseCount;
    }

    public function getScore() as Float {
        return _score;
    }

    public function getZScore() as Float {
        return _zScore;
    }

    // Short human label for row2 / Edge card, e.g. "RDY 88" or "RDY CAL".
    public function formatBadge(prefix as String, calLabel as String) as String {
        if (!_locked || _suppressed) {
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

    // 0=CAL, 1=PRIME (>=85), 2=READY (>=65), 3=CAUTION (>=45), 4=RECOVER (<45)
    public function tierCode() as Number {
        if (!_locked || _calibrating || _score < 0.0f) {
            return 0;
        }
        if (_score >= 85.0f) {
            return 1;
        }
        if (_score >= 65.0f) {
            return 2;
        }
        if (_score >= 45.0f) {
            return 3;
        }
        return 4;
    }

    // High-contrast Graphics color for the native DataFieldAlert notification.
    public function accentColor() as Number {
        var tier = tierCode();
        if (tier == 1) {
            return Graphics.COLOR_GREEN;
        }
        if (tier == 2) {
            return Graphics.COLOR_BLUE;
        }
        if (tier == 3) {
            return Graphics.COLOR_YELLOW;
        }
        if (tier == 4) {
            return Graphics.COLOR_RED;
        }
        return Graphics.COLOR_LT_GRAY;
    }
}
