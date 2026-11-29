import Toybox.Lang;

// Every buffer in the app has a fixed size, all of them here.
module Limits {
    // RrQueue: radio callbacks -> compute(). 128 beats = 30 s at 240 bpm.
    const RR_QUEUE = 128;
    // Beats drained per compute() call, and slots of the FIT rr arrays.
    const RR_SLOTS = 6;
    // Sparkline samples: one per 5 s = the last 10 minutes.
    const SPARK_N = 120;
    // Alpha1Engine: beats kept in its window. The stub keeps the last 64; the
    // real algorithm sizes its own buffers here too.
    const ENGINE_WINDOW = 64;
    // A sparkline sample meaning "no valid alpha1 then".
    const SPARK_NONE = -1.0f;
}
