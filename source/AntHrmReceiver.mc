import Toybox.Ant;
import Toybox.Lang;

// ANT+ heart rate (device type 120) receiver. Adapted from TrueHRV's
// AntHrmReceiver (exercised on a real fenix 7 Pro with a chest strap): same
// 16-bit rollover, 1/1024 s ticks and Page 4 missed-beat recovery. New here:
// every broadcast reports HR, page 7 reports the battery level, and nothing
// refers to a view.
class AntHrmReceiver {
    private const DEVICE_TYPE_HRM = 120;
    private const ANT_FREQUENCY = 57;
    private const MESSAGE_PERIOD = 8070;
    private const PAGE_BATTERY = 7;

    private var _channel as Ant.GenericChannel? = null;
    private var _listener as SensorManager;
    private var _running as Boolean = false;
    private var _connected as Boolean = false;
    private var _deviceId as Number = 0;
    private var _lastBeatTime as Number? = null;
    private var _lastBeatCount as Number? = null;

    public function initialize(listener as SensorManager) {
        _listener = listener;
    }

    public function start(preferredDeviceId as Number) as Boolean {
        if (_running) {
            return true;
        }
        try {
            var assignment = new Ant.ChannelAssignment(
                Ant.CHANNEL_TYPE_RX_NOT_TX,
                Ant.NETWORK_PLUS
            );
            var ch = new Ant.GenericChannel(method(:onAntMessage), assignment);
            _channel = ch;

            var config = new Ant.DeviceConfig({
                :deviceNumber => preferredDeviceId,
                :deviceType => DEVICE_TYPE_HRM,
                :transmissionType => 0,
                :messagePeriod => MESSAGE_PERIOD,
                :radioFrequency => ANT_FREQUENCY,
                :searchTimeoutLowPriority => 10,
                :searchThreshold => 0
            });
            ch.setDeviceConfig(config);

            _lastBeatTime = null;
            _lastBeatCount = null;
            _connected = false;
            _deviceId = preferredDeviceId;
            _running = ch.open();
            if (!_running) {
                stop();
                return false;
            }
            return true;
        } catch (ex) {
            stop();
            return false;
        }
    }

    public function isRunning() as Boolean {
        return _running;
    }

    // Closes the channel and drops it: the channel holds a callback into this
    // object, so keeping it would be a reference cycle.
    public function stop() as Void {
        _running = false;
        _connected = false;
        var ch = _channel;
        if (ch != null) {
            try {
                ch.close();
            } catch (ex) {
            }
            try {
                ch.release();
            } catch (ex2) {
            }
            _channel = null;
        }
    }

    public function onAntMessage(msg as Ant.Message) as Void {
        if (!_running) {
            return;
        }
        var payload = msg.getPayload();
        if (msg.messageId == Ant.MSG_ID_BROADCAST_DATA) {
            handleBroadcast(payload);
        } else if (msg.messageId == Ant.MSG_ID_CHANNEL_RESPONSE_EVENT
                && payload.size() >= 2) {
            var msgSubId = payload[0] & 0xFF;
            if (msgSubId == Ant.MSG_ID_RF_EVENT) {
                var eventCode = payload[1] & 0xFF;
                if (eventCode == Ant.MSG_CODE_EVENT_RX_FAIL_GO_TO_SEARCH ||
                    eventCode == Ant.MSG_CODE_EVENT_RX_SEARCH_TIMEOUT) {
                    _connected = false;
                    _lastBeatTime = null;
                    _lastBeatCount = null;
                    _listener.onAntBeatGap();
                    _listener.onAntSearchState();
                } else if (eventCode == Ant.MSG_CODE_EVENT_CHANNEL_CLOSED) {
                    var ch = _channel;
                    if (ch != null && _running) {
                        try {
                            if (!ch.open()) {
                                _running = false;
                            }
                        } catch (ex) {
                            _running = false;
                        }
                    }
                }
            }
        }
    }

    private function handleBroadcast(payload as Array<Number>) as Void {
        if (payload.size() < 8) {
            return;
        }
        if (!_connected) {
            _connected = true;
            var ch = _channel;
            if (ch != null) {
                try {
                    var cfg = ch.getDeviceConfig();
                    if (cfg != null && cfg.deviceNumber > 0) {
                        _deviceId = cfg.deviceNumber;
                    }
                } catch (ex) {
                }
            }
            _listener.onAntConnected(_deviceId);
        }

        var page = payload[0] & 0x7F;
        var beatTime = (payload[4] & 0xFF) | ((payload[5] & 0xFF) << 8);
        var beatCount = payload[6] & 0xFF;
        var hrBpm = payload[7] & 0xFF;

        _listener.onAntHr(hrBpm);
        if (page == PAGE_BATTERY) {
            // Byte 1 is the battery level in percent, 0xFF = not available
            // (ANT+ HRM profile; not yet checked against a real strap).
            var level = payload[1] & 0xFF;
            if (level <= 100) {
                _listener.onAntBattery(level);
            }
        }

        if (_lastBeatCount == null || _lastBeatTime == null) {
            _lastBeatCount = beatCount;
            _lastBeatTime = beatTime;
            return;
        }

        var prevCount = _lastBeatCount as Number;
        var prevTime = _lastBeatTime as Number;
        var beatDelta = (beatCount - prevCount) & 0xFF;

        if (beatDelta == 0) {
            return;
        }

        if (beatDelta == 1) {
            var diffTicks = (beatTime - prevTime) & 0xFFFF;
            var rrMs = (diffTicks.toFloat() * 1000.0f) / 1024.0f;
            _listener.onAntBeat(hrBpm, rrMs);
        } else if (beatDelta == 2 && page == 4) {
            // Page 4 carries previous heartbeat event time in bytes 2-3
            var midBeatTime = (payload[2] & 0xFF) | ((payload[3] & 0xFF) << 8);
            var ticks1 = (midBeatTime - prevTime) & 0xFFFF;
            var ticks2 = (beatTime - midBeatTime) & 0xFFFF;
            var rr1 = (ticks1.toFloat() * 1000.0f) / 1024.0f;
            var rr2 = (ticks2.toFloat() * 1000.0f) / 1024.0f;
            _listener.onAntBeat(hrBpm, rr1);
            _listener.onAntBeat(hrBpm, rr2);
        } else {
            // Missed beats that cannot be reconstructed cleanly: the time axis
            // has a hole, so the consumer must not bridge it.
            _listener.onAntBeatGap();
        }

        _lastBeatCount = beatCount;
        _lastBeatTime = beatTime;
    }
}
