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
          expect_trans=None):
    rr = ms_of(ticks)
    q, ev32 = F.run_vector(rr, eval_after, gaps)
    p = D.Pipeline()
    ev64 = []
    evs, gps = set(eval_after), set(gaps)
    for i, v in enumerate(rr):
        if i in gps:
            p.mark_gap()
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
    if expect_trans is not None:
        shown = [e["transitional"] for e in evals if e["show"]]
        assert shown and all(t == expect_trans for t in shown), (name, shown)
    vec = {
        "name": name, "description": desc,
        "input": {"rr_ticks": ticks, "rr_ms": [float(v) for v in rr],
                  "mark_gap_before_beat": sorted(gaps),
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
          rate=0.0, mix=None):
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, dur, hr, a, sd, kind, rsa, resp)
    if rate:
        rr, _, _ = G.inject(rng, rr, rate, mix or G.MIX_DEV)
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
    print(f"{len(out)} vectors written to {VEC}")
    for v in out:
        ev = v["expected"]["evaluations"]
        print(f"  {v['name']}: {len(v['input']['rr_ticks'])} beats, "
              f"reasons {sorted(set(e['reason'] for e in ev))}")


if __name__ == "__main__":
    main()
