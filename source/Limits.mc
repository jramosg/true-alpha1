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
    // By default (setting fitInvalid) FitFields writes the FIT invalid value
    // (FF FF FF FF) instead; this is the "Audit" value.
    const FIT_NONE = -1.0f;

    // Alpha1Engine (research/dfa/SPEC.md, sections 2 and 3). The sizes follow
    // from the SPEC constants; tests/verify_project.py checks them.
    // Corrected beats kept: 240 bpm x 120 s.
    const ENGINE_CAP = 480;
    // Reference beats for the median / MAD (SPEC K).
    const ENGINE_K = 11;
    // Short-gap junctions kept for one evaluation (SPEC JMAX).
    const ENGINE_JMAX = 3;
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

    // Trend indicator: last TREND_N valid evaluations (~40 s).
    const TREND_N = 4;
    // Lap metrics: discard the first 120 s of each lap so previous-lap beats
    // never contaminate lap alpha1; keep the last LAP_END_N clean evaluations.
    const LAP_SETTLE_S = 120;
    const LAP_END_N = 6;
    const LAP_END_MIN = 3;
    // Haptic zone alerts: consecutive non-transitional evaluations below
    // threshold before vibrating, and cooldown between alerts.
    const ALERT_CONSEC = 3;
    const ALERT_COOLDOWN_S = 60;
    // Minimum beats in the window before showing Art % on the watch screen.
    const ART_DISPLAY_MIN = 20;

    // BikeMetrics. Seconds of power kept: the longest averaging choice.
    const POWER_BUF = 30;
    // alpha1 evaluations kept for the "last N minutes" mean: one per 10 s
    // (ENGINE_PERIOD) for the longest window, 10 min, plus slack.
    const ALPHA_WIN_CAP = 64;
    // Evaluations needed before that mean is shown (30 s of valid alpha1).
    const ALPHA_WIN_MIN = 3;
}
