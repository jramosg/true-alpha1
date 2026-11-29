import Toybox.Activity;
import Toybox.Graphics;
import Toybox.Lang;
import Toybox.System;
import Toybox.WatchUi;

// The data field. compute() runs once per second and does all the work in a
// fixed order, each step bounded: (1) radio upkeep, (2) drain at most
// RR_SLOTS beats from the queue into the engine, (3) the engine's own spread
// out tick, (4) refresh what onUpdate() shows, (5) write the FIT fields.
// onUpdate() only draws FieldState. Neither ever throws into the activity.
class Alpha1Field extends WatchUi.DataField {
    private const SPARK_EVERY_S = 5;
    private const SESSION_EVERY_S = 5;
    // No beat for this long: alpha1 is not shown and the engine gets a gap.
    private const STALE_MS = 5000;

    private var _cfg as SettingsData;
    private var _queue as RrQueue = new RrQueue();
    private var _engine as Alpha1Engine = new Alpha1Engine();
    private var _sensors as SensorManager;
    private var _fit as FitFields;
    private var _st as FieldState = new FieldState();

    private var _seconds as Number = 0;
    private var _started as Boolean = false;
    private var _errors as Number = 0;

    // Beat clock: monotonic ms axis of the beat ends. It advances by each RR
    // and is re-anchored on the receive times across a gap.
    private var _beatT as Number = 0;
    private var _lastRecv as Number = 0;
    private var _haveClock as Boolean = false;
    private var _afterGap as Boolean = false;
    private var _stale as Boolean = false;

    // Session statistics (only while the activity timer runs).
    private var _timerSec as Number = 0;
    private var _validSec as Number = 0;
    private var _belowVt1Sec as Number = 0;
    private var _belowVt2Sec as Number = 0;
    private var _alphaSum as Float = 0.0f;

    public function initialize() {
        DataField.initialize();
        _cfg = Settings.load();
        _sensors = new SensorManager(_queue, _cfg);
        _fit = new FitFields(self, _cfg.writeFitRr);
        loadStrings();
        applyConfig();
        initDebug();
    }

    // Stops the radios and breaks the manager <-> receiver cycles.
    public function dispose() as Void {
        _sensors.dispose();
    }

    public function onSettingsChanged() as Void {
        var old = _cfg;
        _cfg = Settings.load();
        applyConfig();
        if (_started && (old.sensorMode != _cfg.sensorMode
                || old.antSelect != _cfg.antSelect
                || old.antDeviceId != _cfg.antDeviceId
                || old.bleSelect != _cfg.bleSelect)) {
            startSensors();
        }
    }

    // New activity on the same field: start the statistics and the window
    // again. The strap connection stays.
    public function onTimerReset() as Void {
        _engine.reset();
        _st.clearSpark();
        _beatT = 0;
        _haveClock = false;
        _afterGap = false;
        _stale = false;
        _timerSec = 0;
        _validSec = 0;
        _belowVt1Sec = 0;
        _belowVt2Sec = 0;
        _alphaSum = 0.0f;
    }

    private function loadStrings() as Void {
        var s = _st;
        s.sBattery = WatchUi.loadResource(Rez.Strings.LabelBattery) as String;
        s.sArtifacts = WatchUi.loadResource(Rez.Strings.LabelArtifacts)
            as String;
        s.sZoneAer = WatchUi.loadResource(Rez.Strings.ZoneAerobic) as String;
        s.sZoneTrn = WatchUi.loadResource(Rez.Strings.ZoneTransition) as String;
        s.sZoneAna = WatchUi.loadResource(Rez.Strings.ZoneAnaerobic) as String;
        s.sSearching = WatchUi.loadResource(Rez.Strings.StatusSearching)
            as String;
        s.sNoRr = WatchUi.loadResource(Rez.Strings.StatusNoRr) as String;
        s.sWarmup = WatchUi.loadResource(Rez.Strings.StatusWarmup) as String;
        s.sSignal = WatchUi.loadResource(Rez.Strings.StatusSignal) as String;
        s.sArtifactsHigh = WatchUi.loadResource(Rez.Strings.StatusArtifacts)
            as String;
        s.sUnitBpm = WatchUi.loadResource(Rez.Strings.UnitBpm) as String;
        s.sUnitPaceKm = WatchUi.loadResource(Rez.Strings.UnitPaceKm) as String;
        s.sUnitPaceMi = WatchUi.loadResource(Rez.Strings.UnitPaceMi) as String;
        s.sUnitKmh = WatchUi.loadResource(Rez.Strings.UnitKmh) as String;
        s.sUnitMph = WatchUi.loadResource(Rez.Strings.UnitMph) as String;
        s.statusText = s.sSearching;
    }

    private function applyConfig() as Void {
        _st.vt1 = _cfg.vt1;
        _st.vt2 = _cfg.vt2;
    }

    private function startSensors() as Void {
        if (replayActive()) {
            _sensors.startWithoutRadios();
        } else {
            _sensors.start(_cfg);
        }
    }

    public function compute(info as Activity.Info) as Void {
        var t0 = System.getTimer();
        try {
            _seconds += 1;
            if (!_started) {
                _started = true;
                startSensors();
            }
            _sensors.tick();
            replayStep();
            drainBeats();
            checkStale();
            _engine.tick();
            refresh(info);
            writeFit(info);
        } catch (ex) {
            _errors += 1;
        }
        debugLog(t0);
    }

    public function onUpdate(dc as Graphics.Dc) as Void {
        try {
            Layouts.draw(dc, _st, getBackgroundColor(), getObscurityFlags());
        } catch (ex) {
        }
    }

    // Moves at most RR_SLOTS queued beats into the engine (and this second's
    // FIT arrays); the rest waits for the next second.
    private function drainBeats() as Void {
        var q = _queue;
        if (q.takeLost() > 0) {
            gap();
        }
        var n = 0;
        while (n < Limits.RR_SLOTS && q.size() > 0) {
            var rr = q.peekRr();
            var recv = q.peekT();
            q.pop();
            n += 1;
            if (rr <= 0.0f) {
                gap();
            } else {
                var rounded = (rr + 0.5f).toNumber();
                if (!_haveClock) {
                    _beatT = 0;
                    _haveClock = true;
                } else if (_afterGap) {
                    var d = recv - _lastRecv;
                    _beatT += (d > rounded) ? d : rounded;
                } else {
                    _beatT += rounded;
                }
                _afterGap = false;
                _lastRecv = recv;
                _engine.addBeat(rr, _beatT);
                _fit.stage(rr, _engine.getBeatFlag());
            }
        }
    }

    private function gap() as Void {
        if (_haveClock && !_afterGap) {
            _afterGap = true;
            _engine.addGap();
            _fit.stage(0.0f, BeatFlag.GAP);
        }
    }

    // A strap that stays connected but stops delivering beats must not leave
    // a stale alpha1 on the screen.
    private function checkStale() as Void {
        if (_sensors.msSinceLastBeat() > STALE_MS) {
            if (!_stale) {
                _stale = true;
                gap();
            }
        } else {
            _stale = false;
        }
    }

    private function refresh(info as Activity.Info) as Void {
        var st = _st;
        var valid = _engine.isValid() && !_stale;
        st.valid = valid;
        st.alpha1 = _engine.getAlpha1();
        st.alphaText = valid ? st.alpha1.format("%.2f") : "--";
        st.artifactPct = _engine.getArtifactPct();
        st.artifactText = (_engine.getTotalBeats() > 0)
            ? st.sArtifacts + " " + st.artifactPct.format("%.0f") + "%" : "";
        st.statusText = statusText();

        var hr = _cfg.hrFromWatch ? 0 : _sensors.getHr();
        if (hr <= 0) {
            var watchHr = info.currentHeartRate;
            hr = (watchHr != null) ? watchHr : 0;
        }
        st.hrText = (hr > 0) ? hr.toString() : "--";

        refreshPace(speedOf(info));

        var bat = _sensors.getBattery();
        st.batteryText = (bat >= 0) ? st.sBattery + " " + bat + "%" : "";

        if (_seconds % SPARK_EVERY_S == 0) {
            st.pushSpark(valid ? st.alpha1 : Limits.SPARK_NONE);
        }
    }

    private function statusText() as String {
        var st = _st;
        if (_engine.getTotalBeats() == 0) {
            return (_sensors.getStatus() == StrapStatus.NO_RR)
                ? st.sNoRr : st.sSearching;
        }
        if (_stale) {
            return st.sSignal;
        }
        var reason = _engine.getReason();
        if (reason == Alpha1Reason.ARTIFACTS) {
            return st.sArtifactsHigh;
        }
        return (reason == Alpha1Reason.GAP) ? st.sSignal : st.sWarmup;
    }

    // Pace (or speed) from info.currentSpeed in m/s, in the units the watch is
    // set to for pace.
    private function refreshPace(speed as Float?) as Void {
        var st = _st;
        var mile = (System.getDeviceSettings().paceUnits == System.UNIT_STATUTE);
        if (_cfg.showSpeed) {
            st.paceUnit = mile ? st.sUnitMph : st.sUnitKmh;
            st.paceText = (speed != null)
                ? (speed * (mile ? 2.236936f : 3.6f)).format("%.1f") : "--";
        } else {
            st.paceUnit = mile ? st.sUnitPaceMi : st.sUnitPaceKm;
            if (speed != null && speed >= 0.3f) {
                var sec = ((mile ? 1609.344f : 1000.0f) / speed).toNumber();
                st.paceText = (sec / 60) + ":" + (sec % 60).format("%02d");
            } else {
                st.paceText = "--:--";
            }
        }
    }

    private function writeFit(info as Activity.Info) as Void {
        var st = _st;
        var total = _engine.getTotalBeats();
        _fit.writeRecord(st.valid ? st.alpha1 : null,
                         (total > 0) ? st.artifactPct : null);

        var ts = info.timerState;
        if (ts != null && ts == Activity.TIMER_STATE_ON) {
            _timerSec += 1;
            if (st.valid) {
                _validSec += 1;
                _alphaSum += st.alpha1;
                if (st.alpha1 < st.vt1) {
                    _belowVt1Sec += 1;
                }
                if (st.alpha1 < st.vt2) {
                    _belowVt2Sec += 1;
                }
            }
        }
        if (_seconds % SESSION_EVERY_S == 0 && _timerSec > 0) {
            _fit.writeSession(
                (_validSec > 0) ? _alphaSum / _validSec : 0.0f,
                _belowVt1Sec, _belowVt2Sec, 100.0f * _validSec / _timerSec);
        }
    }

    // --- Debug builds only: synthetic RR replay and memory/time log. ---

    (:debug) private var _replay as ReplaySource? = null;
    (:debug) private var _minFree as Number = 0x7FFFFFFF;
    (:debug) private var _maxMs as Number = 0;

    (:debug)
    private function initDebug() as Void {
        if (Settings.flag("debugReplay", false)) {
            _replay = new ReplaySource(_sensors);
        }
    }

    (:release)
    private function initDebug() as Void {
    }

    (:debug)
    private function replayActive() as Boolean {
        return _replay != null;
    }

    (:release)
    private function replayActive() as Boolean {
        return false;
    }

    (:debug)
    private function speedOf(info as Activity.Info) as Float? {
        var r = _replay;
        return (r != null) ? r.speed() : info.currentSpeed;
    }

    (:release)
    private function speedOf(info as Activity.Info) as Float? {
        return info.currentSpeed;
    }

    (:debug)
    private function replayStep() as Void {
        var r = _replay;
        if (r != null) {
            r.advance(System.getTimer());
        }
    }

    (:release)
    private function replayStep() as Void {
    }

    // One line every 10 s: free heap, its minimum so far, slowest compute().
    (:debug)
    private function debugLog(t0 as Number) as Void {
        var stats = System.getSystemStats();
        var ms = System.getTimer() - t0;
        if (stats.freeMemory < _minFree) {
            _minFree = stats.freeMemory;
        }
        if (ms > _maxMs) {
            _maxMs = ms;
        }
        if (_seconds % 10 == 0) {
            System.println("A1DBG s=" + _seconds + " free=" + stats.freeMemory
                + " minfree=" + _minFree + " used=" + stats.usedMemory
                + " total=" + stats.totalMemory + " maxms=" + _maxMs
                + " alpha=" + _st.alphaText + " art=" + _st.artifactText
                + " hr=" + _st.hrText + " q=" + _queue.size()
                + " errors=" + _errors + " fit=" + _fit.summary()
                + " status=" + _st.statusText);
        }
    }

    (:release)
    private function debugLog(t0 as Number) as Void {
    }
}
