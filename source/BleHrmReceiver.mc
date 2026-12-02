import Toybox.BluetoothLowEnergy;
import Toybox.Lang;

// BLE Heart Rate Service (0x180D / 0x2A37) central. Adapted from TrueHRV's
// BleHrmReceiver (exercised on a real fenix 7 Pro with a chest strap): same
// profile registration, scan, pairing, single-flight GATT writes and
// notification parser. Changes: a preferred name is now strict (only that
// strap is accepted, so a neighbour's strap is never picked), HR is reported
// on every notification, and the Battery Service (0x180F / 0x2A19) is read
// when the strap has one.
class BleHrmReceiver extends BluetoothLowEnergy.BleDelegate {
    private static var _profileRegistered as Boolean = false;
    private static var _batteryRegistered as Boolean = false;

    private var _hrsServiceUuid as BluetoothLowEnergy.Uuid;
    private var _hrmCharUuid as BluetoothLowEnergy.Uuid;
    private var _batServiceUuid as BluetoothLowEnergy.Uuid;
    private var _batCharUuid as BluetoothLowEnergy.Uuid;
    private var _listener as SensorManager;

    private var _running as Boolean = false;
    private var _scanning as Boolean = false;
    // One GATT operation at a time: the next one is issued from the callback
    // of the previous one.
    private var _gattBusy as Boolean = false;
    private var _device as BluetoothLowEnergy.Device? = null;
    private var _preferredName as String = "";
    private var _deviceName as String = "BLE HRM";
    private var _noRrPackets as Number = 0;
    private var _emittedNoRrError as Boolean = false;

    public function initialize(listener as SensorManager) {
        BleDelegate.initialize();
        _listener = listener;
        _hrsServiceUuid = BluetoothLowEnergy.stringToUuid(
            "0000180d-0000-1000-8000-00805f9b34fb");
        _hrmCharUuid = BluetoothLowEnergy.stringToUuid(
            "00002a37-0000-1000-8000-00805f9b34fb");
        _batServiceUuid = BluetoothLowEnergy.stringToUuid(
            "0000180f-0000-1000-8000-00805f9b34fb");
        _batCharUuid = BluetoothLowEnergy.stringToUuid(
            "00002a19-0000-1000-8000-00805f9b34fb");
    }

    public function start(preferredName as String) as Boolean {
        if (_running) {
            return true;
        }
        _preferredName = preferredName;
        _device = null;
        _gattBusy = false;
        _noRrPackets = 0;
        _emittedNoRrError = false;
        _running = true;

        try {
            BluetoothLowEnergy.setDelegate(self);
            if (!_profileRegistered) {
                var profile = {
                    :uuid => _hrsServiceUuid,
                    :characteristics => [
                        {
                            :uuid => _hrmCharUuid,
                            :descriptors => [ BluetoothLowEnergy.cccdUuid() ]
                        }
                    ]
                };
                try {
                    BluetoothLowEnergy.registerProfile(profile);
                } catch (regEx) {
                    // Already registered by an earlier receiver in this run.
                    _profileRegistered = true;
                    _batteryRegistered = true;
                    beginScan();
                }
            } else {
                beginScan();
            }
            return true;
        } catch (ex) {
            _running = false;
            return false;
        }
    }

    public function isRunning() as Boolean {
        return _running;
    }

    public function stop() as Void {
        _running = false;
        stopScan();
        if (_device != null) {
            try {
                BluetoothLowEnergy.unpairDevice(
                    _device as BluetoothLowEnergy.Device);
            } catch (ex) {
            }
            _device = null;
        }
        _gattBusy = false;
    }

    private function dropDeviceAndRescan() as Void {
        if (_device != null) {
            try {
                BluetoothLowEnergy.unpairDevice(
                    _device as BluetoothLowEnergy.Device);
            } catch (ex) {
            }
            _device = null;
        }
        _gattBusy = false;
        if (_running) {
            beginScan();
        }
    }

    private function beginScan() as Void {
        if (!_running || _scanning) {
            return;
        }
        try {
            BluetoothLowEnergy.setScanState(
                BluetoothLowEnergy.SCAN_STATE_SCANNING);
            _scanning = true;
        } catch (ex) {
            _scanning = false;
        }
    }

    private function stopScan() as Void {
        if (_scanning) {
            try {
                BluetoothLowEnergy.setScanState(
                    BluetoothLowEnergy.SCAN_STATE_OFF);
            } catch (ex) {
            }
            _scanning = false;
        }
    }

    // The battery profile is registered after the HR profile, and a failure
    // only costs the battery readout.
    private function registerBatteryProfile() as Void {
        if (_batteryRegistered) {
            return;
        }
        try {
            BluetoothLowEnergy.registerProfile({
                :uuid => _batServiceUuid,
                :characteristics => [ { :uuid => _batCharUuid } ]
            });
        } catch (ex) {
            _batteryRegistered = true;
        }
    }

    public function onProfileRegister(uuid as BluetoothLowEnergy.Uuid,
                                      status as BluetoothLowEnergy.Status)
            as Void {
        if (status != BluetoothLowEnergy.STATUS_SUCCESS) {
            if (uuid.equals(_hrsServiceUuid)) {
                _running = false;
            }
            return;
        }
        if (uuid.equals(_hrsServiceUuid)) {
            _profileRegistered = true;
            if (_running) {
                beginScan();
            }
            registerBatteryProfile();
        } else if (uuid.equals(_batServiceUuid)) {
            _batteryRegistered = true;
        }
    }

    public function onScanResults(scanResults as BluetoothLowEnergy.Iterator)
            as Void {
        if (!_running || _device != null) {
            return;
        }

        var bestResult = null as BluetoothLowEnergy.ScanResult?;
        var bestRssi = -999;
        var strict = _preferredName.length() > 0;

        var res = scanResults.next() as BluetoothLowEnergy.ScanResult?;
        while (res != null) {
            if (advertisesHeartRate(res)) {
                var devName = res.getDeviceName();
                if (strict) {
                    if (devName != null && devName.equals(_preferredName)) {
                        bestResult = res;
                        break;
                    }
                } else {
                    var rssi = res.getRssi();
                    if (bestResult == null || rssi > bestRssi) {
                        bestResult = res;
                        bestRssi = rssi;
                    }
                }
            }
            res = scanResults.next() as BluetoothLowEnergy.ScanResult?;
        }

        if (bestResult != null) {
            var chosen = bestResult as BluetoothLowEnergy.ScanResult;
            var name = chosen.getDeviceName();
            _deviceName = (name != null && name.length() > 0)
                ? name : "BLE HRM";
            stopScan();
            try {
                _device = BluetoothLowEnergy.pairDevice(chosen);
                if (_device == null) {
                    beginScan();
                }
            } catch (ex) {
                _device = null;
                beginScan();
            }
        }
    }

    public function onConnectedStateChanged(
            device as BluetoothLowEnergy.Device,
            state as BluetoothLowEnergy.ConnectionState) as Void {
        if (!_running) {
            return;
        }
        if (state == BluetoothLowEnergy.CONNECTION_STATE_CONNECTED) {
            _device = device;
            _gattBusy = false;
            var dName = device.getName();
            if (dName != null && dName.length() > 0) {
                _deviceName = dName;
            }
            enableHrNotifications(device);
        } else if (state == BluetoothLowEnergy.CONNECTION_STATE_DISCONNECTED) {
            _device = null;
            _gattBusy = false;
            _listener.onBleDisconnected();
            if (_running) {
                beginScan();
            }
        }
    }

    public function onDescriptorWrite(descriptor as BluetoothLowEnergy.Descriptor,
                                      status as BluetoothLowEnergy.Status)
            as Void {
        _gattBusy = false;
        if (_running) {
            if (status == BluetoothLowEnergy.STATUS_SUCCESS) {
                _listener.onBleConnected(_deviceName);
                requestBattery();
            } else {
                dropDeviceAndRescan();
            }
        }
    }

    public function onCharacteristicRead(
            characteristic as BluetoothLowEnergy.Characteristic,
            status as BluetoothLowEnergy.Status, value as Lang.ByteArray)
            as Void {
        _gattBusy = false;
        if (_running && status == BluetoothLowEnergy.STATUS_SUCCESS
                && value != null && value.size() >= 1
                && characteristic.getUuid().equals(_batCharUuid)) {
            var level = value[0] & 0xFF;
            if (level <= 100) {
                _listener.onBleBattery(level);
            }
        }
    }

    public function onCharacteristicChanged(
            characteristic as BluetoothLowEnergy.Characteristic,
            value as Lang.ByteArray) as Void {
        if (!_running) {
            return;
        }
        if (!characteristic.getUuid().equals(_hrmCharUuid)
                || value.size() < 2) {
            return;
        }
        parseHeartRateMeasurement(value);
    }

    // Reads the battery level, if the strap has a battery service and no other
    // GATT operation is in flight. Called after connecting and now and then.
    public function requestBattery() as Void {
        var dev = _device;
        if (!_running || _gattBusy || dev == null) {
            return;
        }
        try {
            var service = dev.getService(_batServiceUuid);
            if (service == null) {
                return;
            }
            var ch = service.getCharacteristic(_batCharUuid);
            if (ch != null) {
                _gattBusy = true;
                ch.requestRead();
            }
        } catch (ex) {
            _gattBusy = false;
        }
    }

    private function advertisesHeartRate(res as BluetoothLowEnergy.ScanResult)
            as Boolean {
        var uuids = res.getServiceUuids();
        var u = uuids.next() as BluetoothLowEnergy.Uuid?;
        while (u != null) {
            if (u.equals(_hrsServiceUuid)) {
                return true;
            }
            u = uuids.next() as BluetoothLowEnergy.Uuid?;
        }
        return false;
    }

    private function enableHrNotifications(device as BluetoothLowEnergy.Device)
            as Void {
        if (_gattBusy) {
            return;
        }
        try {
            var service = device.getService(_hrsServiceUuid);
            if (service == null) {
                dropDeviceAndRescan();
                return;
            }
            var hrChar = service.getCharacteristic(_hrmCharUuid);
            if (hrChar == null) {
                dropDeviceAndRescan();
                return;
            }
            var cccd = hrChar.getDescriptor(BluetoothLowEnergy.cccdUuid());
            if (cccd != null) {
                _gattBusy = true;
                cccd.requestWrite([0x01, 0x00]b);
            } else {
                dropDeviceAndRescan();
            }
        } catch (ex) {
            dropDeviceAndRescan();
        }
    }

    private function parseHeartRateMeasurement(bytes as Lang.ByteArray) as Void {
        var idx = 0;
        var flags = bytes[idx] & 0xFF;
        idx += 1;

        var hr16 = (flags & 0x01) != 0;
        var energyPresent = (flags & 0x08) != 0;
        var rrPresent = (flags & 0x10) != 0;

        var hrBpm = 0;
        if (hr16) {
            if (idx + 1 >= bytes.size()) {
                return;
            }
            hrBpm = (bytes[idx] & 0xFF) | ((bytes[idx + 1] & 0xFF) << 8);
            idx += 2;
        } else {
            if (idx >= bytes.size()) {
                return;
            }
            hrBpm = bytes[idx] & 0xFF;
            idx += 1;
        }
        _listener.onBleHr(hrBpm);

        if (energyPresent) {
            idx += 2;
        }

        if (!rrPresent || idx + 1 >= bytes.size()) {
            _noRrPackets += 1;
            if (_noRrPackets >= 15 && !_emittedNoRrError) {
                _emittedNoRrError = true;
                _listener.onBleNoRrIntervals();
            }
            return;
        }

        _noRrPackets = 0;
        _emittedNoRrError = false;

        while (idx + 1 < bytes.size()) {
            var rawRr = (bytes[idx] & 0xFF) | ((bytes[idx + 1] & 0xFF) << 8);
            idx += 2;
            var rrMs = (rawRr.toFloat() * 1000.0f) / 1024.0f;
            _listener.onBleBeat(hrBpm, rrMs);
        }
    }
}
