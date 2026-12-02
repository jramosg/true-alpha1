"""Generate port test vectors (vectors/*.json).

Input of every vector is a list of RR in 1/1024 s ticks (as delivered by
ANT+ / BLE 0x2A37); rr_ms = (ticks * 1000.0f) / 1024.0f in float32, which
is exact. Expected values come from the float32 port (dfa_f32.py, the
bit-exact target for Monkey C) and are cross-checked against the float64
reference (dfa_ref.py) within the SPEC.md tolerance.
"""
import json
import os
import struct

import numpy as np

import dfa_f32 as F
import dfa_ref as D
import gen as G

HERE = os.path.dirname(os.path.abspath(__file__))
VEC = os.path.join(HERE, "vectors")
TOL_F64 = 5e-3


def hex32(v):
    return "0x%08x" % struct.unpack("<I", struct.pack("<f", float(v)))[0]


def ticks_of(rr_ms):
    return [max(1, int(round(float(v) * 1024.0 / 1000.0))) for v in rr_ms]


def ms_of(ticks):
    return [np.float32(np.float32(np.float32(t) * np.float32(1000.0)) /
                       np.float32(1024.0)) for t in ticks]


def build(name, desc, ticks, eval_after, gaps=(), expect_reason=None,
          expect_trans=None, expect_flag=None, expect_clean=False,
          lowhr=None, soft=None, gap_ms=None):
    """lowhr: None = default configuration; True/False = vector recorded
    with the optional low-HR opening rule (SPEC 4.4.2) switched on/off,
    stored in the JSON as config.LOWHR_ENABLED. soft: same for the soft
    gap mode (SPEC 4.6.1, config.SOFT_GAP_ENABLED); gap_ms maps the index
    of a beat preceded by mark_gap to the measured hole length in ms
    (missing = -1 = unknown = hard reset)."""
    rr = ms_of(ticks)
    gm = dict(gap_ms or {})
    old = F.LOWHR_ENABLED, F.SOFT_GAP_ENABLED
    if lowhr is not None:
        F.LOWHR_ENABLED = lowhr
    if soft is not None:
        F.SOFT_GAP_ENABLED = soft
    try:
        q, ev32 = F.run_vector(rr, eval_after, gaps, gm)
    finally:
        F.LOWHR_ENABLED, F.SOFT_GAP_ENABLED = old
    p = D.Pipeline(D.Params(LOW_ON=lowhr) if lowhr is not None else None,
                   g=(type("G", (D.Gate,), dict(SOFT_ENABLED=soft))
                      if soft is not None else D.Gate))
    ev64 = []
    evs, gps = set(eval_after), set(gaps)
    for i, v in enumerate(rr):
        if i in gps:
            p.mark_gap(gm.get(i, -1))
        p.add_beat(float(v))
        if i in evs:
            ev64.append(p.evaluate())
    assert p.all_raw_flags() == q.raw_flags, name
    evals = []
    for (i, a, reason, n, art, tr), (a64, r64, n64, _, tr64) in zip(ev32,
                                                                    ev64):
        assert reason == r64 and n == n64, (name, i, reason, r64, n, n64)
        assert tr == tr64, (name, i, tr, tr64)
        e = {"after_beat": i, "reason": reason, "n": n,
             "art_pct": float(art), "art_pct_hex": hex32(art),
             "show": reason == "ok", "transitional": bool(tr)}
        if a is not None:
            assert abs(float(a) - a64) <= TOL_F64, (name, i, a, a64)
            e.update(alpha1=float(a), alpha1_hex=hex32(a),
                     alpha1_f64=a64)
        evals.append(e)
    if expect_reason:
        got = [e["reason"] for e in evals]
        assert expect_reason in got, (name, got)
    if expect_clean:
        assert not any(q.raw_flags), (name, "expected no flags")
    if expect_flag is not None:
        assert expect_flag in q.raw_flags, (name, "flag", expect_flag)
    if expect_trans is not None:
        shown = [e["transitional"] for e in evals if e["show"]]
        assert shown and all(t == expect_trans for t in shown), (name, shown)
    vec = {
        "name": name, "description": desc,
        **({"config": {**({"LOWHR_ENABLED": bool(lowhr)}
                           if lowhr is not None else {}),
                       **({"SOFT_GAP_ENABLED": bool(soft)}
                          if soft is not None else {})}}
           if lowhr is not None or soft is not None else {}),
        "input": {"rr_ticks": ticks, "rr_ms": [float(v) for v in rr],
                  "mark_gap_before_beat": sorted(gaps),
                  **({"mark_gap_ms": [int(gm.get(i, -1))
                                      for i in sorted(gaps)]}
                     if gm else {}),
                  "evaluate_after_beat": sorted(eval_after)},
        "expected": {
            "raw_flags": q.raw_flags,
            "corrected_ms": [float(v) for v, _ in q.out_log],
            "corrected_hex": [hex32(v) for v, _ in q.out_log],
            "corrected_flags": [f for _, f in q.out_log],
            "evaluations": evals},
        "tolerance": {"alpha1_vs_f32_port_abs": 1e-4,
                      "alpha1_vs_f64_reference_abs": TOL_F64,
                      "corrected_and_flags": "bit-exact"},
    }
    with open(os.path.join(VEC, name + ".json"), "w") as f:
        json.dump(vec, f, indent=1)
    return vec


def synth(seed, dur, hr, a, sd=0.02, kind="steady", rsa=0.0, resp=0.5,
          rate=0.0, mix=None, prem=(0.15, 0.35)):
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, dur, hr, a, sd, kind, rsa, resp)
    if rate:
        rr, _, _ = G.inject(rng, rr, rate, mix or G.MIX_DEV, prem)
    return ticks_of(rr)


def sprint_offset(t):
    """+40 bpm sprint from 120 s to 145 s (tau 6 s on, 30 s off)."""
    out = np.zeros_like(t)
    on = (t >= 120) & (t < 145)
    out[on] = 40.0 * (1 - np.exp(-(t[on] - 120) / 6.0))
    pk = 40.0 * (1 - np.exp(-25 / 6.0))
    post = t >= 145
    out[post] = pk * np.exp(-(t[post] - 145) / 30.0)
    return out


def every(n_beats, step, start):
    return list(range(start, n_beats, step))


def with_holes(ticks, holes):
    """Remove the beats lost in signal holes. holes = [(i, target_ms)] with
    i the index (in the ORIGINAL list) of the first lost beat, ascending.
    The hole length is the time from the last kept beat before it to the
    first kept beat after it (what the engine measures by clock): the
    smallest k such that sum(rr[i..i+k]) >= target_ms beats are lost.
    Returns (ticks, gaps, gap_ms) with gaps = indices (in the NEW list) of
    the first beat after each hole and gap_ms their measured lengths."""
    out = list(ticks)
    shift = 0
    gaps, gms = [], {}
    for i, target in holes:
        j = i - shift
        acc, k = 0.0, 0
        while acc < target:
            acc += out[j + k] * 1000.0 / 1024.0
            k += 1
        # beats j .. j+k-2 are lost; beat j+k-1 arrives after the hole
        del out[j:j + k - 1]
        gaps.append(j)
        gms[j] = int(round(acc))
        shift += k - 1
    return out, gaps, gms


def main():
    os.makedirs(VEC, exist_ok=True)
    out = []
    t = [614] * 100                                  # 600 ms, 60 s
    out.append(build("01_window_not_full", "60 s of steady RR: never full",
                     t, [10, 50, 99], expect_reason="warmup"))
    t = [512] * 300                                  # 500 ms constant
    out.append(build("02_constant_rr", "constant RR: F(n)=0, degenerate",
                     t, [260, 299], expect_reason="degenerate"))
    t = synth(11, 200, 160, 0.75)
    out.append(build("03_clean_hr160_a075", "clean, HR 160, alpha 0.75",
                     t, every(len(t), 25, 330), expect_reason="ok"))
    t = synth(12, 200, 130, 1.0, rsa=3.0, resp=0.4)
    out.append(build("04_clean_hr130_a100", "clean, HR 130, alpha 1.0, RSA",
                     t, every(len(t), 25, 270), expect_reason="ok"))
    t = synth(13, 200, 175, 0.45, sd=0.015)
    out.append(build("05_clean_hr175_a045", "clean, HR 175, alpha 0.45",
                     t, every(len(t), 25, 360), expect_reason="ok"))
    t = synth(14, 200, 155, 0.8, rate=1.5, mix={"missed": 1.0})
    out.append(build("06_missed_beats", "1.5 % missed beats (merged RR)",
                     t, every(len(t), 25, 320), expect_reason="ok"))
    t = synth(15, 200, 155, 0.8, rate=1.5, mix={"extra": 1.0})
    out.append(build("07_extra_beats", "1.5 % spurious extra beats",
                     t, every(len(t), 25, 320), expect_reason="ok"))
    t = synth(16, 200, 150, 0.7, rate=2.0, mix={"ectopic": 1.0})
    out.append(build("08_ectopic_pairs", "2 % ectopic short-long pairs",
                     t, every(len(t), 25, 310), expect_reason="ok"))
    t = synth(17, 200, 150, 0.9, rate=2.0, mix={"burst": 1.0})
    out.append(build("09_bursts", "2 % garbage bursts", t,
                     every(len(t), 25, 310)))
    t = synth(18, 200, 160, 0.75, rate=8.0)
    out.append(build("10_high_artifact_rate", "8 % mixed artifacts: gate",
                     t, every(len(t), 25, 330), expect_reason="artifacts"))
    t = synth(19, 400, 150, 0.8)
    n = len(t)
    out.append(build("11_gap_reset", "gap in the middle resets the window",
                     t, [n // 2 - 1, n // 2 + 20, n // 2 + 150, n - 1],
                     gaps=[n // 2], expect_reason="warmup"))
    rng = np.random.default_rng(20)
    t = [int(v) for v in rng.integers(150, 1600, 400)]
    out.append(build("12_all_artifact", "uniform random RR 146-1562 ms",
                     t, [300, 350, 399]))
    t = synth(21, 200, 238, 0.5, sd=0.01, kind="steady")
    out.append(build("13_very_high_hr", "HR ~238 bpm: ring capacity 480",
                     t, every(len(t), 40, 500)))
    t = synth(22, 300, 45, 0.9, sd=0.03)
    out.append(build("14_very_low_hr", "HR 45: fewer than N_MIN beats",
                     t, every(len(t), 20, 100), expect_reason="few_beats"))
    t = synth(23, 300, 120, 0.8, kind="sprint", rate=2.0, mix=G.MIX_HELD)
    out.append(build("15_sprint_with_artifacts", "sprint + 2 % artifacts",
                     t, every(len(t), 30, 300)))
    t = synth(24, 200, 150, 0.8)
    t[300] = 154                                     # 150 ms
    t[340] = 2560                                    # 2500 ms
    out.append(build("16_hard_limits", "values outside 240..2000 ms",
                     t, every(len(t), 25, 320)))
    t = synth(25, 200, 140, 0.8, kind=lambda tt: sprint_offset(tt))
    n = len(t)
    out.append(build("17_sprint_transitional",
                     "+40 bpm sprint at 120-145 s: value shown, flagged "
                     "transitional", t, [n - 60, n - 30, n - 1],
                     expect_reason="ok", expect_trans=True))
    t = synth(26, 200, 140, 0.8)
    n = len(t)
    out.append(build("18_steady_not_transitional",
                     "steady HR 140: value shown, not transitional", t,
                     [n - 60, n - 30, n - 1], expect_reason="ok",
                     expect_trans=False))
    # ---- v0.2: compensated short-long pair rule (SPEC 4.4.1)
    t = synth(31, 200, 150, 0.8, rate=1.5, mix={"ectopic": 1.0},
              prem=(0.10, 0.15))
    out.append(build("19_ectopic_mild",
                     "1.5 % mild ectopic pairs (prematurity 10-15 %): "
                     "flagged by the pair rule, value shown",
                     t, every(len(t), 25, 320), expect_reason="ok",
                     expect_flag=F.ECTOPIC))
    t = synth(32, 200, 150, 0.8, rate=4.0, mix={"ectopic": 1.0},
              prem=(0.10, 0.15))
    out.append(build("20_ectopic_mild_gated",
                     "4 % mild ectopic pairs: detected, so the gate hides "
                     "the value (reason artifacts)",
                     t, every(len(t), 25, 320), expect_reason="artifacts",
                     expect_flag=F.ECTOPIC))
    # ---- v0.2: low-HR opening of the tolerance floor (SPEC 4.4.2)
    t = synth(44, 300, 66, 0.8, sd=0.02, rsa=0.11 * 909.0, resp=0.2)
    out.append(build("21_lowhr_strong_rsa",
                     "OPTIONAL rule on (config.LOWHR_ENABLED): 66 bpm, RSA "
                     "amplitude 11 %: no false alarms thanks to the opened "
                     "floor, value shown",
                     t, every(len(t), 25, 150), expect_reason="ok",
                     expect_clean=True, lowhr=True))
    t = synth(51, 300, 80, 0.8, sd=0.02, rsa=0.05 * 750.0, resp=0.25,
              rate=2.0, mix=G.MIX_HELD, prem=(0.10, 0.40))
    out.append(build("22_lowhr_rsa_artifacts",
                     "OPTIONAL rule on (config.LOWHR_ENABLED): 80 bpm, RSA "
                     "5 %, 2 % artifacts (held-out mix): still detected "
                     "with the opened floor",
                     t, every(len(t), 25, 150), expect_flag=F.MISSED,
                     lowhr=True))
    t = synth(44, 300, 66, 0.8, sd=0.02, rsa=0.11 * 909.0, resp=0.2)
    out.append(build("23_lowhr_strong_rsa_default",
                     "DEFAULT configuration, same series as vector 21 "
                     "(opening off): 2 isolated ECTOPIC beats and the value "
                     "is shown at every evaluation (with the previous rule, "
                     "ECTOPIC reconstructions kept out of ref: 12 flagged "
                     "beats and a hidden value at the last evaluation)",
                     t, every(len(t), 25, 150), expect_reason="ok",
                     expect_flag=F.ECTOPIC))
    # ---- v0.3: soft gap (SPEC 4.6.1), default behaviour
    t0 = synth(61, 270, 150, 0.8)
    t, gaps, gms = with_holes(t0, [(420, 4200)])
    ev = [gaps[0] - 1, gaps[0], gaps[0] + 10, gaps[0] + 40] + every(
        len(t), 25, gaps[0] + 75)
    out.append(build("24_soft_gap_basic",
                     "one 4.4 s hole at 150 bpm keeps the window: alpha1 "
                     "shown right after it, flagged transitional while the "
                     "junction (or a pending one) is in the window (boxes "
                     "straddling it skipped), unflagged once it has left",
                     t, ev, gaps=gaps, gap_ms=gms, expect_reason="ok"))
    out.append(build("25_soft_gap_unknown_length",
                     "same input as vector 24 but the length of the hole is "
                     "unknown (mark_gap_ms = -1: sensor change, "
                     "reconnection): hard reset, reason warmup for the next "
                     "120 s",
                     t, ev, gaps=gaps, gap_ms={g: -1 for g in gaps},
                     expect_reason="warmup"))
    t0 = synth(62, 480, 140, 0.8)
    t, gaps, gms = with_holes(t0, [(420, 3400), (500, 5000), (580, 5500),
                                   (660, 3600), (1000, 7200)])
    ev = [g + d for g in gaps for d in (0, 6)] + every(len(t), 40, 400)
    out.append(build("26_soft_gap_many",
                     "holes of ~3.4, 5.1, 5.6, 3.8 s "
                     "(fourth junction in the window: reason gaps, more "
                     "than JMAX) and 7.2 s (longer than G_SOFT: hard reset, "
                     "reason warmup)",
                     t, sorted(set(ev)), gaps=gaps, gap_ms=gms,
                     expect_reason="gaps"))
    t0 = synth(63, 260, 155, 0.75, rate=2.0, mix=G.MIX_HELD,
               prem=(0.10, 0.40))
    t, gaps, gms = with_holes(t0, [(440, 4600), (520, 3300)])
    out.append(build("27_soft_gap_artifacts",
                     "two holes with 2 % artifacts around them: pending "
                     "beats dropped, reference kept, prev forgotten",
                     t, every(len(t), 20, 380) + [gaps[0], gaps[1]],
                     gaps=gaps, gap_ms=gms, expect_flag=F.DROPPED))
    t0 = synth(64, 440, 55, 0.8, sd=0.03)
    t, gaps, gms = with_holes(t0, [(190, 3500), (230, 4200)])
    out.append(build("28_soft_gap_few_boxes",
                     "55 bpm (N ~ 110), two junctions: at some scales fewer "
                     "than 5/6 of the boxes stay, reason gaps; alpha1 once "
                     "the first one has aged out",
                     t, every(len(t), 10, gaps[1] + 5), gaps=gaps,
                     gap_ms=gms, expect_reason="gaps"))
    print(f"{len(out)} vectors written to {VEC}")
    for v in out:
        ev = v["expected"]["evaluations"]
        print(f"  {v['name']}: {len(v['input']['rr_ticks'])} beats, "
              f"reasons {sorted(set(e['reason'] for e in ev))}")


if __name__ == "__main__":
    main()
