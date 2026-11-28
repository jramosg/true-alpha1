"""Tasks 1-2: estimator cross-checks, generator calibration, window study,
smoothness-priors and box-placement effects.

Writes results/estimator.txt.
"""
import itertools
import math

import numpy as np

from common import Out, fmt_table, pmap
import dfa_ref as D
import gen as G

WINDOWS = (90, 120, 150, 180, 240)
HRS = (60, 100, 130, 160, 190)
ALPHAS = (0.4, 0.5, 0.75, 1.0, 1.1)
KINDS = ("steady", "ramp", "sprint", "intervals")
REPS = 150


def crosscheck(out):
    out("## 1. Cross-check of the reference estimator")
    rng = np.random.default_rng(101)
    worst = 0.0
    for _ in range(40):
        n = int(rng.integers(64, 500))
        x = 400 + 20 * G.powerlaw_noise(rng, n, rng.uniform(-0.6, 1.4))
        worst = max(worst, abs(D.dfa_alpha1(x) - D.dfa_naive(x)))
    out(f"vectorised vs naive (np.polyfit per box, log10), 40 random series "
        f"N=64..499: max |diff alpha1| = {worst:.2e}")
    # hand-computed case: x = +1,-1,... -> profile 1,0,1,0 ; box n=4:
    # d = [.5,-.5,.5,-.5], sxy = -1, sxx = 5, syy = 1 -> res = 0.8,
    # F^2(4) = 0.8/4 = 0.2
    x = np.array([1.0, -1.0] * 32)
    f2 = D.dfa_f2(x)
    out(f"alternating +-1 (N=64): F^2(4) = {f2[0]:.12f} (hand: 0.2)")
    # odd n: n=5 boxes alternate [1,0,1,0,1] and [0,1,0,1,0]; for both
    # d = +-(.4,-.6,.4,-.6,.4), sxy = 0, syy = 1.2 -> F^2(5) = 1.2/5 = 0.24
    out(f"alternating +-1 (N=64): F^2(5) = {f2[1]:.12f} (hand: 0.24)")
    c = D.dfa_alpha1(np.full(200, 500.0))
    out(f"constant series: alpha1 = {c} (F(n) = 0 -> undefined, gate "
        f"must return '--')")
    lin = D.dfa_alpha1(np.linspace(400, 500, 300))
    out(f"linear RR ramp 400->500 ms (no noise): alpha1 = {lin:.4f} "
        f"(profile is quadratic; DFA-1 leaves a parabolic residual, "
        f"F(n) ~ n^2 -> alpha 2)")
    z = np.random.default_rng(5).normal(size=150)
    e = np.max(np.abs(D.sp_detrend(z) - D.sp_detrend_dense(z)))
    out(f"smoothness priors banded vs dense solver (N=150): max diff "
        f"{e:.2e}")
    out("")


def mapping(out):
    out("## 2. Generator calibration (asymptotic alpha1, n=4..16, 2^16 "
        "beats x 4)")
    b, a = G.calibrate()
    rows = [(f"{bb:+.1f}", f"{(bb + 1) / 2:.3f}", f"{aa:.3f}")
            for bb, aa in zip(b, a)]
    for line in fmt_table(["beta (1/f^beta)", "(beta+1)/2", "alpha1 4..16"],
                          rows):
        out(line)
    out("")
    out("fGn (Davies-Harte), H -> alpha1 (2^15 beats x 4):")
    rng = np.random.default_rng(7)
    rows = []
    for H in (0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 0.95):
        v = [D.dfa_alpha1(G.fgn(rng, 2 ** 15, H)) for _ in range(4)]
        rows.append((f"{H:.2f}", f"{np.mean(v):.3f}", f"{np.std(v):.3f}"))
    for line in fmt_table(["H", "alpha1 mean", "sd"], rows):
        out(line)
    out("")


def _cell(args):
    W, hr, a, kind, seed = args
    rng = np.random.default_rng(seed)
    res = {k: [] for k in ("plain", "both", "sp", "sp_both")}
    ns = []
    for _ in range(REPS):
        rr = G.make_rr(rng, W + 5, hr, a, 0.02, kind)
        # window: newest beats with sum <= W
        cs = np.cumsum(rr[::-1])
        n = int(np.searchsorted(cs, W * 1000.0, side="right"))
        x = rr[len(rr) - n:]
        ns.append(n)
        res["plain"].append(D.dfa_alpha1(x))
        res["both"].append(D.dfa_alpha1(x, both_ends=True))
        res["sp"].append(D.dfa_alpha1(x, sp_lambda=500))
        res["sp_both"].append(D.dfa_alpha1(x, both_ends=True, sp_lambda=500))
    return (W, hr, a, kind, int(np.mean(ns)),
            {k: (float(np.mean(v)) - a, float(np.std(v)))
             for k, v in res.items()})


def window_study(out):
    out("## 3. Window length study (truth = calibrated asymptotic alpha1; "
        f"sd_frac 0.02, no RSA, {REPS} reps per cell)")
    cells = list(itertools.product(WINDOWS, HRS, ALPHAS, KINDS))
    args = [c + (1000 + i,) for i, c in enumerate(cells)]
    res = pmap(_cell, args)
    out("### 3a. bias / SD by window and HR (mean over alphas), steady")
    rows = []
    for W in WINDOWS:
        for hr in HRS:
            sel = [r for r in res if r[0] == W and r[1] == hr
                   and r[3] == "steady"]
            n = sel[0][4]
            row = [W, hr, n]
            for k in ("plain", "both", "sp"):
                row.append(f"{np.mean([s[5][k][0] for s in sel]):+.3f}")
                row.append(f"{np.mean([s[5][k][1] for s in sel]):.3f}")
            rows.append(row)
    for line in fmt_table(["W s", "HR", "N", "bias", "SD", "bias both",
                           "SD both", "bias SP", "SD SP"], rows):
        out(line)
    out("")
    out("### 3b. bias / SD by alpha, W=120 s, mean over HR 100..190")
    rows = []
    for kind in KINDS:
        for a in ALPHAS:
            sel = [r for r in res if r[0] == 120 and r[2] == a
                   and r[3] == kind and r[1] >= 100]
            row = [kind, a]
            for k in ("plain", "both", "sp", "sp_both"):
                row.append(f"{np.mean([s[5][k][0] for s in sel]):+.3f}")
                row.append(f"{np.mean([s[5][k][1] for s in sel]):.3f}")
            rows.append(row)
    for line in fmt_table(["trend", "alpha", "bias", "SD", "bias both",
                           "SD both", "bias SP", "SD SP", "bias SP+both",
                           "SD SP+both"], rows):
        out(line)
    out("")
    out("### 3c. SD summary per window (HR 100..190, all alphas, steady)")
    rows = []
    for W in WINDOWS:
        sel = [r for r in res if r[0] == W and r[1] >= 100
               and r[3] == "steady"]
        rows.append([W, f"{np.mean([s[5]['plain'][1] for s in sel]):.3f}",
                     f"{np.max([s[5]['plain'][1] for s in sel]):.3f}",
                     f"{np.mean([abs(s[5]['plain'][0]) for s in sel]):.3f}"])
    for line in fmt_table(["W s", "mean SD", "max SD", "mean |bias|"], rows):
        out(line)
    out("")
    return res


def _sp_pair(seed):
    rng = np.random.default_rng(seed)
    sc = G.scenario(rng, "dev")
    rr = G.make_rr(rng, 125, sc["hr"], sc["alpha"], sc["sd_frac"],
                   sc["kind"], sc["rsa"], sc["resp"])
    cs = np.cumsum(rr[::-1])
    n = int(np.searchsorted(cs, 120000.0, side="right"))
    x = rr[len(rr) - n:]
    return (sc["kind"], D.dfa_alpha1(x), D.dfa_alpha1(x, sp_lambda=500),
            D.dfa_alpha1(x, both_ends=True))


def sp_agreement(out):
    out("## 4. Plain DFA vs Kubios-like smoothness priors (lambda=500) on "
        "realistic dev scenarios (RSA, trends, quantisation), 2000 windows "
        "of 120 s")
    res = pmap(_sp_pair, range(50000, 52000))
    rows = []
    for kind in ("steady", "drift", "ramp", "sprint", "all"):
        sel = [r for r in res if kind == "all" or r[0] == kind]
        d = np.array([r[1] - r[2] for r in sel])
        db = np.array([r[3] - r[1] for r in sel])
        rows.append([kind, len(sel), f"{d.mean():+.4f}", f"{d.std():.4f}",
                     f"{np.percentile(np.abs(d), 95):.4f}",
                     f"{db.mean():+.4f}", f"{db.std():.4f}"])
    for line in fmt_table(["trend", "n", "mean(plain-SP)", "SD",
                           "P95 |diff|", "mean(both-plain)", "SD"], rows):
        out(line)
    out("")


def rsa_effect(out):
    out("## 5. Effect of RSA on alpha1 (long series, HR 150, sd_frac 0.02)")
    rng = np.random.default_rng(77)
    rows = []
    for a in (0.5, 0.75, 1.0):
        for rsa_frac in (0.0, 0.005, 0.01, 0.02):
            for resp in (0.4, 0.7):
                v = []
                for _ in range(4):
                    rr = G.make_rr(rng, 3000, 150, a, 0.02, "steady",
                                   rsa_frac * 400.0, resp)
                    v.append(D.dfa_alpha1(rr))
                rows.append([a, rsa_frac, resp, f"{np.mean(v):.3f}"])
    for line in fmt_table(["alpha noise", "RSA amp / RR", "resp Hz",
                           "alpha1 measured"], rows):
        out(line)
    out("")


def main():
    out = Out("estimator")
    crosscheck(out)
    mapping(out)
    window_study(out)
    sp_agreement(out)
    rsa_effect(out)
    out.save()


if __name__ == "__main__":
    main()
