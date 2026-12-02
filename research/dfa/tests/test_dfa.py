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
        cfg = v.get("config", {})
        low = cfg.get("LOWHR_ENABLED")
        soft = cfg.get("SOFT_GAP_ENABLED")
        old_cfg = F.LOWHR_ENABLED, F.SOFT_GAP_ENABLED
        if low is not None:
            F.LOWHR_ENABLED = low
        if soft is not None:
            F.SOFT_GAP_ENABLED = soft
        gm = dict(zip(inp["mark_gap_before_beat"],
                      inp.get("mark_gap_ms", [])))
        try:
            q, ev = F.run_vector(rr, inp["evaluate_after_beat"],
                                 inp["mark_gap_before_beat"], gm)
        finally:
            F.LOWHR_ENABLED, F.SOFT_GAP_ENABLED = old_cfg
        ok &= q.raw_flags == exp["raw_flags"]
        ok &= [hex32(x) for x, _ in q.out_log] == exp["corrected_hex"]
        ok &= [f for _, f in q.out_log] == exp["corrected_flags"]
        ok &= len(ev) == len(exp["evaluations"])
        p = D.Pipeline(D.Params(LOW_ON=low) if low is not None else None,
                       g=(type("G", (D.Gate,), dict(SOFT_ENABLED=soft))
                          if soft is not None else D.Gate))
        gaps = set(inp["mark_gap_before_beat"])
        evs = set(inp["evaluate_after_beat"])
        e64 = []
        for i, x in enumerate(rr):
            if i in gaps:
                p.mark_gap(gm.get(i, -1))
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


def _lock_cases():
    t = np.arange(300) * 1.132
    return [
        ("strong 53 bpm RSA",
         1132.0 * (1.0 + 0.22 * np.sin(2.0 * np.pi * t / 6.0))),
        ("fast drop 180 -> 95 bpm",
         np.concatenate([
             np.full(30, 333.0),
             np.linspace(333.0, 632.0, 12),
             632.0 + 15.0 * np.sin(np.arange(250) * 0.6),
         ])),
        ("fast jump 53 -> 110 bpm",
         np.concatenate([
             np.full(30, 1132.0),
             np.linspace(1132.0, 545.0, 8),
             545.0 + 10.0 * np.sin(np.arange(250) * 0.6),
         ])),
        ("5 short settling beats -> 53 bpm",
         np.concatenate([
             np.full(5, 560.0),
             1132.0 + 30.0 * np.sin(np.arange(200) * 0.9),
         ])),
    ]
def t_no_harmonic_lock(low=False):
    old_low = F.LOWHR_ENABLED
    F.LOWHR_ENABLED = low
    try:
        for label, rr in _lock_cases():
            p32 = F.Alpha1F32()
            p64 = D.Pipeline(D.Params(LOW_ON=low))
            for r in rr:
                p32.add_beat(float(r))
                p64.add_beat(float(r))
            _, r32, _, art32, _ = p32.evaluate()
            _, r64, _, art64, _ = p64.evaluate()
            check(r32 == "ok" and float(art32) == 0.0
                  and r64 == "ok" and float(art64) == 0.0,
                  f"no harmonic lock ({label}"
                  f"{', LOWHR opening on' if low else ''}): "
                  f"f32={r32}/{float(art32):.1f}%, "
                  f"f64={r64}/{float(art64):.1f}%")
    finally:
        F.LOWHR_ENABLED = old_low


def t_ectopic_enters_ref():
    """SPEC 4.5: ECTOPIC reconstructions (same number of beats) enter ref,
    MISSED / EXTRA / OUTLIER do not; the reseed leaves ref empty even when
    the beat that triggers it is an ECTOPIC one (push first, then clear)."""
    base = [800.0, 804.0, 797.0, 802.0, 799.0, 803.0, 798.0, 801.0]
    rr = [base[i % len(base)] for i in range(40)]
    # compensated pair 650 + 980 -> two ECTOPIC beats of 815 ms
    pair = rr[:25] + [650.0, 980.0] + rr[25:]
    c = D.Corrector()
    c64 = None
    for i, r in enumerate(pair):
        out = c.feed(r)
        if any(f == D.F_ECTOPIC for _, f in out):
            c64 = [v for v in c.ref]
            break
    q = F.Alpha1F32()
    c32 = None
    for r in pair:
        q.add_beat(r)
        if any(f == F.ECTOPIC for _, f in q.out_log):
            c32 = [float(v) for v in q._ref_values()]
            break
    check(c64 is not None and c32 is not None and c64.count(815.0) == 2
          and c32.count(815.0) == 2,
          "ECTOPIC pair enters ref (two values of 815.0 ms), f64 and f32")
    # a merged (missed) interval 1627 ms -> two MISSED beats of 813.5 ms
    missed = rr[:25] + [1627.0] + rr[25:]
    c = D.Corrector()
    q = F.Alpha1F32()
    got = []
    for r in missed:
        c.feed(r)
        q.add_beat(r)
        got.append((813.5 in c.ref, 813.5 in [float(v) for v in
                                              q._ref_values()]))
    seen = any(f == D.F_MISSED for f in c.raw_flags)
    check(seen and not any(a or b for a, b in got),
          "MISSED reconstruction never enters ref, f64 and f32")
    # reseed with an ECTOPIC beat as the trigger: ref ends empty
    c = D.Corrector()
    for r in rr:
        c.feed(r)
    c.n_out_run = c.p.RESEED_N - 1
    c._book_recon(D.F_ECTOPIC, [815.0, 815.0])
    q = F.Alpha1F32()
    for r in rr:
        q.add_beat(r)
    q.out_run = F.RESEED_N - 1
    q._accept(2, [F.f32(815.0), F.f32(815.0)], F.ECTOPIC)
    check(c.ref == [] and c.n_out_run == 0 and q.ref_n == 0
          and q.out_run == 0,
          "reseed triggered by an ECTOPIC beat leaves ref empty")


# ------------------------------------------------ v0.2 rules (SPEC 4.4.1/2)
class _Switch:
    """Temporarily set the dfa_f32 module switches."""

    def __init__(self, pair, low):
        self.new = (pair, low)

    def __enter__(self):
        self.old = (F.PAIR_ENABLED, F.LOWHR_ENABLED)
        F.PAIR_ENABLED, F.LOWHR_ENABLED = self.new

    def __exit__(self, *a):
        F.PAIR_ENABLED, F.LOWHR_ENABLED = self.old


def _f32_run(rr, pair, low):
    with _Switch(pair, low):
        q = F.Alpha1F32()
        for r in rr:
            q.add_beat(float(r))
        q.flush()
    return q


def _f64_run(rr, pair, low):
    p = D.Params(PAIR_ON=pair, LOW_ON=low)
    return D.correct_series(rr, p)


def _vec_rr(name):
    v = json.load(open(os.path.join(os.path.dirname(HERE), "vectors",
                                    name + ".json")))
    return [np.float32(x) for x in v["input"]["rr_ms"]]


def t_new_rules_clean_identity():
    """Clean series on which neither rule fires are bit-for-bit unchanged
    (f32: all corrected values and flags; f64: all values and flags)."""
    names = ["03_clean_hr160_a075", "04_clean_hr130_a100",
             "05_clean_hr175_a045", "13_very_high_hr", "02_constant_rr"]
    for name in names:
        rr = _vec_rr(name)
        a = _f32_run(rr, False, False)
        b = _f32_run(rr, True, True)
        same32 = ([hex32(v) for v, _ in a.out_log] ==
                  [hex32(v) for v, _ in b.out_log]
                  and [f for _, f in a.out_log] == [f for _, f in b.out_log]
                  and a.raw_flags == b.raw_flags)
        va, fa, ra = _f64_run([float(x) for x in rr], False, False)
        vb, fb, rb = _f64_run([float(x) for x in rr], True, True)
        same64 = (np.array_equal(va, vb) and np.array_equal(fa, fb)
                  and np.array_equal(ra, rb))
        check(same32 and same64, f"new rules do not change clean series "
              f"{name} (f32 and f64 identical)")


def _ectopic_series(p, idx):
    rng = np.random.default_rng(31)
    rr = G.make_rr(rng, 200, 150.0, 0.75, 0.02, "steady")
    rr = np.round(rr / G.TICK_MS) * G.TICK_MS
    rr = rr.copy()
    truth = np.zeros(len(rr), bool)
    for i in idx:
        s0, s1 = rr[i], rr[i + 1]
        rr[i] = s0 * (1.0 - p)
        rr[i + 1] = s1 + s0 * p
        truth[i:i + 2] = True
    return rr, truth


def t_pair_rule():
    idx = [60, 100, 140, 180, 220]
    for p in (0.11, 0.12):
        rr, truth = _ectopic_series(p, idx)
        # rule off: the mild pair passes as normal (documented blind spot)
        off64 = _f64_run(rr, False, False)[2]
        on64 = _f64_run(rr, True, False)[2]
        off32 = np.array(_f32_run(rr, False, False).raw_flags)
        on32 = np.array(_f32_run(rr, True, False).raw_flags)
        check(int((off64[truth] != 0).sum()) <= 3 and
              int((off32[truth] != 0).sum()) <= 3,
              f"pair rule off: {int(100 * p)} % ectopics mostly undetected "
              f"({int((off32[truth] != 0).sum())} of {int(truth.sum())} "
              "beats flagged; documented blind spot)")
        check(bool(np.all(on64[truth] == D.F_ECTOPIC)) and
              int((on64[~truth] != 0).sum()) == 0 and
              bool(np.all(on32[truth] == F.ECTOPIC)) and
              int((on32[~truth] != 0).sum()) == 0,
              f"pair rule on: all {len(idx)} ectopic pairs ({int(100 * p)} "
              "%) flagged ECTOPIC, no false alarms (f32 and f64)")
    # corrected values: both beats replaced by their mean, time preserved
    rr, truth = _ectopic_series(0.12, [60])
    q = _f32_run(rr, True, False)
    vals = np.array([float(v) for v, _ in q.out_log])
    exp = float(np.float32(np.float32(rr[60] + rr[61]) / np.float32(2.0)))
    check(vals[60] == exp and vals[61] == exp,
          "pair rule replaces both beats by their mean (f32 bit-exact)")
    # a large ectopic (35 %) is handled the same with and without the rule
    rr, truth = _ectopic_series(0.35, [60, 140])
    a = _f32_run(rr, False, False)
    b = _f32_run(rr, True, False)
    check([hex32(v) for v, _ in a.out_log] == [hex32(v) for v, _ in b.out_log]
          and a.raw_flags == b.raw_flags and a.raw_flags[60] == F.ECTOPIC,
          "35 % ectopic: output identical with and without the pair rule")


def t_lowhr_rule():
    rng = np.random.default_rng(37)
    rr = G.make_rr(rng, 200, 62.0, 0.8, 0.02, "steady",
                   rsa_ms=0.12 * 968.0, resp_hz=0.22)
    rr = np.round(rr / G.TICK_MS) * G.TICK_MS
    n_off = int((np.array(_f32_run(rr, False, False).raw_flags) != 0).sum())
    n_on = int((np.array(_f32_run(rr, False, True).raw_flags) != 0).sum())
    d_off = int((_f64_run(rr, False, False)[2] != 0).sum())
    d_on = int((_f64_run(rr, False, True)[2] != 0).sum())
    check(n_on < n_off and d_on < d_off and n_on <= 0.5 * n_off,
          f"low-HR opening rule: strong-RSA 62 bpm series false alarms "
          f"{n_off} -> {n_on} (f32), {d_off} -> {d_on} (f64)")
    # no effect when the reference median is <= M_LOW (HR >= 100 bpm)
    rr = _vec_rr("03_clean_hr160_a075")
    a = _f32_run(rr, False, False)
    b = _f32_run(rr, False, True)
    check(a.raw_flags == b.raw_flags and
          [hex32(v) for v, _ in a.out_log] == [hex32(v) for v, _ in b.out_log],
          "low-HR opening rule inactive at 160 bpm (bit-identical)")
    check(F.LOWHR_ENABLED is False and D.Params().LOW_ON is False,
          "low-HR opening rule is DISABLED by default (its held-out was "
          "not repeated with the current accept(); REPORT.md 5.8, 5.10)")
    # constants of the opening ramp are exactly the SPEC values
    check(hex32(F.TAU_OPEN) == "0x3dcccccd" and float(F.M_LOW) == 600.0
          and float(F.M_SPAN) == 300.0 and hex32(F.TAU_DIP) == "0x3da3d70a",
          "opening/dip constants match the SPEC hex values")


# ---------------------------------------------- soft gap (SPEC 4.6.1)
def _vec_json(name):
    return json.load(open(os.path.join(os.path.dirname(HERE), "vectors",
                                       name + ".json")))


def _soft_run(name, soft, gap_ms=None, evals=None):
    """Replay a vector through the f32 port with the soft mode set; returns
    (pipeline, evaluations). gap_ms overrides the recorded hole lengths."""
    v = _vec_json(name)
    inp = v["input"]
    rr = [np.float32(x) for x in inp["rr_ms"]]
    gm = (dict(zip(inp["mark_gap_before_beat"], inp["mark_gap_ms"]))
          if gap_ms is None else gap_ms)
    old = F.SOFT_GAP_ENABLED
    F.SOFT_GAP_ENABLED = soft
    try:
        return F.run_vector(rr, evals or inp["evaluate_after_beat"],
                            inp["mark_gap_before_beat"], gm)
    finally:
        F.SOFT_GAP_ENABLED = old


def _same(a, b):
    (qa, ea), (qb, eb) = a, b
    ev = lambda e: [(i, r, n, hex32(art), tr, None if x is None else hex32(x))
                    for i, x, r, n, art, tr in e]
    return (qa.raw_flags == qb.raw_flags
            and [(hex32(x), f) for x, f in qa.out_log] ==
            [(hex32(x), f) for x, f in qb.out_log] and ev(ea) == ev(eb))


def t_soft_gap():
    check(F.SOFT_GAP_ENABLED is True and D.Gate.SOFT_ENABLED is True,
          "soft gap mode is ENABLED by default (REPORT.md 5.9: adopted "
          "with the `~` flag on every window that contains a junction)")
    check(F.G_SOFT_MS == 6000 and F.JMAX == 3 and F.VALID_NUM == 5
          and F.VALID_DEN == 6 and F.JUNC == 128 and F.FLAG_MASK == 127
          and D.Gate.G_SOFT_MS == 6000.0 and D.Gate.JMAX == 3
          and D.Gate.VALID_NUM == 5 and D.Gate.VALID_DEN == 6,
          "soft gap constants match SPEC 4.6.1 in f32 and f64")
    # 1. mode ON without soft gaps changes nothing (clean series, and the
    #    hard-gap vector 11 whose gap_ms is unknown = -1)
    for name in ("03_clean_hr160_a075", "05_clean_hr175_a045",
                 "13_very_high_hr", "11_gap_reset", "10_high_artifact_rate"):
        v = _vec_json(name)
        inp = v["input"]
        rr = [np.float32(x) for x in inp["rr_ms"]]
        runs = []
        for soft in (False, True):
            old = F.SOFT_GAP_ENABLED
            F.SOFT_GAP_ENABLED = soft
            try:
                runs.append(F.run_vector(rr, inp["evaluate_after_beat"],
                                         inp["mark_gap_before_beat"]))
            finally:
                F.SOFT_GAP_ENABLED = old
        check(_same(*runs), f"soft mode ON, no soft gap: {name} identical "
              "to OFF (bit-exact)")
    # 2. a hole longer than G_SOFT_MS (or unknown) is the hard reset
    for ms in (6001, 7000, -1):
        a = _soft_run("24_soft_gap_basic", False, {420: ms})
        b = _soft_run("24_soft_gap_basic", True, {420: ms})
        check(_same(a, b), f"hole of {ms} ms with the mode ON is the hard "
              "reset (bit-exact with OFF)")
    a = _soft_run("24_soft_gap_basic", True, {420: 6000})
    b = _soft_run("24_soft_gap_basic", True, {420: 6001})
    check(not _same(a, b), "G_SOFT_MS boundary: 6000 ms is soft, 6001 ms "
          "is hard")
    # 3. state after a soft gap (f32): ring, ref, elapsed, full kept; prev
    #    and pending dropped; marker on the first beat after the hole
    v = _vec_json("24_soft_gap_basic")
    inp = v["input"]
    rr = [np.float32(x) for x in inp["rr_ms"]]
    g0 = inp["mark_gap_before_beat"][0]
    old = F.SOFT_GAP_ENABLED
    F.SOFT_GAP_ENABLED = True
    try:
        q = F.Alpha1F32()
        for r in rr[:g0]:
            q.add_beat(r)
        before = (q.ring_n, q.ring_head, q.ref_n, q.full, float(q.elapsed),
                  q.pend_n, q.out_run)
        pend_before = q.pend_n
        q.mark_gap(inp["mark_gap_ms"][0])
        after = (q.ring_n, q.ring_head, q.ref_n, q.full, float(q.elapsed))
        dropped = q.raw_flags.count(F.DROPPED)
        st_ok = (before[:5] == after and q.pend_n == 0 and q.prev is None
                 and q.out_run == 0 and q.junc_pending and
                 dropped == pend_before == F.LOOK)
        n_before = q.ring_n
        for r in rr[g0:g0 + 8]:
            q.add_beat(r)
        marks = [int(q.rflag[(q.ring_head - 1 - j) % F.CAP]) & F.JUNC
                 for j in range(q.ring_n - n_before)]
        first = (q.ring_head - (q.ring_n - n_before)) % F.CAP
        check(st_ok and sum(1 for m in marks if m) == 1
              and int(q.rflag[first]) & F.JUNC
              and not q.junc_pending,
              "soft gap: ring/ref/elapsed/full kept, prev and pending "
              "dropped (DROPPED), one marker on the first beat after it")
        # no beat is invented: corrected beats + dropped + still pending
        # = raw beats fed (no artifacts in this series)
        q2, _ = _soft_run("24_soft_gap_basic", True)
        check(len(q2.out_log) + q2.raw_flags.count(F.DROPPED) + q2.pend_n
              == len(rr) and all(f == F.OK for _, f in q2.out_log),
              "soft gap never interpolates: corrected beats + dropped + "
              "pending = raw beats, none flagged")
    finally:
        F.SOFT_GAP_ENABLED = old
    # 4. the window is the newest beats whose sum is <= W_MS (hole time is
    #    not counted) and the junction index agrees in f32 and f64
    q, ev = _soft_run("24_soft_gap_basic", True)
    vals = [float(x) for x, _ in q.out_log]
    p64 = D.Pipeline(g=type("G", (D.Gate,), dict(SOFT_ENABLED=True)))
    for i, x in enumerate(rr):
        if i == g0:
            p64.mark_gap(inp["mark_gap_ms"][0])
        p64.add_beat(float(x))
    old = F.SOFT_GAP_ENABLED
    F.SOFT_GAP_ENABLED = True
    try:
        q.evaluate()
        p64.evaluate()
    finally:
        F.SOFT_GAP_ENABLED = old
    acc, n = 0.0, 0
    for v_ in reversed(vals):
        if acc + v_ > 120000.0:
            break
        acc += v_
        n += 1
    check(q.jn == 1 and list(q.junc[:q.jn]) == p64.last_J
          and ev[-1][3] == n,
          f"junction index agrees in f32 and f64 ({list(q.junc[:q.jn])}); "
          f"window n = {n} newest corrected beats")
    # 5. gate reasons of the vectors: JMAX and valid boxes
    r26 = {e["reason"] for e in _vec_json("26_soft_gap_many")["expected"]
           ["evaluations"]}
    r28 = {e["reason"] for e in _vec_json("28_soft_gap_few_boxes")
           ["expected"]["evaluations"]}
    check({"gaps", "ok", "warmup"} <= r26 and {"gaps", "ok"} <= r28,
          "vectors exercise reason gaps (4 junctions; fewer than 5/6 of "
          "the boxes) and the hard reset of a 7.5 s hole")
    # 5b. the `~` flag: every window with a junction, or ending before a
    #     pending one, is transitional; no unflagged window has one
    pend_ok = False
    q = F.Alpha1F32()
    for r in rr[:g0]:
        q.add_beat(r)
    tr_pre = q.evaluate()[4]
    q.mark_gap(inp["mark_gap_ms"][0])
    tr_pend = q.evaluate()[4]
    pend_ok = (not tr_pre) and tr_pend and q.junc_pending and q.jn == 0
    for r in rr[g0:g0 + 12]:
        q.add_beat(r)
    tr_in = q.evaluate()[4]
    pend_ok &= tr_in and q.jn == 1 and not q.junc_pending
    check(pend_ok, "steady series: unflagged before the hole, flagged "
          "while the junction is pending and once it is in the window")
    for name in ("24_soft_gap_basic", "26_soft_gap_many",
                 "27_soft_gap_artifacts", "28_soft_gap_few_boxes",
                 "11_gap_reset", "10_high_artifact_rate"):
        v = _vec_json(name)
        inp_ = v["input"]
        rr_ = [np.float32(x) for x in inp_["rr_ms"]]
        gp = dict(zip(inp_["mark_gap_before_beat"],
                      inp_.get("mark_gap_ms", [])))
        evs = set(inp_["evaluate_after_beat"])
        q = F.Alpha1F32()
        bad = flagged_j = unfl = 0
        for i, r in enumerate(rr_):
            if i in gp or i in inp_["mark_gap_before_beat"]:
                q.mark_gap(gp.get(i, -1))
            q.add_beat(r)
            if i in evs:
                tr = q.evaluate()[4]
                has = q.jn > 0 or q.jover or q.junc_pending
                bad += tr != (q.trans_rule or has)
                flagged_j += has and tr
                unfl += (not tr) and (not has)
        check(bad == 0 and (flagged_j > 0 or name in (
            "11_gap_reset", "10_high_artifact_rate")),
            f"{name}: transitional == block rule OR junction (no unflagged "
            f"window has a junction; {flagged_j} flagged by a junction, "
            f"{unfl} unflagged)")
    ev24 = _vec_json("24_soft_gap_basic")["expected"]["evaluations"]
    g24 = _vec_json("24_soft_gap_basic")["input"]["mark_gap_before_beat"][0]
    check(all((not e["transitional"]) == (e["after_beat"] < g24)
              for e in ev24),
          "vector 24 (steady HR): transitional is false before the hole "
          "and true at every evaluation after it")
    # 5c. mode switched OFF: the hole is a hard reset, no junction flag
    check(_same(_soft_run("24_soft_gap_basic", False),
                _soft_run("25_soft_gap_unknown_length", True)),
          "SOFT_GAP_ENABLED = False: vector 24's input behaves exactly like "
          "an unknown hole (vector 25, hard reset)")
    # 6. DFA with skipped boxes: manual box loop
    rng = np.random.default_rng(71)
    x = 800.0 + 30.0 * G.powerlaw_noise(rng, 261, 0.8)
    for J in ([37], [37, 100, 163], [48], [], [5, 255]):
        f2, nbv, nbg = D.dfa_f2_junc(x, J)
        y = np.cumsum(x - x.mean())
        ok_all = True
        for k, nsc in enumerate(D.SCALES):
            nb = len(y) // nsc
            tot, cnt = 0.0, 0
            for b in range(nb):
                if any(b * nsc < j < (b + 1) * nsc for j in J):
                    continue
                seg = y[b * nsc:(b + 1) * nsc]
                t = np.arange(nsc)
                c = np.polyfit(t, seg, 1)
                tot += float(((seg - np.polyval(c, t)) ** 2).sum())
                cnt += 1
            ok_all &= (cnt == nbv[k] and nbg[k] == nb and
                       abs(tot / (cnt * nsc) - f2[k]) < 1e-6 * f2[k])
        check(ok_all, f"skipped-box DFA == manual loop (junctions {J})")
    check(np.array_equal(D.dfa_f2_junc(x, [])[0], D.dfa_f2(x)),
          "no junction: skipped-box DFA == dfa_f2 (bit-exact)")


def main():
    t_reference()
    t_sp()
    t_calibration()
    t_f32_random()
    t_vectors()
    t_no_harmonic_lock()
    t_no_harmonic_lock(low=True)
    t_ectopic_enters_ref()
    t_new_rules_clean_identity()
    t_pair_rule()
    t_lowhr_rule()
    t_soft_gap()
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED")
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
