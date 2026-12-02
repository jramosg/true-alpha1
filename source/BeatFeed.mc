import Toybox.Lang;

// Moves the beats of the RR queue into the engine and tells the engine about
// the holes between them (research/dfa/SPEC.md sections 1, 4.6 and 4.6.1).
// Kept apart from Alpha1Field so that the unit tests can drive it with made-up
// queue times.
//
// The length of a hole is the time between the last beat the engine got and
// the first one after the hole, both read from the times the queue stamped
// them with. A hole is: a marker of the receiver (ANT+ lost the signal), or
// more than GAP_MS between two beats. Then, before that first beat:
//   markGap(length)   the engine keeps the window if the length is up to
//                     G_SOFT_MS and starts it again if not;
//   markGap(-1)       at once (hardGap) when beats were lost on the way, when
//                     the marker is of an unmeasurable hole (a reconnection:
//                     time -1 in the queue) and when onSilence() says that
//                     G_SOFT_MS went by without beats.
// One hard gap per interruption, none before the first beat, none for a
// hole the engine has already been told about.
class BeatFeed {
    private var _queue as RrQueue;
    private var _engine as Alpha1Engine;
    private var _haveBeat as Boolean = false;
    // The engine has been told that the signal is lost for good.
    private var _hardDone as Boolean = false;
    // A receiver marked a hole: the next beat closes it.
    private var _holeOpen as Boolean = false;
    // Queue time of the last beat the engine got.
    private var _lastBeatT as Number = 0;

    public function initialize(queue as RrQueue, engine as Alpha1Engine) {
        _queue = queue;
        _engine = engine;
    }

    public function reset() as Void {
        _haveBeat = false;
        _hardDone = false;
        _holeOpen = false;
        _lastBeatT = 0;
    }

    public function haveBeat() as Boolean {
        return _haveBeat;
    }

    // Moves at most maxBeats queued beats into the engine, markers and lost
    // beats included; the rest waits for the next second.
    public function drain(maxBeats as Number) as Void {
        var q = _queue;
        if (q.takeLost() > 0) {
            hardGap();
        }
        var n = 0;
        while (n < maxBeats && q.size() > 0) {
            var rr = q.peekRr();
            var t = q.peekT();
            q.pop();
            n += 1;
            if (rr <= 0.0f) {
                if (t < 0) {
                    hardGap();
                } else {
                    _holeOpen = true;
                }
            } else {
                var hole = t - _lastBeatT;
                if (_haveBeat && !_hardDone
                        && (_holeOpen || hole > Limits.GAP_MS)) {
                    // A clock that went backwards: an unknown length.
                    _engine.markGap((hole >= 0) ? hole : -1);
                }
                _holeOpen = false;
                _haveBeat = true;
                _hardDone = false;
                _lastBeatT = t;
                _engine.addBeat(rr);
            }
        }
    }

    // msSinceLast: the time since the last beat reached the queue. After
    // G_SOFT_MS the hole is too long to keep the window.
    public function onSilence(msSinceLast as Number) as Void {
        if (msSinceLast > Alpha1Engine.G_SOFT_MS) {
            hardGap();
        }
    }

    // The signal is lost for good or for an unknown time: the window starts
    // again (SPEC 4.6). Once per interruption.
    private function hardGap() as Void {
        if (_haveBeat && !_hardDone) {
            _hardDone = true;
            _holeOpen = false;
            _engine.markGap(-1);
        }
    }
}
