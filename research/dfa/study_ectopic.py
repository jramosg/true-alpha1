"""Blind spot 1 (REPORT.md section 5.7): mild ectopic beats with 10-15 %
prematurity fall below the tolerance floor TAU_MIN = 0.15, pass with 0 %
measured artifacts and drag alpha1 down.

Candidate (SPEC.md section 4.4.1): compensated short-long pair rule. At the
head beat r0 (reference median m, tolerances from the same MAD as the
normal test), if r0 < (1 - td) m and r1 > (1 + td) m, with
td = tol(m, TAU_DIP), and (r0 + r1) / 2 lies inside the sum-match band
[mlo, mhi], the two beats are replaced by their mean and flagged ECTOPIC.
The general floor TAU_MIN is not touched.

Protocol (the repository's own discipline), two stages:
- Development set: scenario 'dev' (HR 110-185), seeds 1200000+, ectopic
  prematurity U(0.08, 0.16). TAU_DIP is chosen here (tune()).
- False-alarm budget (stated before looking): flags per 1000 CLEAN beats
  may rise by at most +0.5 in absolute terms, and the share of clean
  windows passing the gate may not fall by more than 0.5 percentage
  points. Selection rule on the development set: fewest silent failures
  (gate-passing windows with |err| > 0.1) among the TAU_DIP values that use
  at most half of the budget (margin for the wider SD range of the
  held-out scenario) -> 0.07.
- Stage 1, held-out A: scenario 'held' (HR 100-195, wider SD/RSA,
  intervals), seeds 1400000+, prematurity U(0.10, 0.15). Evaluated once
  with the dev-selected value. Result: the benefit is large but the clean
  budget is EXCEEDED, so the value is not adopted.
- Stage 2, held-out B (fresh seeds 1600000+): the next TAU_DIP of the dev
  grid inside half the budget (0.08) is evaluated once; adopted only if it
  meets the budget and removes at least half of the silent failures.
  Caveat: this fallback rule was fixed AFTER reading held-out A (A is
  therefore used up for selection); B had not been seen when the rule and
  its acceptance criteria were fixed. Result: met, adopted.
- Final checks with the adopted value: the repository's standard held-out
  protocol (MIX_HELD, seeds 900000+) and the fast-HR-change cells.

Writes results/ectopic.txt.
"""
import math
import sys

import numpy as np

import dfa_ref as D
import gen as G
from common import Out, fmt_table, pmap
from study_artifacts import FROZEN, alpha, err_stats, run_flags, win
from study_lowhr import GATE_PCT, GATE_RUN, N_MIN, summarize

FROZEN_ECT = dict(PAIR_ON=True, TAU_DIP=0.08)   # adopted (stage 2)
OFF = dict(PAIR_ON=False)
FA_BUDGET = 0.5           # flags / 1000 clean beats (absolute)
SHOWN_BUDGET = 0.5        # percentage points of clean windows shown

MIXES = {
    "ect": {"ectopic": 1.0},
    "dev": G.MIX_DEV,
    "held": G.MIX_HELD,
}


def trial(args):
    seed, scn, mix, rate, prem, pk = args
    rng = np.random.default_rng(seed)
    sc = G.scenario(rng, scn)
    rr = G.make_rr(rng, 182, sc["hr"], sc["alpha"], sc["sd_frac"],
                   sc["kind"], sc["rsa"], sc["resp"])
    if rate:
        raw, truth, _ = G.inject(rng, rr, rate, MIXES[mix], prem,
                                 sc["burst"])
    else:
        raw, truth = rr, np.zeros(len(rr), int)
    vals, flags, rflags = D.correct_series(raw, D.Params(**pk))
    r = dict(hr=sc["hr"], kind=sc["kind"])
    i0, xd = win(vals)
    fw = flags[i0:] != 0
    r["n"] = len(xd)
    r["art"] = 100.0 * fw.mean() if len(fw) else 100.0
    r["run"] = run_flags(fw)
    r["shown"] = bool(r["n"] >= N_MIN and r["art"] < GATE_PCT
                      and r["run"] <= GATE_RUN)
    r["clean"] = alpha(win(rr)[1])
    r["alpha"] = alpha(xd)
    m = np.arange(len(truth)) >= 10
    t = truth[m] == 1
    f = rflags[m] != 0
    r["tp"], r["fn"] = int((t & f).sum()), int((t & ~f).sum())
    r["fp"], r["tn"] = int((~t & f).sum()), int((~t & ~f).sum())
    return r


def run(scn, mix, rate, prem, pk, n, seed0):
    jobs = [(seed0 + 1000 * rate + k, scn, mix, rate, prem,
             dict(FROZEN, **pk)) for k in range(n)]
    return pmap(trial, jobs)


def line(label, sm):
    return [label, sm["n"], f"{sm['shown']:.1f}", f"{sm['bias']:+.3f}",
            f"{sm['rmse']:.3f}", sm["big"], f"{sm['fa']:.2f}",
            f"{sm['sens']:.1f}" if sm["sens"] == sm["sens"] else "-",
            f"{sm['art']:.2f}"]


HDR = ["", "windows", "% shown", "bias vs clean (shown)",
       "RMSE vs clean (shown)", "|err|>0.1 (shown)", "FA / 1000 clean",
       "sensitivity %", "mean art %"]


def silent(rs):
    """Windows that pass the gate with |err| > 0.1 (undetected failures)."""
    return sum(1 for r in rs if r["shown"] and
               abs(r["alpha"] - r["clean"]) > 0.1)


# ------------------------------------------------------------- tuning (dev)
TUNE_N = 150
GRID = (0.05, 0.06, 0.07, 0.08, 0.09, 0.10)


def tune(out):
    out("### Development-set tuning of TAU_DIP (scenario dev, HR 110-185, "
        f"seeds 1200000+, {TUNE_N} windows per row; ectopic-only "
        "prematurity U(0.08, 0.16) at 1/2/3 %, and clean windows)")
    base = {}
    tab = []
    pick = None
    for td in (None,) + GRID:
        pk = OFF if td is None else dict(PAIR_ON=True, TAU_DIP=td)
        lab = "off" if td is None else f"TAU_DIP={td}"
        ect = []
        for rate in (1, 2, 3):
            ect += run("dev", "ect", rate, (0.08, 0.16), pk, TUNE_N, 1200000)
        cln = run("dev", "dev", 0, (0.15, 0.35), pk, 3 * TUNE_N, 1250000)
        e, c = summarize(ect), summarize(cln)
        if td is None:
            base = dict(fa=c["fa"], shown=c["shown"])
        d_fa = c["fa"] - base["fa"]
        ok = (d_fa <= 0.5 * FA_BUDGET
              and c["shown"] >= base["shown"] - SHOWN_BUDGET)
        tab.append([lab, f"{e['shown']:.1f}", f"{e['rmse']:.3f}", silent(ect),
                    f"{e['sens']:.1f}", f"{e['fa']:.2f}",
                    f"{c['shown']:.1f}", f"{c['fa']:.2f}",
                    "-" if td is None else f"{d_fa:+.2f}",
                    "-" if td is None else ("yes" if ok else "NO")])
        if td is not None and ok:
            # objective: fewest silent failures, then sensitivity
            key = (silent(ect), -e["sens"])
            if pick is None or key < pick[0]:
                pick = (key, td)
    for ln in fmt_table(["config", "ectopic: % shown", "ectopic: RMSE shown",
                         "ectopic: silent |err|>0.1", "ectopic: sens %",
                         "ectopic: FA/1000", "clean: % shown",
                         "clean: FA/1000", "clean: dFA",
                         "within half budget"],
                        tab):
        out(ln)
    out(f"best on dev within half the false-alarm budget: "
        f"TAU_DIP={pick[1] if pick else None}")
    out("")
    return pick[1] if pick else None


# --------------------------------------------- stage 1: held-out set A
HELD_N = 400
STAGE1 = dict(PAIR_ON=True, TAU_DIP=0.07)    # dev-selected (tune())


def heldout_a(out, pk_on):
    out("### HELD-OUT A (scenario held, HR 100-195, seeds 1400000+), "
        f"ectopic-only prematurity U(0.10, 0.15), {HELD_N} windows per row, "
        f"dev-selected constants {pk_on}")
    tab = []
    for rate in (1, 2, 3):
        for lab, pk in (("off", OFF), ("on", pk_on)):
            rs = run("held", "ect", rate, (0.10, 0.15), pk, HELD_N, 1400000)
            tab.append(line(f"{rate}% {lab}", summarize(rs)))
    for ln in fmt_table(HDR, tab):
        out(ln)
    out("")
    cl = {lab: summarize(run("held", "held", 0, (0.10, 0.40), pk, 3 * HELD_N,
                             1450000))
          for lab, pk in (("off", OFF), ("on", pk_on))}
    d_fa = cl["on"]["fa"] - cl["off"]["fa"]
    d_sh = cl["on"]["shown"] - cl["off"]["shown"]
    out(f"clean held-out A windows ({cl['off']['n']}): FA / 1000 clean "
        f"{cl['off']['fa']:.2f} -> {cl['on']['fa']:.2f} (dFA {d_fa:+.2f}, "
        f"budget +{FA_BUDGET}); % shown {cl['off']['shown']:.1f} -> "
        f"{cl['on']['shown']:.1f} (d {d_sh:+.1f} pp, budget "
        f"-{SHOWN_BUDGET})")
    ok = d_fa <= FA_BUDGET and d_sh >= -SHOWN_BUDGET
    out(f"budget on held-out A: {'met' if ok else 'EXCEEDED'}")
    out("")
    return ok


# ------------------------------------------- stage 2: fresh held-out set B
FALLBACK_TD = 0.08       # next TAU_DIP of the dev grid inside half the budget


def heldout_b(out, n=HELD_N):
    """Stage-2 protocol (fixed after reading held-out A, before B):
    if the dev-selected TAU_DIP exceeds the clean budget on held-out A,
    the next larger TAU_DIP of the dev grid that stayed inside half the
    budget on dev is evaluated ONCE on a fresh held-out set B (seeds
    1600000+, never used for any decision before) and adopted only if it
    meets the budget there and removes at least half of the silent
    failures; otherwise the rule stays disabled."""
    var = {"off": OFF, f"TAU_DIP={FALLBACK_TD}": FROZEN_ECT}
    out(f"### HELD-OUT B (fresh seeds 1600000+, scenario held, {n} windows "
        "per row)")
    tab = []
    sil = {}
    for rate in (1, 2, 3):
        for lab, pk in var.items():
            rs = run("held", "ect", rate, (0.10, 0.15), pk, n, 1600000)
            sil[(rate, lab)] = silent(rs)
            tab.append(line(f"ectopic-only {rate}% {lab}", summarize(rs)))
    for rate in (0, 3):
        for lab, pk in var.items():
            rs = run("held", "held", rate, (0.10, 0.40), pk, n, 1650000)
            tab.append(line(f"MIX_HELD {rate}% {lab}", summarize(rs)))
    for ln in fmt_table(HDR, tab):
        out(ln)
    out("")
    cl = {lab: summarize(run("held", "held", 0, (0.10, 0.40), pk, 3 * n,
                             1700000)) for lab, pk in var.items()}
    tab = [[lab, c["n"], f"{c['shown']:.1f}", f"{c['fa']:.2f}",
            f"{c['rmse']:.4f}",
            "-" if lab == "off" else f"{c['fa'] - cl['off']['fa']:+.2f}",
            "-" if lab == "off" else f"{c['shown'] - cl['off']['shown']:+.1f}"]
           for lab, c in cl.items()]
    out("clean windows (all HR-trend kinds):")
    for ln in fmt_table(["", "windows", "% shown", "FA / 1000 clean",
                         "RMSE vs clean (shown)", "dFA", "d shown (pp)"],
                        tab):
        out(ln)
    out("")
    lab = f"TAU_DIP={FALLBACK_TD}"
    ok_fa = cl[lab]["fa"] - cl["off"]["fa"] <= FA_BUDGET
    ok_sh = cl[lab]["shown"] - cl["off"]["shown"] >= -SHOWN_BUDGET
    ok_si = all(sil[(r, lab)] <= 0.5 * sil[(r, "off")] for r in (1, 2, 3))
    out(f"decision rule for {lab}: dFA within +{FA_BUDGET}: {ok_fa}; "
        f"shown within -{SHOWN_BUDGET} pp: {ok_sh}; silent failures "
        f"halved at 1/2/3 %: {ok_si} (off: "
        f"{[sil[(r, 'off')] for r in (1, 2, 3)]}, on: "
        f"{[sil[(r, lab)] for r in (1, 2, 3)]})")
    out("")
    return ok_fa and ok_sh and ok_si


# ---------------------------------------------- final checks (adopted)
def final_checks(out, pk_on):
    out("### The repository's standard held-out protocol (scenario held, "
        "MIX_HELD, prematurity 0.10-0.40, seeds 900000+, "
        f"{HELD_N} windows per row), adopted constants {pk_on}: "
        "regression check")
    tab = []
    for rate in (0, 1, 3, 5):
        for lab, pk in (("off", OFF), ("on", pk_on)):
            rs = run("held", "held", rate, (0.10, 0.40), pk, HELD_N, 900000)
            tab.append(line(f"{rate}% {lab}", summarize(rs)))
    for ln in fmt_table(HDR, tab):
        out(ln)
    out("")


# ---------------------------------------------- HR changes / sprint cases
def _hrchange(args):
    seed, kind, hr, rate, pk = args
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, 182, hr, rng.uniform(0.4, 1.1),
                   rng.uniform(0.005, 0.04), kind,
                   rng.uniform(0, 0.015) * 60000.0 / hr,
                   rng.uniform(0.3, 0.8))
    raw, truth, _ = G.inject(rng, rr, rate, G.MIX_HELD, (0.10, 0.15))
    vals, flags, rflags = D.correct_series(raw, D.Params(**pk))
    m = np.arange(len(truth)) >= 10
    t = truth[m] == 1
    f = rflags[m] != 0
    i0, xd = win(vals)
    return dict(tp=int((t & f).sum()), fn=int((t & ~f).sum()),
                fp=int((~t & f).sum()), tn=int((~t & ~f).sum()),
                err=alpha(xd) - alpha(win(rr)[1]))


def hr_changes(out, pk_on):
    out("### Fast HR changes (sprint, intervals, ramp, steady; 100 windows "
        "per cell; MIX_HELD with prematurity 0.10-0.15 at 3 %): off vs on")
    tab = []
    for kind in ("steady", "ramp", "sprint", "intervals"):
        for hr in (100, 140, 190):
            for rate in (0, 3):
                row = [kind, hr, f"{rate}%"]
                for lab, pk in (("off", OFF), ("on", pk_on)):
                    jobs = [(1500000 + 100000 * rate + 1000 * hr + k, kind,
                             float(hr), rate, dict(FROZEN, **pk))
                            for k in range(100)]
                    res = pmap(_hrchange, jobs)
                    fp = sum(r["fp"] for r in res)
                    tn = sum(r["tn"] for r in res)
                    e = np.array([r["err"] for r in res])
                    e = e[np.isfinite(e)]
                    row += [f"{1000.0 * fp / max(1, fp + tn):.2f}",
                            f"{e.mean():+.3f}",
                            f"{math.sqrt((e * e).mean()):.3f}"]
                tab.append(row)
    for ln in fmt_table(["kind", "HR0", "rate", "FA off", "bias off",
                         "RMSE off", "FA on", "bias on", "RMSE on"], tab):
        out(ln)
    out("")


def main():
    out = Out("ectopic")
    out("# Mild-ectopic (pair rule) study")
    out("")
    td = tune(out)
    if td is None:
        out("no TAU_DIP within the FA budget; rule not adopted")
        out.save()
        return
    if td != STAGE1["TAU_DIP"]:
        out(f"NOTE: best dev TAU_DIP={td} differs from STAGE1 {STAGE1}; "
            "update STAGE1 before the held-out run.")
    ok1 = heldout_a(out, STAGE1)
    ok2 = heldout_b(out)
    out(f"ADOPTED: {FROZEN_ECT if ok2 else 'none (rule stays disabled)'}")
    out("")
    if ok2:
        final_checks(out, FROZEN_ECT)
        hr_changes(out, FROZEN_ECT)
    out.save()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "tune":
        tune(Out("ectopic_tune_scratch"))
    elif len(sys.argv) > 1 and sys.argv[1] == "b":
        heldout_b(Out("ectopic_b_scratch"))
    else:
        main()
