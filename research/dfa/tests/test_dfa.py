"""Runnable checks (no pytest needed):

    python3 -B research/dfa/tests/test_dfa.py

1. reference DFA vs independent naive implementation and hand cases;
2. smoothness priors: banded vs dense vs explicit LDL' recurrences;
3. generator calibration is monotone;
4. float32 port vs float64 reference on random windows within the SPEC.md
   tolerance;
5. every vector in vectors/ self-validates: replaying it through the
   float32 port reproduces flags, corrected values (bit-exact), gate
   reasons, N, art % and alpha1 (bit-exact), and the float64 reference
   agrees within the stated tolerance.
"""
import glob
import json
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import dfa_f32 as F  # noqa: E402
import dfa_ref as D  # noqa: E402
import gen as G  # noqa: E402

TOL_F64 = 5e-3
FAILS = []


def check(cond, msg):
    print(("[ OK ] " if cond else "[FAIL] ") + msg)
    if not cond:
        FAILS.append(msg)


def hex32(v):
    return "0x%08x" % struct.unpack("<I", struct.pack("<f", float(v)))[0]


def t_reference():
    rng = np.random.default_rng(1)
    worst = 0.0
    for _ in range(20):
        x = 400 + 20 * G.powerlaw_noise(rng, int(rng.integers(64, 400)),
                                        rng.uniform(-0.5, 1.3))
        worst = max(worst, abs(D.dfa_alpha1(x) - D.dfa_naive(x)))
    check(worst < 1e-9, f"vectorised DFA == naive DFA (max diff {worst:.1e})")
    f2 = D.dfa_f2(np.array([1.0, -1.0] * 32))
    check(abs(f2[0] - 0.2) < 1e-12 and abs(f2[1] - 0.24) < 1e-12,
          "hand case alternating +-1: F2(4)=0.2, F2(5)=0.24")
    check(not np.isfinite(D.dfa_alpha1(np.full(100, 500.0))),
          "constant series -> undefined alpha1")
    rng = np.random.default_rng(2)
    a = np.mean([D.dfa_alpha1(rng.standard_normal(2 ** 14))
                 for _ in range(4)])
    check(0.55 < a < 0.61, f"white noise alpha1(4..16) = {a:.3f} "
          "(short-scale DFA bias, ~0.58)")


def t_sp():
    z = np.random.default_rng(3).normal(400, 15, 180)
    e1 = np.max(np.abs(D.sp_detrend(z) - D.sp_detrend_dense(z)))
    e2 = np.max(np.abs(D.sp_detrend_ldl(z) - D.sp_detrend(z)))
    check(e1 < 1e-6 and e2 < 1e-6,
          f"SP banded/dense/LDL agree ({e1:.1e}, {e2:.1e})")


def t_calibration():
    b, a = G.calibrate()
    check(bool(np.all(np.diff(a) > 0)), "generator beta->alpha1 monotone")


def t_f32_random():
    rng = np.random.default_rng(4)
    worst = 0.0
    for _ in range(25):
        sc = G.scenario(rng, "held")
        rr = G.make_rr(rng, 125, sc["hr"], sc["alpha"], sc["sd_frac"],
                       sc["kind"], sc["rsa"], sc["resp"])
        x = rr[-300:].astype(np.float32)
        q = F.Alpha1F32()
        q.x[:len(x)] = x
        a32 = float(q.alpha_of_x(len(x)))
        a64 = D.dfa_alpha1(x.astype(np.float64), sp_lambda=500)
        worst = max(worst, abs(a32 - a64))
    check(worst <= TOL_F64, f"float32 port vs float64 on 25 windows: max "
          f"{worst:.1e} <= {TOL_F64}")


def t_vectors():
    files = sorted(glob.glob(os.path.join(os.path.dirname(HERE), "vectors",
                                          "*.json")))
    check(len(files) >= 18, f"{len(files)} vectors present (>= 18)")
    for path in files:
        v = json.load(open(path))
        inp, exp = v["input"], v["expected"]
        rr = [np.float32(np.float32(np.float32(t) * np.float32(1000.0)) /
                         np.float32(1024.0)) for t in inp["rr_ticks"]]
        ok = all(float(a) == b for a, b in zip(rr, inp["rr_ms"]))
        q, ev = F.run_vector(rr, inp["evaluate_after_beat"],
                             inp["mark_gap_before_beat"])
        ok &= q.raw_flags == exp["raw_flags"]
        ok &= [hex32(x) for x, _ in q.out_log] == exp["corrected_hex"]
        ok &= [f for _, f in q.out_log] == exp["corrected_flags"]
        ok &= len(ev) == len(exp["evaluations"])
        p = D.Pipeline()
        gaps = set(inp["mark_gap_before_beat"])
        evs = set(inp["evaluate_after_beat"])
        e64 = []
        for i, x in enumerate(rr):
            if i in gaps:
                p.mark_gap()
            p.add_beat(float(x))
            if i in evs:
                e64.append(p.evaluate())
        for (i, a, reason, n, art, tr), e, r64 in zip(
                ev, exp["evaluations"], e64):
            ok &= (i == e["after_beat"] and reason == e["reason"]
                   and n == e["n"] and hex32(art) == e["art_pct_hex"]
                   and tr == e["transitional"] and tr == r64[4])
            ok &= reason == r64[1] and n == r64[2]
            if a is not None:
                ok &= hex32(a) == e["alpha1_hex"]
                ok &= abs(float(a) - r64[0]) <= TOL_F64
            else:
                ok &= "alpha1" not in e
        check(bool(ok), f"vector {v['name']} self-validates")


def main():
    t_reference()
    t_sp()
    t_calibration()
    t_f32_random()
    t_vectors()
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
