import Toybox.Graphics;
import Toybox.Lang;
import Toybox.Math;
import Toybox.Time;

// Live submaximal warm-up DFA alpha1 readiness tracker.
//
// Implements the shared physiological protocol and HR-adjusted residual
// scoring curve with TrueAlpha1 Lab (`session_readiness.py` + `readiness.py`):
// - Active window: timerSec in [180, 720] (minutes 3..12 of the session)
// - Quality gate : valid, !transitional, artifactPct < 3%, HR in [100, hrCap]
// - Locks once 6 clean evaluations are collected, refines until minute 12
// - Split-session protection: evaluated lazily on the first eval after 180 s;
//   if a warm-up was already committed within the last 6 hours (e.g. saved
//   warm-up followed by a separate 3x10' workout or bike->run brick), the
//   second activity is suppressed so fatigued intervals never pollute the
//   baseline or re-trigger a false alert
// - Pure scalar state (< 1 KB RAM, zero hot-path allocations)
class WarmupReadiness {
    private const WIN_START_S = 180;
    private const WIN_END_S = 720;
    // Minimum elapsed moving time required to commit on activity reset/save
    // (prevents false-start discards while keeping 8-10 min warm-up splits).
    private const MIN_FINISH_COMMIT_S = 420;
    private const MIN_EVALS = 6;
    private const MIN_HR = 100;
    private const DEFAULT_HR_CAP = 160;
    private const MAX_ART_PCT = 3.0f;
    private const HR_SLOPE = -0.005f;
    private const SD_FLOOR = 0.05f;
    private const DEFAULT_LAB_SD = 0.08f;
    private const EWMA_ALPHA = 0.20f;
    private const MIN_BASE_SESSIONS = 3;
    private const DISPLAY_HOLD_S = 60;
    public const SPLIT_COOLDOWN_S = 21600;
    private const MAX_RUN_GRADE = 0.06f;
    private const MIN_GRADE_DIST_M = 15.0f;
    private const ALT_HYPOXIC_M = 1600.0f;
    private const ALT_DELTA_M = 600.0f;
    private const ALT_CAMP_ACCLIM = 12;
    private const ALT_UNSET = -9999.0f;

    private var _mode as Number = ReadinessMode.AUTO;
    private var _labBaseA1 as Float = 0.0f;
    private var _labBaseHr as Number = 0;
    private var _labBaseSd as Float = 0.0f;
    private var _hrCap as Number = DEFAULT_HR_CAP;
    private var _bikeProfile as Boolean = false;

    // On-device persisted baseline snapshot loaded at init/reset
    private var _baseA1 as Float = 0.0f;
    private var _baseHr as Float = 0.0f;
    private var _baseVar as Float = 0.0025f;
    private var _baseAlt as Float = ALT_UNSET;
    private var _altCamp as Number = 0;
    private var _baseCount as Number = 0;
    private var _lastBaseTs as Number = 0;

    // Current session warm-up accumulators
    private var _sumA1 as Float = 0.0f;
    private var _sumHr as Float = 0.0f;
    private var _sumAlt as Float = 0.0f;
    private var _altCount as Number = 0;
    private var _count as Number = 0;
    private var _maxTimerSec as Number = 0;
    private var _splitChecked as Boolean = false;
    private var _locked as Boolean = false;
    private var _frozen as Boolean = false;
    private var _persisted as Boolean = false;
    private var _suppressed as Boolean = false;
    private var _acuteAlt as Boolean = false;
    private var _hypoxic as Boolean = false;
    private var _steepRun as Boolean = false;
    private var _lockSec as Number = -1;
    // Reference point for cumulative-distance on-foot slope gating
    private var _prevAlt as Float? = null;
    private var _prevDist as Float = -1.0f;
    (:debug)
    private var _skipStorage as Boolean = false;

    // Outputs
    private var _warmupA1 as Float = Limits.FIT_NONE;
    private var _warmupHr as Float = 0.0f;
    private var _warmupAlt as Float = ALT_UNSET;
    private var _score as Float = Limits.FIT_NONE;
    private var _zScore as Float = 0.0f;
    private var _calibrating as Boolean = false;

    public function initialize() {
        loadBaseline();
    }

    private function nowEpochSec() as Number {
        try {
            return Time.now().value();
        } catch (ex) {
        }
        return 0;
    }

    public function checkSplitSession(nowTs as Number) as Void {
        _splitChecked = true;
        if (_lastBaseTs > 0 && nowTs >= _lastBaseTs
                && (nowTs - _lastBaseTs) < SPLIT_COOLDOWN_S) {
            _suppressed = true;
        } else {
            _suppressed = false;
        }
    }

    (:debug)
    public function setLastBaseTsForTest(lastTs as Number,
                                         nowTs as Number) as Void {
        _lastBaseTs = lastTs;
        checkSplitSession(nowTs);
    }

    (:debug)
    public function setBaseAltForTest(baseAlt as Float) as Void {
        _baseAlt = baseAlt;
    }

    (:debug)
    public function setAltCampForTest(campDays as Number) as Void {
        _altCamp = campDays;
    }

    (:debug)
    public function setSkipStorageForTest(skip as Boolean) as Void {
        _skipStorage = skip;
    }

    (:debug)
    public function getAltCampForTest() as Number {
        return _altCamp;
    }

    (:debug)
    public function getBaseA1ForTest() as Float {
        return _baseA1;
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
        _labBaseSd = cfg.warmupBaseSd;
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
        _maxTimerSec = 0;
        _splitChecked = false;
        _locked = false;
        _frozen = false;
        _persisted = false;
        _suppressed = false;
        _acuteAlt = false;
        _hypoxic = false;
        _steepRun = false;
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
    }

    // Freeze profile once locked so a mid-session profile flip never writes
    // run metrics into bike keys or vice versa.
    public function setBikeProfile(isBike as Boolean) as Void {
        if (!_locked && isBike != _bikeProfile) {
            _bikeProfile = isBike;
            loadBaseline();
        }
    }

    public function isBikeProfile() as Boolean {
        return _bikeProfile;
    }

    (:debug)
    private function isStorageSkipped() as Boolean {
        return _skipStorage;
    }

    (:release)
    private function isStorageSkipped() as Boolean {
        return false;
    }

    public function loadBaseline() as Void {
        if (isStorageSkipped()) {
            return;
        }
        var p = Settings.getRdProfile(_bikeProfile);
        if (p != null) {
            _baseA1 = Settings.toFloatVal(p[0], 0.0f);
            _baseHr = Settings.toFloatVal(p[1], 0.0f);
            var v = Settings.toFloatVal(p[2], 0.0025f);
            _baseVar = (v > 0.0f) ? v : 0.0025f;
            _baseCount = Settings.toNumVal(p[3], 0);
        } else {
            _baseA1 = 0.0f;
            _baseHr = 0.0f;
            _baseVar = 0.0025f;
            _baseCount = 0;
        }
        var m = Settings.getRdMeta();
        if (m != null) {
            _lastBaseTs = Settings.toNumVal(m[0], 0);
            _baseAlt = Settings.toFloatVal(m[1], ALT_UNSET);
            _altCamp = Settings.toNumVal(m[2], 0);
        } else {
            _lastBaseTs = 0;
            _baseAlt = ALT_UNSET;
            _altCamp = 0;
        }
    }

    // Shared asymmetric mapping with Python readiness.submax_z_to_score().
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
        if (timerSec > _maxTimerSec) {
            _maxTimerSec = timerSec;
        }
        if (skipGradeCheck) {
            _steepRun = false;
        } else if (altM != null && distM >= 0.0f) {
            var pa = _prevAlt;
            if (pa == null || _prevDist < 0.0f) {
                _prevAlt = altM;
                _prevDist = distM;
            } else {
                var dd = distM - _prevDist;
                if (dd >= MIN_GRADE_DIST_M) {
                    var grade = (altM - pa).abs() / dd;
                    _steepRun = (grade > MAX_RUN_GRADE);
                    _prevAlt = altM;
                    _prevDist = distM;
                }
            }
        }
        if (_mode == ReadinessMode.OFF || _frozen || _steepRun) {
            return false;
        }
        if (timerSec > WIN_END_S) {
            _frozen = true;
            commitBaseline();
            return false;
        }
        if (timerSec < WIN_START_S) {
            return false;
        }
        if (!_splitChecked) {
            checkSplitSession(nowEpochSec());
        }
        if (_suppressed || transitional || artPct >= MAX_ART_PCT) {
            return false;
        }
        if (alpha1 < 0.20f || alpha1 > 1.80f || hr < MIN_HR || hr > _hrCap) {
            return false;
        }

        _sumA1 += alpha1;
        _sumHr += hr.toFloat();
        _count += 1;
        // Skip altitude accumulation on indoor sessions (no distance progress)
        if (altM != null && distM > 0.0f
                && altM >= -450.0f && altM <= 6500.0f) {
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
            _acuteAlt = (_warmupAlt >= ALT_HYPOXIC_M
                && _baseAlt > -500.0f
                && (_warmupAlt - _baseAlt) >= ALT_DELTA_M);
            _hypoxic = _acuteAlt && (_altCamp < ALT_CAMP_ACCLIM);
        }
        recomputeScore();
        return firstLock;
    }

    private function useLabBaseline() as Boolean {
        return _mode == ReadinessMode.LAB
            && _labBaseA1 >= 0.30f && _labBaseHr >= 90;
    }

    private function recomputeScore() as Void {
        if (useLabBaseline()) {
            _calibrating = false;
            var labSd = (_labBaseSd >= 0.03f && _labBaseSd <= 0.30f)
                ? _labBaseSd : DEFAULT_LAB_SD;
            var adj = _warmupA1 - HR_SLOPE * (_warmupHr - _labBaseHr.toFloat());
            _zScore = (adj - _labBaseA1) / labSd;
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

    // Called from onTimerReset(): only commits short saved warm-ups (>= 7 min)
    // so brief strap checks or discarded false starts never pollute Storage.
    public function commitOnFinish() as Void {
        if (_locked && _maxTimerSec >= MIN_FINISH_COMMIT_S) {
            commitBaseline();
        }
    }

    // Persist on-device EWMA baseline and split-session timestamp once.
    public function commitBaseline() as Void {
        if (_persisted || !_locked || _suppressed
                || _mode == ReadinessMode.OFF) {
            return;
        }
        _persisted = true;
        var ts = nowEpochSec();
        if (_hypoxic) {
            _altCamp += 1;
        } else {
            if (_acuteAlt) {
                if (_altCamp < ALT_CAMP_ACCLIM) {
                    _altCamp = ALT_CAMP_ACCLIM;
                }
            } else if (_altCount > 0) {
                _altCamp = 0;
            }
            if (!useLabBaseline()) {
                if (_baseCount <= 0 || _baseA1 <= 0.0f) {
                    _baseA1 = _warmupA1;
                    _baseHr = _warmupHr;
                    _baseVar = SD_FLOOR * SD_FLOOR;
                    if (_altCount > 0) {
                        _baseAlt = _warmupAlt;
                    }
                    _baseCount = 1;
                } else {
                    var adj = _warmupA1
                        - HR_SLOPE * (_warmupHr - _baseHr);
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
        }
        _lastBaseTs = ts;
        if (!isStorageSkipped()) {
            Settings.setRdBaseline(_bikeProfile, _baseA1, _baseHr, _baseVar,
                                   _baseCount, ts, _baseAlt, _altCamp);
        }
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

    public function formatBadge(prefix as String,
                                calLabel as String) as String {
        if (!_locked || _suppressed) {
            return "";
        }
        if (_calibrating || _score < 0.0f) {
            return prefix + " " + calLabel;
        }
        return prefix + " " + (_score + 0.5f).toNumber().toString();
    }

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
