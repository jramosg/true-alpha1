import Toybox.Lang;

// Every buffer in the app has a fixed size, all of them here.
module Limits {
    // RrQueue: radio callbacks -> compute(). 128 beats = 30 s at 240 bpm.
    const RR_QUEUE = 128;
    // Beats drained per compute() call, and slots of the FIT rr arrays.
    const RR_SLOTS = 6;
    // Sparkline samples: one per 5 s = the last 10 minutes.
    const SPARK_N = 120;
    // A sparkline sample meaning "no valid alpha1 then".
    const SPARK_NONE = -1.0f;
    // FIT record value meaning "not valid now" (alpha1, artifact_pct). The
    // field is written every second, so a stale value is never repeated.
    const FIT_NONE = -1.0f;

    // Alpha1Engine (research/dfa/SPEC.md, sections 2 and 3). The sizes follow
    // from the SPEC constants; tests/verify_project.py checks them.
    // Corrected beats kept: 240 bpm x 120 s.
    const ENGINE_CAP = 480;
    // Reference beats for the median / MAD (SPEC K).
    const ENGINE_K = 11;
    // Raw beats waiting for their verdict (SPEC LOOK + 1).
    const ENGINE_PEND = 6;
    // Raw beats with a final verdict waiting for the FIT arrays (up to 5
    // pending + 6 added in one compute(), twice, plus the gap markers).
    const ENGINE_OUT = 24;
    // compute() calls per evaluation = phases per evaluation, one per call:
    // P0 snapshot, P1 and P2 the smoothness priors, P3..P9 the DFA scales.
    // (The SPEC, section 8, has 5 phases and an evaluation every 5 s; see the
    // comment in Alpha1Engine.mc for why there are 10.)
    const ENGINE_PERIOD = 10;
    // No beat for this long = a signal gap (SPEC section 1, GAP_S).
    const GAP_MS = 3000;
}
