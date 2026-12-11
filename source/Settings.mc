import Toybox.Application;
import Toybox.Application.Properties;
import Toybox.Application.Storage;
import Toybox.Lang;

module SensorMode {
    const AUTO = 0;
    const ANT = 1;
    const BLE = 2;
}

module Select {
    // antSelect
    const ANT_ANY = 0;
    const ANT_LAST = 1;
    const ANT_FIXED = 2;
    // bleSelect
    const BLE_CLOSEST = 0;
    const BLE_LAST = 1;
}

module PaceMode {
    const PACE = 0;
    const SPEED = 1;
    const LAP_PACE = 2;
}

// Which numbers share the field with alpha1: pace (running, hiking), or the
// bike set (power, lap power, lap alpha1, alpha1 of the last N minutes).
// AUTO follows the activity profile, so an Edge on a cycling profile and a
// watch on a bike profile both show the bike set.
module MetricsMode {
    const AUTO = 0;
    const RUN = 1;
    const BIKE = 2;
}

module AlertMode {
    const OFF = 0;
    const VT1 = 1;
    const VT1_VT2 = 2;
}

module ReadinessMode {
    const OFF = 0;
    const AUTO = 1;
    const LAB = 2;
}

// A snapshot of the user settings, read once (and again when the app is told
// they changed) so compute() never touches Properties.
class SettingsData {
    public var sensorMode as Number = SensorMode.AUTO;
    public var antSelect as Number = Select.ANT_ANY;
    public var antDeviceId as Number = 0;
    public var bleSelect as Number = Select.BLE_CLOSEST;
    public var vt1 as Float = 0.75f;
    public var vt2 as Float = 0.50f;
    public var paceMode as Number = PaceMode.PACE;
    public var hrFromWatch as Boolean = false;
    public var writeFitRr as Boolean = true;
    // true (default) = write the FIT invalid value (0xFFFFFFFF), false = -1.0.
    public var fitInvalid as Boolean = true;
    public var alertMode as Number = AlertMode.OFF;
    public var metricsMode as Number = MetricsMode.AUTO;
    // Seconds averaged for the power shown (1 = instantaneous).
    public var powerAvgS as Number = 3;
    // Minutes of alpha1 evaluations averaged for the rolling alpha1.
    public var alphaAvgMin as Number = 3;
    // Live warm-up readiness mode & optional Lab-calibrated baseline.
    public var readinessMode as Number = ReadinessMode.AUTO;
    public var warmupBaseA1 as Float = 0.0f;
    public var warmupBaseHr as Number = 0;
    public var hrVt1Cap as Number = 0;

    public function initialize() {
    }

    // ANT+ device number to search for: 0 means any.
    public function antIdToSearch() as Number {
        if (antSelect == Select.ANT_FIXED) {
            return antDeviceId;
        }
        if (antSelect == Select.ANT_LAST) {
            return Settings.getLastAnt();
        }
        return 0;
    }

    // BLE device name that must match; "" means the closest strap.
    public function bleNameToSearch() as String {
        return (bleSelect == Select.BLE_LAST) ? Settings.getLastBle() : "";
    }
}

module Settings {
    const KEY_LAST_ANT = "lastAnt";
    const KEY_LAST_BLE = "lastBle";
    const KEY_RD_BASE_A1 = "rdBaseA1";
    const KEY_RD_BASE_HR = "rdBaseHr";
    const KEY_RD_BASE_VAR = "rdBaseVar";
    const KEY_RD_BASE_ALT = "rdBaseAlt";
    const KEY_RD_COUNT = "rdCount";
    const KEY_RD_LAST_TS = "rdLastTs";
    const KEY_RD_BIKE_A1 = "rdBikeA1";
    const KEY_RD_BIKE_HR = "rdBikeHr";
    const KEY_RD_BIKE_VAR = "rdBikeVar";
    const KEY_RD_BIKE_CNT = "rdBikeCnt";
    const KEY_RD_RUN_A1 = "rdRunA1";
    const KEY_RD_RUN_HR = "rdRunHr";
    const KEY_RD_RUN_VAR = "rdRunVar";
    const KEY_RD_RUN_CNT = "rdRunCnt";

    function number(key as String, fallback as Number) as Number {
        try {
            var v = Properties.getValue(key);
            if (v instanceof Number) {
                return v;
            }
        } catch (ex) {
        }
        return fallback;
    }

    function decimal(key as String, fallback as Float) as Float {
        try {
            var v = Properties.getValue(key);
            if (v instanceof Float || v instanceof Number
                    || v instanceof Double) {
                return v.toFloat();
            }
        } catch (ex) {
        }
        return fallback;
    }

    function flag(key as String, fallback as Boolean) as Boolean {
        try {
            var v = Properties.getValue(key);
            if (v instanceof Boolean) {
                return v;
            }
        } catch (ex) {
        }
        return fallback;
    }

    function clamp(v as Float, lo as Float, hi as Float) as Float {
        return (v < lo) ? lo : ((v > hi) ? hi : v);
    }

    function clampInt(v as Number, lo as Number, hi as Number) as Number {
        return (v < lo) ? lo : ((v > hi) ? hi : v);
    }

    function load() as SettingsData {
        var s = new SettingsData();
        s.sensorMode = number("sensorMode", SensorMode.AUTO);
        s.antSelect = number("antSelect", Select.ANT_ANY);
        s.antDeviceId = number("antDeviceId", 0);
        s.bleSelect = number("bleSelect", Select.BLE_CLOSEST);
        var vt1 = clamp(decimal("vt1", 0.75f), 0.40f, 1.20f);
        var vt2 = clamp(decimal("vt2", 0.50f), 0.20f, 1.00f);
        s.vt1 = (vt1 > vt2) ? vt1 : vt2;
        s.vt2 = (vt1 > vt2) ? vt2 : vt1;
        s.paceMode = number("paceMode", PaceMode.PACE);
        s.hrFromWatch = number("hrSource", 0) == 1;
        s.writeFitRr = flag("writeFitRr", true);
        s.fitInvalid = number("fitInvalid", 1) == 1;
        s.alertMode = number("alertMode", AlertMode.OFF);
        s.metricsMode = number("metricsMode", MetricsMode.AUTO);
        s.powerAvgS = clampInt(number("powerAvgS", 3), 1, Limits.POWER_BUF);
        s.alphaAvgMin = clampInt(number("alphaAvgMin", 3), 1, 10);
        s.readinessMode = clampInt(
            number("readinessMode", ReadinessMode.AUTO), 0, 2);
        s.warmupBaseA1 = clamp(decimal("warmupBaseA1", 0.0f), 0.0f, 1.60f);
        s.warmupBaseHr = clampInt(number("warmupBaseHr", 0), 0, 210);
        s.hrVt1Cap = clampInt(number("hrVt1Cap", 0), 0, 220);
        return s;
    }

    function getLastAnt() as Number {
        try {
            var v = Storage.getValue(KEY_LAST_ANT);
            if (v instanceof Number) {
                return v;
            }
        } catch (ex) {
        }
        return 0;
    }

    function getLastBle() as String {
        try {
            var v = Storage.getValue(KEY_LAST_BLE);
            if (v instanceof String) {
                return v;
            }
        } catch (ex) {
        }
        return "";
    }

    // The two setters write only when the value changed (Storage is flash).
    function setLastAnt(id as Number) as Void {
        if (id > 0 && id != getLastAnt()) {
            try {
                Storage.setValue(KEY_LAST_ANT, id);
            } catch (ex) {
            }
        }
    }

    function setLastBle(name as String) as Void {
        if (name.length() > 0 && !name.equals(getLastBle())) {
            try {
                Storage.setValue(KEY_LAST_BLE, name);
            } catch (ex) {
            }
        }
    }

    function _readFloatKey(key as String, fallbackKey as String, fallback as Float) as Float {
        try {
            var v = Storage.getValue(key);
            if (v instanceof Float || v instanceof Number || v instanceof Double) {
                return v.toFloat();
            }
            if (fallbackKey.length() > 0) {
                var fb = Storage.getValue(fallbackKey);
                if (fb instanceof Float || fb instanceof Number || fb instanceof Double) {
                    return fb.toFloat();
                }
            }
        } catch (ex) {
        }
        return fallback;
    }

    function getRdBaseA1(bike as Boolean) as Float {
        return _readFloatKey(bike ? KEY_RD_BIKE_A1 : KEY_RD_RUN_A1, KEY_RD_BASE_A1, 0.0f);
    }

    function getRdBaseHr(bike as Boolean) as Float {
        return _readFloatKey(bike ? KEY_RD_BIKE_HR : KEY_RD_RUN_HR, KEY_RD_BASE_HR, 0.0f);
    }

    function getRdBaseVar(bike as Boolean) as Float {
        var f = _readFloatKey(bike ? KEY_RD_BIKE_VAR : KEY_RD_RUN_VAR, KEY_RD_BASE_VAR, 0.0025f);
        return (f > 0.0f) ? f : 0.0025f;
    }

    function getRdCount(bike as Boolean) as Number {
        try {
            var v = Storage.getValue(bike ? KEY_RD_BIKE_CNT : KEY_RD_RUN_CNT);
            if (v instanceof Number) {
                return v;
            }
            var fb = Storage.getValue(KEY_RD_COUNT);
            if (fb instanceof Number) {
                return fb;
            }
        } catch (ex) {
        }
        return 0;
    }

    function getRdLastTs() as Number {
        try {
            var v = Storage.getValue(KEY_RD_LAST_TS);
            if (v instanceof Number) {
                return v;
            }
        } catch (ex) {
        }
        return 0;
    }

    function getRdBaseAlt() as Float {
        return _readFloatKey(KEY_RD_BASE_ALT, "", -9999.0f);
    }

    function setRdBaseline(bike as Boolean, baseA1 as Float, baseHr as Float,
                           baseVar as Float, count as Number,
                           lastTs as Number, baseAlt as Float) as Void {
        try {
            Storage.setValue(bike ? KEY_RD_BIKE_A1 : KEY_RD_RUN_A1, baseA1);
            Storage.setValue(bike ? KEY_RD_BIKE_HR : KEY_RD_RUN_HR, baseHr);
            Storage.setValue(bike ? KEY_RD_BIKE_VAR : KEY_RD_RUN_VAR, baseVar);
            Storage.setValue(bike ? KEY_RD_BIKE_CNT : KEY_RD_RUN_CNT, count);
            if (baseAlt > -500.0f) {
                Storage.setValue(KEY_RD_BASE_ALT, baseAlt);
            }
            if (lastTs > 0) {
                Storage.setValue(KEY_RD_LAST_TS, lastTs);
            }
        } catch (ex) {
        }
    }
}
