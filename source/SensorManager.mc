import Toybox.Lang;
import Toybox.System;

module StrapStatus {
    const IDLE = 0;
    const SEARCHING = 1;
    const CONNECTED = 2;
    const NO_RR = 3;  // the strap connects but sends no RR intervals
}

// Runs the ANT+ and BLE receivers side by side, locks onto whichever delivers
// an RR interval first and stops the other radio. Adapted from TrueHRV's
// SensorManager (exercised on a real fenix 7 Pro): same dual-radio
// arbitration, lock on first RR, recovery and dispose().
//
// What changed for a data field: there is no view to call back. Beats go into
// a bounded RrQueue that compute() drains, and HR and battery are plain
// getters. Because the locked radio may now be needed for hours, tick()
// (once per second) restarts a receiver that died, also after the lock.
//
// Reference cycle: manager <-> receivers (each receiver keeps its listener).
// dispose() / stop() clear the manager's references, which breaks it.
class SensorManager {
    private const HR_FRESH_MS = 5000;
    private const MAINTAIN_EVERY_S = 10;
    private const BATTERY_EVERY_S = 300;

    private var _queue as RrQueue;
    private var _cfg as SettingsData;
    private var _ant as AntHrmReceiver? = null;
    private var _ble as BleHrmReceiver? = null;

    private var _locked as Number = 0;  // 0 none, 1 ANT+, 2 BLE
    private var _status as Number = StrapStatus.IDLE;
    private var _running as Boolean = false;
    private var _radios as Boolean = true;  // false: debug replay, no radio
    private var _ticks as Number = 0;
    private var _hr as Number = 0;
    private var _hrAtMs as Number = 0;
    private var _lastBeatAtMs as Number = 0;
    private var _gotBeat as Boolean = false;
    // The BLE strap sends no RR: do not reconnect to it until start().
    private var _bleNoRr as Boolean = false;
    private var _battery as Number = -1;

    public function initialize(queue as RrQueue, cfg as SettingsData) {
        _queue = queue;
        _cfg = cfg;
    }

    public function start(cfg as SettingsData) as Void {
        begin(cfg, true);
        openReceivers();
    }

    // Debug replay: no radio, the replay feeds the on*Beat callbacks.
    public function startWithoutRadios() as Void {
        begin(_cfg, false);
    }

    private function begin(cfg as SettingsData, radios as Boolean) as Void {
        stop();
        _cfg = cfg;
        _locked = 0;
        _hr = 0;
        _battery = -1;
        _gotBeat = false;
        _bleNoRr = false;
        _status = StrapStatus.SEARCHING;
        _running = true;
        _radios = radios;
    }

    private function useAnt() as Boolean {
        return _cfg.sensorMode == SensorMode.AUTO
            || _cfg.sensorMode == SensorMode.ANT;
    }

    private function useBle() as Boolean {
        return _cfg.sensorMode == SensorMode.AUTO
            || _cfg.sensorMode == SensorMode.BLE;
    }

    // Starts the receivers that should run and are not running. Once locked,
    // only the locked one is wanted.
    private function openReceivers() as Void {
        if (useAnt() && (_locked == 0 || _locked == 1)) {
            var a = _ant;
            if (a == null || !a.isRunning()) {
                if (a != null) {
                    a.stop();
                    _ant = null;
                }
                var ant = new AntHrmReceiver(self);
                if (ant.start(_cfg.antIdToSearch())) {
                    _ant = ant;
                }
            }
        }
        if (useBle() && !_bleNoRr && (_locked == 0 || _locked == 2)) {
            var b = _ble;
            if (b == null || !b.isRunning()) {
                if (b != null) {
                    b.stop();
                    _ble = null;
                }
                var ble = new BleHrmReceiver(self);
                if (ble.start(_cfg.bleNameToSearch())) {
                    _ble = ble;
                }
            }
        }
    }

    // Once per second from compute().
    public function tick() as Void {
        if (!_running) {
            return;
        }
        _ticks += 1;
        if (_radios && _ticks % MAINTAIN_EVERY_S == 0) {
            openReceivers();
        }
        if (_ticks % BATTERY_EVERY_S == 0) {
            var b = _ble;
            if (b != null) {
                b.requestBattery();
            }
        }
    }

    public function stop() as Void {
        _running = false;
        _status = StrapStatus.IDLE;
        var a = _ant;
        if (a != null) {
            a.stop();
            _ant = null;
        }
        var b = _ble;
        if (b != null) {
            b.stop();
            _ble = null;
        }
    }

    // Ends this manager for good (see the cycle note above).
    public function dispose() as Void {
        stop();
    }

    public function getStatus() as Number {
        return _status;
    }

    // Strap heart rate in bpm, 0 when there is none or it is stale.
    public function getHr() as Number {
        return (_hr > 0 && System.getTimer() - _hrAtMs < HR_FRESH_MS) ? _hr : 0;
    }

    // Strap battery in percent, -1 when unknown.
    public function getBattery() as Number {
        return _battery;
    }

    // Milliseconds since the last RR interval arrived (a big number when none
    // ever did).
    public function msSinceLastBeat() as Number {
        return _gotBeat ? System.getTimer() - _lastBeatAtMs : 1000000;
    }

    // --- Callbacks from AntHrmReceiver ---

    public function onAntConnected(deviceId as Number) as Void {
        if (!_running) {
            return;
        }
        if (_locked == 0 || _locked == 1) {
            _status = StrapStatus.CONNECTED;
            Settings.setLastAnt(deviceId);
        }
    }

    public function onAntSearchState() as Void {
        if (_running && _locked != 2) {
            _status = StrapStatus.SEARCHING;
        }
    }

    public function onAntHr(hrBpm as Number) as Void {
        if (_running && _locked != 2) {
            storeHr(hrBpm);
        }
    }

    public function onAntBattery(percent as Number) as Void {
        if (_running && _locked != 2) {
            _battery = percent;
        }
    }

    public function onAntBeat(hrBpm as Number, rrMs as Float) as Void {
        if (_running && acceptBeat(1, rrMs)) {
            storeHr(hrBpm);
        }
    }

    public function onAntBeatGap() as Void {
        if (_running && _locked == 1) {
            _queue.pushGap(System.getTimer(), true);
        }
    }

    // --- Callbacks from BleHrmReceiver ---

    public function onBleConnected(label as String) as Void {
        if (!_running) {
            return;
        }
        if (_locked == 0 || _locked == 2) {
            _status = StrapStatus.CONNECTED;
            if (!label.equals("BLE HRM")) {
                Settings.setLastBle(label);
            }
        }
    }

    public function onBleDisconnected() as Void {
        if (_running && _locked != 1) {
            _status = StrapStatus.SEARCHING;
            if (_locked == 2) {
                // A reconnection: the hole is not measured (SPEC 1, 4.6.1).
                _queue.pushGap(System.getTimer(), false);
            }
        }
    }

    public function onBleHr(hrBpm as Number) as Void {
        if (_running && _locked != 1) {
            storeHr(hrBpm);
        }
    }

    public function onBleBattery(percent as Number) as Void {
        if (_running && _locked != 1) {
            _battery = percent;
        }
    }

    public function onBleBeat(hrBpm as Number, rrMs as Float) as Void {
        if (_running && acceptBeat(2, rrMs)) {
            storeHr(hrBpm);
        }
    }

    public function onBleNoRrIntervals() as Void {
        if (!_running) {
            return;
        }
        if (_locked == 0 || _locked == 2) {
            var b = _ble;
            if (b != null) {
                b.stop();
                _ble = null;
            }
            _bleNoRr = true;
            // In AUTO mode, go on searching if ANT+ is still active
            if (_ant != null && _locked == 0) {
                _status = StrapStatus.SEARCHING;
                return;
            }
            _status = StrapStatus.NO_RR;
        }
    }

    // --- Internals ---

    private function storeHr(hrBpm as Number) as Void {
        if (hrBpm > 0) {
            _hr = hrBpm;
            _hrAtMs = System.getTimer();
        }
    }

    // Locks onto the first source that delivers an RR interval and queues the
    // beat if it comes from the locked source. Returns true if queued.
    private function acceptBeat(source as Number, rrMs as Float) as Boolean {
        if (_locked == 0) {
            lockSource(source);
        }
        if (_locked != source || rrMs <= 0.0f) {
            return false;
        }
        var now = System.getTimer();
        _lastBeatAtMs = now;
        _gotBeat = true;
        _queue.push(rrMs, now);
        return true;
    }

    // Stops the radio that lost the race.
    private function lockSource(source as Number) as Void {
        _locked = source;
        _status = StrapStatus.CONNECTED;
        if (source == 1) {
            var b = _ble;
            if (b != null) {
                b.stop();
                _ble = null;
            }
        } else {
            var a = _ant;
            if (a != null) {
                a.stop();
                _ant = null;
            }
        }
    }
}
