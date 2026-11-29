"""Transitional marker: flag (do not hide) alpha1 while the 120 s window
contains a sharp heart-rate change.

Ground truth per window: the same noise/RSA realisation is generated twice,
once with the HR profile under test and once with a constant HR (paired
seeds). dev = alpha1_SP(profile) - alpha1_SP(steady). A window is
"affected" when |dev| > 0.10.

Targets stated before looking at any result:
  - sensitivity: flag >= 90 % of affected windows (any profile);
  - false flags: flag <= 5 % of steady / slow-ramp / drift windows.
The rule and threshold are chosen on the development seeds only; the
held-out seeds are evaluated once with the frozen rule.

Writes results/transitional.txt.
"""
import math

import numpy as np

from common import Out, fmt_table, pmap
import dfa_ref as D
import gen as G

KINDS = ("steady", "slow_ramp", "drift", "sprint", "intervals", "hill")
QUIET = ("steady", "slow_ramp", "drift")
N_PER_KIND = 500
DEV_SEED0 = 1_100_000
HELD_SEED0 = 1_300_000
TARGET_SENS = 90.0
TARGET_FF = 5.0
AFFECTED = 0.10
BLOCKS_MS = (10000.0, 15000.0, 20000.0)
ABS_GRID = tuple(range(4, 41, 2))
REL_GRID = tuple(x / 100.0 for x in range(2, 31))


def profile(kind, rng):
    """Random HR offset function (bpm) for one window."""
    if kind == "steady":
        return lambda t: np.zeros_like(t)
    if kind == "slow_ramp":
        s = rng.uniform(0.02, 0.12)                 # bpm/s
        return lambda t: s * t
    if kind == "drift":
        a, p = rng.uniform(1, 4), rng.uniform(60, 180)
        return lambda t: 0.02 * t + a * np.sin(2 * np.pi * t / p)
    if kind == "sprint":
        amp, t0 = rng.uniform(10, 50), rng.uniform(0, 300)
        dur, ton, toff = (rng.uniform(10, 40), rng.uniform(5, 12),
                          rng.uniform(20, 45))

        def f(t):
            out = np.zeros_like(t)
            on = (t >= t0) & (t < t0 + dur)
            out[on] = amp * (1 - np.exp(-(t[on] - t0) / ton))
            pk = amp * (1 - math.exp(-dur / ton))
            post = t >= t0 + dur
            out[post] = pk * np.exp(-(t[post] - t0 - dur) / toff)
            return out
        return f
    if kind == "intervals":
        amp, on_s, off_s, tau = (rng.uniform(15, 40), rng.uniform(20, 60),
                                 rng.uniform(20, 90), rng.uniform(8, 15))
        per = on_s + off_s

        def f(t):
            ph = np.mod(t, per)
            out = np.empty_like(t)
            on = ph < on_s
            out[on] = amp * (1 - np.exp(-ph[on] / tau))
            pk = amp * (1 - math.exp(-on_s / tau))
            out[~on] = pk * np.exp(-(ph[~on] - on_s) / tau)
            return out
        return f
    if kind == "hill":
        amp, t0, per = (rng.uniform(8, 30), rng.uniform(0, 250),
                        rng.uniform(60, 240))

        def f(t):
            out = np.zeros_like(t)
            m = (t >= t0) & (t <= t0 + per)
            out[m] = amp * 0.5 * (1 - np.cos(2 * np.pi * (t[m] - t0) / per))
            return out
        return f
    raise ValueError(kind)


def block_metrics(x, block_ms):
    """Block mean HR over the window x (oldest first), float64 version of
    SPEC.md section 5.1: returns (max-min bpm, (max-min)/mean)."""
    hi, lo = -1.0, 1e9
    acc, cnt, tot_t, tot_n = 0.0, 0, 0.0, 0
    for v in x:
        acc += v
        cnt += 1
        if acc >= block_ms:
            hr = 60000.0 * cnt / acc
            hi, lo = max(hi, hr), min(lo, hr)
            tot_t += acc
            tot_n += cnt
            acc, cnt = 0.0, 0
    if acc >= 0.5 * block_ms:
        hr = 60000.0 * cnt / acc
        hi, lo = max(hi, hr), min(lo, hr)
    if hi < 0:
        return 0.0, 0.0
    tot_t += acc
    tot_n += cnt
    mean = 60000.0 * tot_n / tot_t
    return hi - lo, (hi - lo) / mean


def win(x):
    cs = np.cumsum(np.asarray(x, float)[::-1])
    n = int(np.searchsorted(cs, D.Gate.W_MS, side="right"))
    return np.asarray(x, float)[len(x) - n:]


def trial(args):
    seed, kind, rate = args
    rp = np.random.default_rng(seed)
    hr0 = rp.uniform(100, 180)
    a = rp.uniform(0.4, 1.1)
    sd = rp.uniform(0.008, 0.04)
    rsa = rp.uniform(0.0, 0.015) * 60000.0 / hr0
    resp = rp.uniform(0.3, 0.8)
    dur = rp.uniform(125, 360)
    f = profile(kind, rp)
    s2 = int(rp.integers(1 << 30))
    # beat-aligned pairing: both series share the noise sequence by beat
    # index; the steady window uses exactly the beat indices of the
    # profile window, so dev measures the effect of the HR change only.
    fx = G.make_rr(np.random.default_rng(s2), dur, hr0, a, sd, f, rsa,
                   resp, full=True)
    fs = G.make_rr(np.random.default_rng(s2), dur, hr0, a, sd, "steady",
                   rsa, resp, full=True)
    lx = int(np.searchsorted(np.cumsum(fx), dur * 1000.0)) + 1
    rr_x = fx[:lx]
    nx = len(win(rr_x))
    ax = D.dfa_alpha1(rr_x[lx - nx:], sp_lambda=500)
    as_ = D.dfa_alpha1(fs[lx - nx:lx], sp_lambda=500)
    raw = rr_x
    if rate:
        raw, _, _ = G.inject(rp, rr_x, rate, G.MIX_HELD)
    vals, _, _ = D.correct_series(raw)
    w = win(vals)
    met = {b: block_metrics(w, b) for b in BLOCKS_MS}
    ad = D.dfa_alpha1(w, sp_lambda=500)
    return dict(kind=kind, dev=ax - as_, dev_d=ad - as_, met=met)


def run_set(seed0, rate=0):
    jobs = [(seed0 + 1000 * k + i, kind, rate)
            for k, kind in enumerate(KINDS) for i in range(N_PER_KIND)]
    return pmap(trial, jobs)


def score(res, block, metric, thr):
    idx = 0 if metric == "abs" else 1
    flag = [r["met"][block][idx] >= thr for r in res]
    pos = [f for f, r in zip(flag, res) if abs(r["dev"]) > AFFECTED]
    quiet = [f for f, r in zip(flag, res) if r["kind"] in QUIET]
    sens = 100.0 * sum(pos) / max(1, len(pos))
    ff = 100.0 * sum(quiet) / max(1, len(quiet))
    return sens, ff, len(pos), flag


def describe(out, res, label):
    out(f"### {label}: affected windows (|alpha_profile - alpha_steady| > "
        f"{AFFECTED}) per profile")
    tab = []
    for kind in KINDS:
        sel = [r for r in res if r["kind"] == kind]
        d = np.array([r["dev"] for r in sel])
        tab.append([kind, len(sel), f"{100.0 * np.mean(np.abs(d) > AFFECTED):.1f}",
                    f"{d.mean():+.3f}", f"{np.percentile(np.abs(d), 95):.3f}"])
    for line in fmt_table(["profile", "windows", "% affected", "mean dev",
                           "P95 |dev|"], tab):
        out(line)
    out("")


def tune(out, res):
    out("### Development grid (block length x metric x threshold); best "
        "per (block, metric) that meets FF <= 5 %, maximising sensitivity")
    tab = []
    best = None
    for b in BLOCKS_MS:
        for metric, grid in (("abs", ABS_GRID), ("rel", REL_GRID)):
            cand = []
            for thr in grid:
                sens, ff, npos, _ = score(res, b, metric, thr)
                cand.append((thr, sens, ff))
            ok = [c for c in cand if c[2] <= TARGET_FF]
            pick = max(ok, key=lambda c: (c[1], c[0])) if ok else None
            if pick:
                tab.append([f"{b / 1000:.0f} s", metric, pick[0],
                            f"{pick[1]:.1f}", f"{pick[2]:.1f}"])
                key = (pick[1], -b, metric == "abs")
                if best is None or key > best[0]:
                    best = (key, b, metric, pick[0], pick[1], pick[2])
    for line in fmt_table(["block", "metric", "threshold", "sensitivity %",
                           "false flags % (quiet)"], tab):
        out(line)
    out("")
    _, b, metric, thr, sens, ff = best
    out(f"chosen on dev: block {b / 1000:.0f} s, metric {metric}, threshold "
        f"{thr}: sensitivity {sens:.1f} % (target >= {TARGET_SENS}), false "
        f"flags {ff:.1f} % (target <= {TARGET_FF})")
    met = "MET" if sens >= TARGET_SENS and ff <= TARGET_FF else "NOT MET"
    out(f"dev targets: {met}")
    out("")
    out("### Sensitivity / false-flag trade-off of the chosen block and "
        "metric (dev)")
    grid = ABS_GRID if metric == "abs" else REL_GRID
    tab = []
    for t in grid:
        sens, ff, _, _ = score(res, b, metric, t)
        tab.append([t, f"{sens:.1f}", f"{ff:.1f}"])
    for line in fmt_table(["threshold", "sensitivity %", "false flags %"],
                          tab):
        out(line)
    out("")
    return b, metric, thr


def evaluate(out, res, rule, label):
    b, metric, thr = rule
    sens, ff, npos, flag = score(res, b, metric, thr)
    out(f"### {label}: frozen rule (block {b / 1000:.0f} s, {metric} >= "
        f"{thr})")
    sr = [f for f, r in zip(flag, res) if r["kind"] in ("steady",
                                                         "slow_ramp")]
    out(f"affected windows: {npos}; sensitivity {sens:.1f} %; false flags "
        f"on quiet profiles (steady+slow_ramp+drift) {ff:.1f} %; on "
        f"steady+slow_ramp only {100.0 * sum(sr) / len(sr):.1f} %")
    tab = []
    for kind in KINDS + ("all",):
        sel = [(f, r) for f, r in zip(flag, res)
               if kind == "all" or r["kind"] == kind]
        fl = [r["dev"] for f, r in sel if f]
        un = [r["dev"] for f, r in sel if not f]
        tab.append([kind, len(sel),
                    f"{100.0 * len(fl) / len(sel):.1f}",
                    f"{np.mean(fl):+.3f}" if fl else "-",
                    f"{math.sqrt(np.mean(np.square(fl))):.3f}" if fl else "-",
                    f"{np.mean(un):+.3f}" if un else "-",
                    f"{math.sqrt(np.mean(np.square(un))):.3f}" if un else "-",
                    f"{100.0 * np.mean(np.abs(un) > AFFECTED):.1f}"
                    if un else "-"])
    for line in fmt_table(["profile", "windows", "% flagged",
                           "bias flagged", "RMSE flagged", "bias unflagged",
                           "RMSE unflagged", "% unflagged affected"], tab):
        out(line)
    out("")
    return sens, ff


def main():
    out = Out("transitional")
    out("# Transitional marker study")
    out(f"targets (stated before the runs): sensitivity >= {TARGET_SENS} % "
        f"of windows with |dev| > {AFFECTED}; false flags <= {TARGET_FF} % "
        "on steady / slow-ramp / drift windows")
    out("")
    dev = run_set(DEV_SEED0)
    describe(out, dev, "DEV")
    rule = tune(out, dev)
    frozen = (D.Gate.TRANS_BLOCK_MS, "rel", D.Gate.TRANS_REL)
    out(f"frozen in dfa_ref.Gate: TRANS_BLOCK_MS={D.Gate.TRANS_BLOCK_MS}, "
        f"TRANS_REL={D.Gate.TRANS_REL}")
    if tuple(rule) != frozen:
        out(f"NOTE: dev choice {rule} differs from the frozen constants")
    out("")
    evaluate(out, dev, frozen, "DEV (frozen rule, per profile)")
    held = run_set(HELD_SEED0)
    describe(out, held, "HELD-OUT")
    evaluate(out, held, frozen, "HELD-OUT (0 % artifacts)")
    held2 = run_set(HELD_SEED0 + 500_000, rate=2)
    evaluate(out, held2, frozen, "HELD-OUT with 2 % artifacts (marker on "
             "the corrected stream)")
    out.save()


if __name__ == "__main__":
    main()
