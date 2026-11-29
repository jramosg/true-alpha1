"""Task 3: artifact model + correction study.

Development set (split='dev', seeds 200000+) is used for tuning the causal
detector and for choosing the gate; the held-out set (split='held', seeds
900000+, different parameter ranges and artifact mix) is only evaluated
once with the frozen constants.

Writes results/artifacts.txt and results/artifacts_tuning.json.
"""
import itertools
import json
import math
import os

import numpy as np

from common import RESULTS, Out, fmt_table, pmap
import dfa_ref as D
import gen as G

RATES = (0, 1, 2, 3, 5, 8, 10)
W_MS = 120000.0
SP = 500.0
STRATS = ("a_none", "b_delete", "b_delete_oracle", "c_interp",
          "c_interp_oracle", "d_causal", "d_causal_noSP", "e_offline_LT")

# Fixed by an exploratory dev-set sweep (REPORT.md section 5.2).
BASE = dict(K=11, TAU_PREV=0.08, TAU_WIDE=0.30, KMAX=5)
# Frozen after the development-set tuning (see tune()); the held-out run
# uses exactly these values.
FROZEN = dict(BASE, LOOK=5, TAU_MATCH_MIN=0.04, TAU_MIN=0.15, MAD_K=3.0)


def win(x):
    """Newest beats whose cumulative sum is <= W_MS."""
    x = np.asarray(x, float)
    cs = np.cumsum(x[::-1])
    n = int(np.searchsorted(cs, W_MS, side="right"))
    return len(x) - n, x[len(x) - n:]


def alpha(x, sp=SP):
    if len(x) < 32:
        return float("nan")
    return D.dfa_alpha1(x, sp_lambda=sp)


def run_flags(fl):
    best = run = 0
    for v in fl:
        run = run + 1 if v else 0
        best = max(best, run)
    return best


def trial(args):
    seed, split, rate, pk, full = args
    rng = np.random.default_rng(seed)
    sc = G.scenario(rng, split)
    rr = G.make_rr(rng, 182, sc["hr"], sc["alpha"], sc["sd_frac"],
                   sc["kind"], sc["rsa"], sc["resp"])
    raw, truth, _ = G.inject(rng, rr, rate, sc["mix"], sc["prem"],
                             sc["burst"])
    p = D.Params(**pk)
    vals, flags, rflags = D.correct_series(raw, p)
    r = {"design": sc["alpha"], "kind": sc["kind"], "hr": sc["hr"]}
    r["clean"] = alpha(win(rr)[1])
    i0, xd = win(vals)
    fw = flags[i0:] != 0
    r["art_pct"] = 100.0 * fw.mean() if len(fw) else 100.0
    r["run"] = run_flags(fw)
    r["n"] = len(xd)
    r["d_causal"] = alpha(xd)
    m = np.arange(len(truth)) >= 10
    t = truth[m] == 1
    f = rflags[m] != 0
    r["tp"], r["fn"] = int((t & f).sum()), int((t & ~f).sum())
    r["fp"], r["tn"] = int((~t & f).sum()), int((~t & ~f).sum())
    if full:
        r["d_causal_noSP"] = alpha(xd, sp=None)
        r["a_none"] = alpha(win(raw)[1])
        r["b_delete"] = alpha(win(D.delete_flagged(raw, rflags))[1])
        r["b_delete_oracle"] = alpha(win(D.delete_flagged(raw, truth))[1])
        r["c_interp"] = alpha(win(D.interp_flagged(raw, rflags))[1])
        r["c_interp_oracle"] = alpha(win(D.interp_flagged(raw, truth))[1])
        r["e_offline_LT"] = alpha(win(D.lt_correct(raw)[0])[1])
        r["clean_noSP"] = alpha(win(rr)[1], sp=None)
    return r


def err_stats(rs, key, ref="clean"):
    e = np.array([r[key] - r[ref] for r in rs
                  if math.isfinite(r[key]) and math.isfinite(r[ref])])
    if len(e) == 0:
        return float("nan"), float("nan"), 0
    return float(e.mean()), float(math.sqrt((e * e).mean())), len(e)


# ------------------------------------------------------------- tuning (dev)
TUNE_RATES = (0, 1, 3, 5, 8, 10)
TUNE_N = 70


def tune(out):
    grid = list(itertools.product((2, 5, 7), (0.02, 0.03, 0.04, 0.06),
                                  (0.10, 0.12, 0.15), (3.0, 4.0, 5.0)))
    jobs = []
    for gi, (look, tmm, tm, mk) in enumerate(grid):
        pk = dict(BASE, LOOK=look, TAU_MATCH_MIN=tmm, TAU_MIN=tm, MAD_K=mk)
        for rate in TUNE_RATES:
            for k in range(TUNE_N):
                # same seeds for every grid point (paired comparison)
                jobs.append((200000 + 1000 * rate + k, "dev", rate, pk,
                             False))
    res = pmap(trial, jobs)
    per = len(TUNE_RATES) * TUNE_N
    rows = []
    for gi, (look, tmm, tm, mk) in enumerate(grid):
        rs = res[gi * per:(gi + 1) * per]
        by = {}
        for j, r in enumerate(rs):
            by.setdefault(TUNE_RATES[j // TUNE_N], []).append(r)
        rmse = [err_stats(by[rt], "d_causal")[1] for rt in TUNE_RATES]
        fp = sum(r["fp"] for r in by[0])
        tn = sum(r["tn"] for r in by[0])
        rows.append((float(np.mean(rmse)), look, tmm, tm, mk, rmse,
                     1000.0 * fp / max(1, fp + tn)))
    rows.sort(key=lambda z: z[0])
    out("### Development-set tuning of the causal detector "
        f"({len(grid)} configs x {len(TUNE_RATES)} rates x {TUNE_N} "
        "windows, paired seeds; objective = mean RMSE(alpha_d - "
        "alpha_clean) over rates)")
    tab = []
    for z in rows[:10] + rows[-3:]:
        tab.append([z[1], z[2], z[3], z[4], f"{z[0]:.4f}"] +
                   [f"{v:.3f}" for v in z[5]] + [f"{z[6]:.2f}"])
    for line in fmt_table(["LOOK", "TAU_MATCH_MIN", "TAU_MIN", "MAD_K",
                           "mean RMSE"] +
                          [f"RMSE {r}%" for r in TUNE_RATES] +
                          ["FA/1000 clean"], tab):
        out(line)
    best = rows[0]
    out(f"best: LOOK={best[1]} TAU_MATCH_MIN={best[2]} TAU_MIN={best[3]} "
        f"MAD_K={best[4]} (fixed: {BASE})")
    os.makedirs(RESULTS, exist_ok=True)
    with open(os.path.join(RESULTS, "artifacts_tuning.json"), "w") as f:
        json.dump([dict(LOOK=z[1], TAU_MATCH_MIN=z[2], TAU_MIN=z[3],
                        MAD_K=z[4], mean_rmse=z[0], rmse_by_rate=z[5],
                        fa_per_1000_clean=z[6]) for z in rows], f, indent=1)
    out("")
    return dict(BASE, LOOK=best[1], TAU_MATCH_MIN=best[2], TAU_MIN=best[3],
                MAD_K=best[4])


# ----------------------------------------------------------- gate (dev)
GATE_RMSE_MAX = 0.03   # pre-registered: artifact-induced RMSE allowed
GATE_BIAS_MAX = 0.02   # pre-registered: artifact-induced |bias| allowed
ART_BINS = (0, 1, 2, 3, 4, 5, 6, 8, 10, 15, 100)


def gate_study(out, pk, split, seed0, n_per_rate, label):
    jobs = [(seed0 + 1000 * rate + k, split, rate, pk, False)
            for rate in (0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15)
            for k in range(n_per_rate)]
    res = pmap(trial, jobs)
    out(f"### Error of the causal pipeline vs MEASURED artifact % in the "
        f"window ({label})")
    tab = []
    cum = []
    for lo, hi in zip(ART_BINS[:-1], ART_BINS[1:]):
        sel = [r for r in res if lo <= r["art_pct"] < hi]
        b, rm, n = err_stats(sel, "d_causal")
        tab.append([f"[{lo},{hi})", n, f"{b:+.4f}", f"{rm:.4f}"])
        cum.append((hi, b, rm, n))
    for line in fmt_table(["measured art %", "windows", "bias", "RMSE"],
                          tab):
        out(line)
    out("")
    out("### Error vs longest run of consecutive flagged beats "
        f"({label}, windows with art % < 5)")
    tab = []
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 7), (7, 10),
                   (10, 1000)):
        sel = [r for r in res if lo <= r["run"] < hi and r["art_pct"] < 5]
        b, rm, n = err_stats(sel, "d_causal")
        tab.append([f"[{lo},{hi})", n, f"{b:+.4f}", f"{rm:.4f}"])
    for line in fmt_table(["max run", "windows", "bias", "RMSE"], tab):
        out(line)
    out("")
    return res


RUN_BINS = (0, 1, 2, 3, 4, 5, 7, 10, 1000)


def choose_gate(out, res):
    """ART: largest bin edge T such that every measured-art% bin below T
    meets the pre-registered limits. RUN: among windows with art% < T,
    largest run edge R such that every run bin below R meets the limits;
    the gate shows alpha1 only if run <= R - 1."""
    best = 0
    for lo, hi in zip(ART_BINS[:-1], ART_BINS[1:]):
        sel = [r for r in res if lo <= r["art_pct"] < hi]
        b, rm, n = err_stats(sel, "d_causal")
        if n < 30 or rm > GATE_RMSE_MAX or abs(b) > GATE_BIAS_MAX:
            break
        best = hi
    out(f"gate rule chosen on dev: show alpha1 only if measured artifact "
        f"% < {best} (pre-registered limits: RMSE <= {GATE_RMSE_MAX}, "
        f"|bias| <= {GATE_BIAS_MAX} per bin, >= 30 windows per bin)")
    ok = [r for r in res if r["art_pct"] < best]
    tab = []
    run_best = None
    for lo, hi in zip(RUN_BINS[:-1], RUN_BINS[1:]):
        sel = [r for r in ok if lo <= r["run"] < hi]
        b, rm, n = err_stats(sel, "d_causal")
        tab.append([f"[{lo},{hi})", n, f"{b:+.4f}", f"{rm:.4f}"])
        if run_best is None and n >= 30 and (rm > GATE_RMSE_MAX or
                                             abs(b) > GATE_BIAS_MAX):
            run_best = lo - 1
    out(f"### Error vs max run of flagged beats, windows with art % < "
        f"{best} (dev)")
    for line in fmt_table(["max run", "windows", "bias", "RMSE"], tab):
        out(line)
    if run_best is None:
        run_best = RUN_BINS[-2] - 1
    out(f"run rule chosen on dev: show alpha1 only if the longest run of "
        f"flagged beats <= {run_best} (bins with < 30 windows not used)")
    out("")
    return best, run_best


# ---------------------------------------------------------- held-out eval
HELD_N = 400


def heldout(out, pk, gate_pct):
    jobs = [(900000 + 1000 * rate + k, "held", rate, pk, True)
            for rate in RATES for k in range(HELD_N)]
    res = pmap(trial, jobs)
    out(f"### HELD-OUT: alpha1 error vs clean window, {HELD_N} windows "
        "per rate (bias / RMSE)")
    tab = []
    for rate in RATES:
        sel = res[RATES.index(rate) * HELD_N:(RATES.index(rate) + 1) *
                  HELD_N]
        row = [f"{rate}%"]
        for s in STRATS:
            ref = "clean_noSP" if s == "d_causal_noSP" else "clean"
            b, rm, n = err_stats(sel, s, ref)
            row.append(f"{b:+.3f} / {rm:.3f}")
        tab.append(row)
    for line in fmt_table(["rate"] + list(STRATS), tab):
        out(line)
    out("")
    out("### HELD-OUT: alpha1 error vs DESIGN alpha (generator truth; "
        "includes window SD, RSA and trend effects) (bias / RMSE)")
    tab = []
    for rate in RATES:
        sel = res[RATES.index(rate) * HELD_N:(RATES.index(rate) + 1) *
                  HELD_N]
        row = [f"{rate}%"]
        for s in ("clean", "clean_noSP", "d_causal", "d_causal_noSP",
                  "e_offline_LT", "a_none"):
            b, rm, n = err_stats(sel, s, "design")
            row.append(f"{b:+.3f} / {rm:.3f}")
        tab.append(row)
    for line in fmt_table(["rate", "clean (SP)", "clean noSP", "d_causal",
                           "d_causal_noSP", "e_offline_LT", "a_none"], tab):
        out(line)
    out("")
    out("### HELD-OUT: causal detector, per raw beat (beats >= 10)")
    tab = []
    for rate in RATES:
        sel = res[RATES.index(rate) * HELD_N:(RATES.index(rate) + 1) *
                  HELD_N]
        tp = sum(r["tp"] for r in sel)
        fn = sum(r["fn"] for r in sel)
        fp = sum(r["fp"] for r in sel)
        tn = sum(r["tn"] for r in sel)
        sens = 100.0 * tp / max(1, tp + fn)
        spec = 100.0 * tn / max(1, tn + fp)
        fa = 1000.0 * fp / max(1, fp + tn)
        art = np.mean([r["art_pct"] for r in sel])
        tab.append([f"{rate}%", tp + fn, f"{sens:.1f}" if tp + fn else "-",
                    f"{spec:.2f}", f"{fa:.2f}", f"{art:.2f}"])
    for line in fmt_table(["rate", "artifact beats", "sensitivity %",
                           "specificity %", "false alarms / 1000 clean",
                           "mean measured art %"], tab):
        out(line)
    out("")
    out(f"### HELD-OUT: gate (measured art % < {gate_pct} and run <= "
        f"{D.Gate.RUN_MAX}) applied to d_causal")
    tab = []
    for rate in RATES:
        sel = res[RATES.index(rate) * HELD_N:(RATES.index(rate) + 1) *
                  HELD_N]
        shown = [r for r in sel if r["art_pct"] < gate_pct
                 and r["run"] <= D.Gate.RUN_MAX and r["n"] >= D.Gate.N_MIN]
        b, rm, n = err_stats(shown, "d_causal")
        b2, rm2, _ = err_stats(shown, "d_causal", "design")
        e = np.array([abs(r["d_causal"] - r["clean"]) for r in shown])
        e = e[np.isfinite(e)]
        big = [r for r in shown if abs(r["d_causal"] - r["clean"]) > 0.1]
        und = sum(1 for r in big if r["fn"] > 0)
        tab.append([f"{rate}%", f"{100.0 * len(shown) / len(sel):.1f}",
                    f"{b:+.3f}", f"{rm:.3f}",
                    f"{np.percentile(e, 50):.3f}" if len(e) else "-",
                    f"{np.percentile(e, 95):.3f}" if len(e) else "-",
                    f"{len(big)} ({und})", f"{b2:+.3f}", f"{rm2:.3f}"])
    for line in fmt_table(["rate", "% windows shown", "bias vs clean",
                           "RMSE vs clean", "median |err|", "P95 |err|",
                           "|err|>0.1 (with missed artifacts)",
                           "bias vs design", "RMSE vs design"], tab):
        out(line)
    out("")
    out("### HELD-OUT: d_causal error by HR-trend kind (all rates pooled)")
    tab = []
    for kind in ("steady", "drift", "ramp", "sprint", "intervals"):
        sel = [r for r in res if r["kind"] == kind]
        b, rm, n = err_stats(sel, "d_causal")
        b2, rm2, _ = err_stats(sel, "clean", "design")
        fp = sum(r["fp"] for r in sel)
        tn = sum(r["tn"] for r in sel)
        tab.append([kind, n, f"{b:+.3f}", f"{rm:.3f}",
                    f"{1000.0 * fp / max(1, fp + tn):.2f}",
                    f"{b2:+.3f}", f"{rm2:.3f}"])
    for line in fmt_table(["kind", "windows", "bias d vs clean",
                           "RMSE d vs clean", "FA / 1000",
                           "bias clean vs design", "RMSE clean vs design"],
                          tab):
        out(line)
    out("")
    return res


# -------------------------------------------------------- collapse demo
def _collapse(args):
    seed, typ, rate, a = args
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, 182, 160.0, a, 0.02, "steady")
    raw, truth, _ = G.inject(rng, rr, rate, {typ: 1.0})
    vals, _, _ = D.correct_series(raw, D.Params(**FROZEN))
    return (alpha(win(rr)[1]), alpha(win(raw)[1]), alpha(win(vals)[1]))


def collapse(out):
    out("### Why uncorrected alpha1 collapses (HR 160, sd 2 % of RR, "
        "steady, 100 windows per cell): mean alpha1 clean -> raw "
        "(no correction) -> causal corrected")
    tab = []
    for a in (0.75, 1.0):
        for typ in ("missed", "extra", "ectopic", "burst", "mixed"):
            row = [a, typ]
            for rate in (1, 2, 3, 5):
                jobs = [(300000 + 7919 * k + rate,
                         typ if typ != "mixed" else "mixed", rate, a)
                        for k in range(100)]
                if typ == "mixed":
                    res = pmap(_collapse_mixed, jobs)
                else:
                    res = pmap(_collapse, jobs)
                c = np.nanmean([z[0] for z in res])
                rw = np.nanmean([z[1] for z in res])
                dd = np.nanmean([z[2] for z in res])
                row.append(f"{c:.2f}->{rw:.2f}->{dd:.2f}")
            tab.append(row)
    for line in fmt_table(["alpha", "type", "1%", "2%", "3%", "5%"], tab):
        out(line)
    out("")


def _collapse_mixed(args):
    seed, _, rate, a = args
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, 182, 160.0, a, 0.02, "steady")
    raw, truth, _ = G.inject(rng, rr, rate, G.MIX_DEV)
    vals, _, _ = D.correct_series(raw, D.Params(**FROZEN))
    return (alpha(win(rr)[1]), alpha(win(raw)[1]), alpha(win(vals)[1]))


# ------------------------------------------------ fast HR changes (held)
def _hrchange(args):
    seed, kind, hr, rate = args
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, 182, hr, rng.uniform(0.4, 1.1),
                   rng.uniform(0.005, 0.04), kind,
                   rng.uniform(0, 0.015) * 60000.0 / hr,
                   rng.uniform(0.3, 0.8))
    raw, truth, _ = G.inject(rng, rr, rate, G.MIX_HELD)
    vals, flags, rflags = D.correct_series(raw, D.Params(**FROZEN))
    m = np.arange(len(truth)) >= 10
    t = truth[m] == 1
    f = rflags[m] != 0
    i0, xd = win(vals)
    return dict(tp=int((t & f).sum()), fn=int((t & ~f).sum()),
                fp=int((~t & f).sum()), tn=int((~t & ~f).sum()),
                err=alpha(xd) - alpha(win(rr)[1]),
                art=100.0 * float((flags[i0:] != 0).mean()))


def hr_changes(out):
    out("### Detector at exercise HR and across fast HR changes "
        "(held-out mix, 150 windows per cell)")
    tab = []
    for kind in ("steady", "ramp", "sprint", "intervals"):
        for hr in (100, 140, 170, 190):
            for rate in (0, 3):
                jobs = [(400000 + 100000 * rate + 1000 * hr + k, kind,
                         float(hr), rate) for k in range(150)]
                res = pmap(_hrchange, jobs)
                tp = sum(r["tp"] for r in res)
                fn = sum(r["fn"] for r in res)
                fp = sum(r["fp"] for r in res)
                tn = sum(r["tn"] for r in res)
                e = np.array([r["err"] for r in res])
                e = e[np.isfinite(e)]
                tab.append([kind, hr, f"{rate}%",
                            f"{100.0 * tp / max(1, tp + fn):.1f}"
                            if rate else "-",
                            f"{1000.0 * fp / max(1, fp + tn):.2f}",
                            f"{np.mean([r['art'] for r in res]):.2f}",
                            f"{e.mean():+.3f}",
                            f"{math.sqrt((e * e).mean()):.3f}"])
    for line in fmt_table(["kind", "HR0", "rate", "sensitivity %",
                           "FA / 1000 clean", "measured art %",
                           "bias vs clean", "RMSE vs clean"], tab):
        out(line)
    out("")


# ------------------------------------------------------- real RR texture
def real_texture(out):
    import realrr
    series = realrr.load()
    if not series:
        out("### Real RR texture: FIT files not found, skipped")
        return
    out("### Real RR texture (author's resting strap recordings, accepted "
        "beats only; whole series as window; 200 artifact placements per "
        "file and rate, dev mix)")
    for name, rr in series:
        out(f"- {name}: {len(rr)} beats, mean RR {rr.mean():.0f} ms, SD "
            f"{rr.std():.0f} ms, alpha1 (SP) {alpha(rr):.3f}, detector "
            f"flags on the clean series: "
            f"{int((D.correct_series(rr, D.Params(**FROZEN))[2] != 0).sum())}")
    tab = []
    rng = np.random.default_rng(555)
    for rate in (0, 1, 2, 3, 5, 8, 10):
        errs = {k: [] for k in ("a_none", "d_causal", "e_offline_LT",
                                "c_interp")}
        for name, rr in series:
            a0 = alpha(rr)
            for _ in range(200):
                raw, truth, _ = G.inject(rng, rr, rate, G.MIX_DEV,
                                         start_beat=5)
                vals, fl, rf = D.correct_series(raw, D.Params(**FROZEN))
                errs["a_none"].append(alpha(raw) - a0)
                errs["d_causal"].append(alpha(vals) - a0)
                errs["e_offline_LT"].append(alpha(D.lt_correct(raw)[0]) - a0)
                errs["c_interp"].append(alpha(D.interp_flagged(raw, rf))
                                        - a0)
        row = [f"{rate}%"]
        for k in ("a_none", "c_interp", "d_causal", "e_offline_LT"):
            e = np.array(errs[k])
            e = e[np.isfinite(e)]
            row.append(f"{e.mean():+.3f} / {math.sqrt((e * e).mean()):.3f}")
        tab.append(row)
    for line in fmt_table(["rate", "a_none", "c_interp", "d_causal",
                           "e_offline_LT"], tab):
        out(line)
    out("")


def main(do_tune=True):
    out = Out("artifacts")
    out("# Artifact study")
    out("")
    if do_tune:
        best = tune(out)
        if best != FROZEN:
            out(f"NOTE: best dev config {best} differs from FROZEN "
                f"{FROZEN}; update FROZEN and dfa_ref.Params before the "
                "held-out run.")
    res = gate_study(out, FROZEN, "dev", 600000, 100, "dev set")
    g, rmax = choose_gate(out, res)
    if g != D.Gate.ART_MAX_PCT or rmax != D.Gate.RUN_MAX:
        out(f"NOTE: chosen gate ({g}, {rmax}) differs from dfa_ref.Gate "
            f"({D.Gate.ART_MAX_PCT}, {D.Gate.RUN_MAX})")
    heldout(out, FROZEN, D.Gate.ART_MAX_PCT)
    gate_study(out, FROZEN, "held", 950000, 60, "held-out set, check only")
    collapse(out)
    hr_changes(out)
    real_texture(out)
    out.save()


if __name__ == "__main__":
    main()
