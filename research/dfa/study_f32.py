"""Task 4: float32 numerics, operation counts and memory.

Writes results/f32.txt.
"""
import math

import numpy as np

from common import Out, fmt_table, pmap
import dfa_f32 as F
import dfa_ref as D
import gen as G

f32 = np.float32


def _window(rng, split="dev"):
    sc = G.scenario(rng, split)
    rr = G.make_rr(rng, 125, sc["hr"], sc["alpha"], sc["sd_frac"],
                   sc["kind"], sc["rsa"], sc["resp"])
    cs = np.cumsum(rr[::-1])
    n = int(np.searchsorted(cs, 120000.0, side="right"))
    return rr[len(rr) - n:].astype(np.float32)


def prefix_sum_f32(x):
    """Naive float32 alternative (NOT used): global prefix sums of y, k*y,
    y^2 and closed-form residuals per box. Shows the cancellation problem."""
    x = np.asarray(x, np.float32)
    y = np.cumsum(x - f32(x.mean()), dtype=np.float32)
    k = np.arange(1, len(y) + 1, dtype=np.float32)
    s0 = np.concatenate([[f32(0)], np.cumsum(y, dtype=np.float32)])
    s1 = np.concatenate([[f32(0)], np.cumsum(k * y, dtype=np.float32)])
    s2 = np.concatenate([[f32(0)], np.cumsum(y * y, dtype=np.float32)])
    f2 = []
    for n in D.SCALES:
        nb = len(y) // n
        a = np.arange(nb) * n
        b = a + n
        sy = s0[b] - s0[a]
        sky = s1[b] - s1[a]
        syy = s2[b] - s2[a]
        kbar = (a + 1 + b).astype(np.float32) / f32(2)
        sxx = f32(n * (n * n - 1) / 12.0)
        sxy = sky - kbar * sy
        res = syy - sy * sy / f32(n) - sxy * sxy / sxx
        f2.append(float(np.maximum(res, 0).sum()) / (nb * n))
    return D.alpha_from_f2(np.array(f2))


def no_centre_f32(x):
    """Float32 alternative (NOT used): profile of the raw RR (no mean
    subtraction); DFA-1 is invariant to it in exact arithmetic."""
    x = np.asarray(x, np.float32)
    y = np.cumsum(x, dtype=np.float32)
    f2 = []
    for n in D.SCALES:
        nb = len(y) // n
        Y = y[:nb * n].reshape(nb, n)
        xc = (np.arange(n) - (n - 1) / 2.0).astype(np.float32)
        d = Y - Y.mean(axis=1, keepdims=True, dtype=np.float32)
        sxy = d @ xc
        syy = (d * d).sum(axis=1, dtype=np.float32)
        res = syy - sxy * sxy / f32(n * (n * n - 1) / 12.0)
        f2.append(float(np.maximum(res, 0).sum()) / (nb * n))
    return D.alpha_from_f2(np.array(f2))


def _one(seed):
    rng = np.random.default_rng(seed)
    x = _window(rng, "dev" if seed % 2 else "held")
    n = len(x)
    q = F.Alpha1F32()
    q.x[:n] = x
    a32 = q.alpha_of_x(n, sp=True)
    q.x[:n] = x
    a32n = q.alpha_of_x(n, sp=False)
    xd = x.astype(np.float64)
    a64 = D.dfa_alpha1(xd, sp_lambda=500)
    a64n = D.dfa_alpha1(xd)
    # attribution: float64 SP, then float32 DFA
    det = D.sp_detrend(xd).astype(np.float32)
    q.x[:n] = det
    a_mixed = q.alpha_of_x(n, sp=False)
    return (float(a32) - a64, float(a32n) - a64n, float(a_mixed) - a64,
            prefix_sum_f32(x) - a64n, no_centre_f32(x) - a64n, n)


def numerics(out):
    out("## 1. float32 vs float64 on identical 120 s windows (2000 "
        "windows, dev+held scenarios)")
    res = np.array(pmap(_one, range(70000, 72000)))
    rows = []
    names = ["SPEC f32 (SP + DFA) vs f64", "SPEC f32 DFA only (no SP)",
             "f64 SP -> f32 DFA (SP share)",
             "naive prefix-sum DFA f32 (rejected)",
             "uncentred profile f32 (rejected)"]
    for k, nm in enumerate(names):
        e = np.abs(res[:, k])
        rows.append([nm, f"{e.mean():.2e}", f"{np.percentile(e, 99):.2e}",
                     f"{e.max():.2e}"])
    for line in fmt_table(["variant", "mean |diff|", "P99", "max"], rows):
        out(line)
    out(f"N range in these windows: {int(res[:, 5].min())}.."
        f"{int(res[:, 5].max())}")
    out("")
    return res


def _stream(seed):
    rng = np.random.default_rng(seed)
    sc = G.scenario(rng, "held")
    rr = G.make_rr(rng, 300, sc["hr"], sc["alpha"], sc["sd_frac"],
                   sc["kind"], sc["rsa"], sc["resp"])
    raw, _, _ = G.inject(rng, rr, [0, 1, 2, 3, 5, 8][seed % 6], sc["mix"],
                         sc["prem"], sc["burst"])
    raw = raw.astype(np.float32)
    p = D.Pipeline()
    q = F.Alpha1F32()
    worst, gate_diff, n_eval, n_ok = 0.0, 0, 0, 0
    gap_at = len(raw) // 2 if seed % 5 == 0 else -1
    for i, v in enumerate(raw):
        if i == gap_at:
            p.mark_gap()
            q.mark_gap()
        p.add_beat(float(v))
        q.add_beat(v)
        if i % 24 == 23:
            a = p.evaluate()
            b = q.evaluate()
            n_eval += 1
            if a[1] != b[1] or a[2] != b[2] or a[4] != b[4]:
                gate_diff += 1
            elif a[0] is not None:
                n_ok += 1
                worst = max(worst, abs(a[0] - float(b[0])))
    flags_equal = p.all_raw_flags() == q.raw_flags
    vals_equal = bool(np.array_equal(
        np.array(p.vals[-min(len(p.vals), F.CAP):], np.float32),
        np.array([q.ring[(q.ring_head - q.ring_n + j) % F.CAP]
                  for j in range(q.ring_n)], np.float32)))
    return worst, gate_diff, n_eval, n_ok, flags_equal, vals_equal


def streaming(out):
    out("## 2. Full streaming pipeline: float32 port vs float64 reference "
        "(120 held-out series of 300 s, artifacts 0-8 %, 20 % with a gap, "
        "evaluation every 24 beats)")
    res = pmap(_stream, range(80000, 80120))
    worst = max(r[0] for r in res)
    gd = sum(r[1] for r in res)
    ne = sum(r[2] for r in res)
    nok = sum(r[3] for r in res)
    fe = sum(1 for r in res if r[4])
    ve = sum(1 for r in res if r[5])
    out(f"evaluations: {ne}; with a number in both: {nok}; gate/N/"
        f"transitional disagreements: {gd}")
    out(f"max |alpha_f64 - alpha_f32| over shown values: {worst:.2e}")
    out(f"series with identical per-beat flags: {fe}/{len(res)}; with "
        f"corrected values equal after rounding f64->f32: {ve}/{len(res)}")
    out("")


def opcounts(out):
    out("## 3. Operation counts per alpha1 evaluation (float32 port "
        "counters; adds include subtractions)")
    rows = []
    for n in (120, 200, 320, 440, 480):
        q = F.Alpha1F32(count_ops=True)
        rng = np.random.default_rng(n)
        q.x[:n] = (400 + 10 * rng.standard_normal(n)).astype(np.float32)
        o = q.ops
        q.alpha_of_x(n)
        rows.append([n, o.add, o.mul, o.div, o.log,
                     o.add + o.mul + o.div + o.log])
    for line in fmt_table(["N", "add/sub", "mul", "div", "ln", "total"],
                          rows):
        out(line)
    out("")
    out("Per-phase split for N = 440 (220 bpm x 120 s):")
    n = 440
    sp = 10 + 8 + 6               # per element
    ph = [("P0 snapshot + mean + centring", 3 * n),
          ("P1 SP factor + solves", sp * n),
          ("P2 profile + scales 4..7", 3 * n + 4 * 7 * n),
          ("P3 scales 8..11", 4 * 7 * n),
          ("P4 scales 12..16 + combine", 5 * 7 * n + 13 * 3)]
    for name, c in ph:
        out(f"- {name}: ~{c} float ops")
    out("")


def memory(out):
    cap = F.CAP
    rows = [("ring: corrected RR (Float)", cap, 4),
            ("ring: flags (ByteArray)", cap, 1),
            ("eval scratch x / profile (Float)", cap, 4),
            ("SP d (Float)", cap, 4), ("SP l1 (Float)", cap, 4),
            ("SP u / t (Float)", cap, 4),
            ("reference ring (Float)", F.K, 4),
            ("sort buffer (Float)", F.K, 4),
            ("pending raw beats (Float)", F.LOOK + 1, 4)]
    out("## 4. Memory (raw IEEE payload; Monkey C object/array headers "
        "not included, verificar en simulador)")
    tot = 0
    tab = []
    for name, n, b in rows:
        tab.append([name, n, n * b])
        tot += n * b
    tab.append(["total", "", tot])
    for line in fmt_table(["array", "elements", "bytes"], tab):
        out(line)
    out("")


def main():
    out = Out("f32")
    numerics(out)
    streaming(out)
    opcounts(out)
    memory(out)
    out.save()


if __name__ == "__main__":
    main()
