import Toybox.Lang;

// Fixed-size ring buffer between the asynchronous radio callbacks (ANT+ and
// BLE) and compute(). The radios push, compute() drains. When it is full the
// oldest entry is dropped and the loss is counted, so the consumer can tell
// the engine about a gap. It never grows.
//
// An rr of 0.0 is a gap marker (signal lost, beats missed). Real beats are
// always > 0 ms: the producers filter everything else out.
class RrQueue {
    private var _rr as Array<Float> =
        new [Limits.RR_QUEUE] as Array<Float>;
    private var _t as Array<Number> =
        new [Limits.RR_QUEUE] as Array<Number>;
    private var _head as Number = 0;
    private var _size as Number = 0;
    private var _lost as Number = 0;

    public function initialize() {
        for (var i = 0; i < Limits.RR_QUEUE; i += 1) {
            _rr[i] = 0.0f;
            _t[i] = 0;
        }
    }

    public function size() as Number {
        return _size;
    }

    public function clear() as Void {
        _head = 0;
        _size = 0;
        _lost = 0;
    }

    public function push(rrMs as Float, tMs as Number) as Void {
        if (_size == Limits.RR_QUEUE) {
            _head = (_head + 1) % Limits.RR_QUEUE;
            _size -= 1;
            _lost += 1;
        }
        var at = (_head + _size) % Limits.RR_QUEUE;
        _rr[at] = rrMs;
        _t[at] = tMs;
        _size += 1;
    }

    // Consecutive gap markers collapse into one.
    public function pushGap(tMs as Number) as Void {
        if (_size > 0) {
            var last = (_head + _size - 1) % Limits.RR_QUEUE;
            if (_rr[last] == 0.0f) {
                return;
            }
        }
        push(0.0f, tMs);
    }

    public function peekRr() as Float {
        return _rr[_head];
    }

    public function peekT() as Number {
        return _t[_head];
    }

    public function pop() as Void {
        if (_size > 0) {
            _head = (_head + 1) % Limits.RR_QUEUE;
            _size -= 1;
        }
    }

    // Number of entries dropped because the queue was full, since the last
    // call.
    public function takeLost() as Number {
        var n = _lost;
        _lost = 0;
        return n;
    }
}
