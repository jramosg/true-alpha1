"""Soft gap (REPORT.md section 5.9, SPEC.md section 4.6.1, FUTURE_IMPROVEMENTS
2.4): a signal gap of at most G_SOFT = 6 s no longer empties the 120 s
window. The clean beats on both sides stay, nothing is interpolated, the
first beat after the hole carries a junction marker, and the DFA skips the
boxes (per scale) that straddle a junction.

Question: how much sooner is alpha1 shown again after a 3-6 s dropout, and
at what cost in silent errors?

Protocol (the repository's discipline)
- Series: 400 s of synthetic RR (gen.make_rr), 1-3 gaps of 3-6 s at random
  positions in 130-250 s (spacing >= 15 s), removed from the series (the
  beats whose time falls inside the hole do not arrive; the first beat
  after it arrives with its normal RR). Alpha1 is evaluated every 5 s from
  120 s on, exactly like the engine. Arms share the same series:
    clean       the same series without the gap (the "truth" of each window:
                alpha1 of the window ending at the same instant)
    reset       today's behaviour (SPEC 4.6: hard reset, 120 s refill)
    soft        soft gap: keep ref, drop prev/pending, smoothness priors
                over the whole window (option b), skip straddling boxes
    soft_*      variants (reset ref; glue = no box skipping; per-segment
                detrending (c); classify the pending beats instead of
                dropping them)
- Development set: seeds 3000000+, HR 105-185, alpha 0.5-1.0, steady / slow
  ramp / drift / sprint (the sprint is placed around the first gap in half
  of the cases). Variant and gate-rule selection happen here only.
- Held-out set: seeds 3500000+, HR 100-195, alpha 0.45-1.05, wider SD / RSA
  / breathing ranges, plus interval sessions. Evaluated once with the
  frozen choice.

Budget, fixed BEFORE running (held-out, shown post-gap windows):
  B1 gain      median time-to-valid after the last gap <= 20 s (reset is
               ~120 s) and >= 60 % of the post-gap evaluations shown.
  B2 bias      |mean(alpha_soft - alpha_clean)| <= 0.03 overall and for
               windows with 1, 2 and 3 junctions.
  B3 spread    SD(alpha_soft - design) <= 1.25 * SD(alpha_clean - design)
               on the same windows (design = calibrated truth, gen.py).
  B4 silent    share of shown post-gap windows with
               |alpha_soft - alpha_clean| > 0.10 at most the reset arm's
               share + 1.0 percentage point.
Adopt (default ON) only if B1-B4 all hold on the held-out set; otherwise
the mode stays implemented and disabled.

Amendment (written after the first development run and BEFORE the held-out
run; B4 stays in the report as stated):
- B4 compares with the reset arm, whose shown windows after a gap contain
  exactly the beats of the clean window (d = 0 by construction). Any method
  that shows a window with a hole in it must differ from the clean window
  by sampling noise alone, so B4 as worded cannot be met by any soft gap.
  B4' measures the excess over that noise: the shift control is the clean
  alpha1 of the window that ends as many seconds earlier as the holes in the
  window last (different beats, no junction at all). B4': share of windows
  with a junction and |d| > 0.10 at most the control's share + 1.0 pp.
- The artifact arm (2 % strap artifacts injected before the holes are cut)
  was added because without artifacts the corrector state across the gap
  (keep or reset the reference) cannot matter: nothing is flagged.
- Choice made on the development set only: keep the reference ring, drop
  prev and the pending beats, smoothness priors over the whole window
  (option b), skip the straddling boxes, JMAX = 3, valid-box fraction 4/5.
  Rule: the simplest variant (soft) is kept unless another one lowers
  RMSE(d) by >= 15 %; none did, and resetting the reference was clearly
  worse with artifacts (SD ratio 1.60).
- Held-out sets: seeds 3500000+ (no artifacts) and 3600000+ (artifacts),
  evaluated once.
- Adoption therefore needs B1, B2, B3 and B4' (the literal B4 is reported
  but unreachable) on BOTH held-out sets.

Writes results/softgap.txt.
"""
import math
import sys

import numpy as np

import dfa_ref as D
import gen as G
from common import Out, fmt_table, pmap
from study_transitional import profile as tprofile

DUR_S = 400
EVAL_S = tuple(range(120, DUR_S + 1, 5))
GAP_START_S = (130.0, 250.0)
GAP_LEN_S = (3.0, 6.0)
MIN_SPACING_S = 15.0
POST_S = 150.0               # observation window after the last gap

SPLITS = {
    "dev": dict(seed0=3000000, hr=(105, 185), alpha=(0.50, 1.00),
                sd=(0.008, 0.040), rsa=(0.0, 0.015), resp=(0.35, 0.75),
                kinds=("steady", "slow_ramp", "drift", "sprint"),
                kp=(0.30, 0.15, 0.20, 0.35)),
    "held": dict(seed0=3500000, hr=(100, 195), alpha=(0.45, 1.05),
                 sd=(0.005, 0.050), rsa=(0.0, 0.025), resp=(0.25, 0.85),
                 kinds=("steady", "slow_ramp", "drift", "sprint",
                        "intervals"),
                 kp=(0.25, 0.10, 0.15, 0.30, 0.20)),
}

# softgap2 (study_softgap2.py): fresh seed ranges, same scenario ranges
SPLITS["dev2"] = dict(SPLITS["dev"], seed0=4200000)
SPLITS["held2"] = dict(SPLITS["held"], seed0=4600000)

# The soft arms run with a permissive gate; the real gate (junction count,
# valid-box fraction) is applied afterwards from the recorded junctions, so
# one run serves every gate rule.
PERMISSIVE = dict(JMAX=99, VALID_NUM=0, VALID_DEN=1)
ARMS = {
    "clean": None,
    "reset": dict(SOFT_ENABLED=False),
    "soft": dict(SOFT_ENABLED=True),
    "soft_resetref": dict(SOFT_ENABLED=True, SOFT_KEEP_REF=False),
    "soft_glue": dict(SOFT_ENABLED=True, SOFT_SKIP=False),
    "soft_seg": dict(SOFT_ENABLED=True, SOFT_DETREND="segments"),
    "soft_flush": dict(SOFT_ENABLED=True, SOFT_FLUSH=True),
}
SOFT_ARMS = tuple(a for a in ARMS if a.startswith("soft"))

# Gate rule of the soft mode (SPEC 4.6.1): at most JMAX junctions in the
# window and, per scale, valid boxes >= NUM/DEN of the grid boxes.
RULE = dict(jmax=3, num=4, den=5)
ART_RATE = 2.0             # % of beats hit by strap artifacts (arm B)


def make_gate(over):
    return type("G", (D.Gate,), dict(over, **PERMISSIVE))


# ----------------------------------------------------------------- series
def sprint_profile(rng, t0):
    amp = rng.uniform(10, 45)
    dur, ton, toff = (rng.uniform(10, 40), rng.uniform(5, 12),
                      rng.uniform(20, 45))
    pk = amp * (1 - math.exp(-dur / ton))

    def f(t):
        out = np.zeros_like(t)
        on = (t >= t0) & (t < t0 + dur)
        out[on] = amp * (1 - np.exp(-(t[on] - t0) / ton))
        post = t >= t0 + dur
        out[post] = pk * np.exp(-(t[post] - t0 - dur) / toff)
        return out
    return f, amp


def make_series(rng, split, art_rate=0.0):
    s = SPLITS[split]
    hr = float(rng.uniform(*s["hr"]))
    kind = str(rng.choice(s["kinds"], p=s["kp"]))
    alpha = float(rng.uniform(*s["alpha"]))
    sd = float(rng.uniform(*s["sd"]))
    rsa = float(rng.uniform(*s["rsa"])) * 60000.0 / hr
    resp = float(rng.uniform(*s["resp"]))
    starts = []                          # gap start times (ms)
    ng = int(rng.integers(1, 4))
    for _ in range(2000):
        if len(starts) >= ng:
            break
        t = float(rng.uniform(*GAP_START_S)) * 1000.0
        if all(abs(t - u) >= 1000.0 * MIN_SPACING_S for u in starts):
            starts.append(t)
    starts.sort()
    if kind == "sprint":
        # half of the sprints are placed around the first gap
        t0 = (starts[0] / 1000.0 + rng.uniform(-35, 10)
              if rng.random() < 0.5 else rng.uniform(60, 300))
        f, amp = sprint_profile(rng, t0)
        if hr + amp > 205.0:
            f, amp = sprint_profile(np.random.default_rng(int(rng.integers(
                1 << 30))), t0)
        mk = f
    elif kind == "slow_ramp":
        hr = min(hr, 150.0)
        mk = tprofile("slow_ramp", rng)
    elif kind in ("drift", "intervals"):
        mk = tprofile(kind, rng)
    else:
        mk = "steady"
    rr0 = G.make_rr(rng, DUR_S + 10, hr, alpha, sd, mk, rsa, resp)
    rr0 = np.maximum(rr0, 60000.0 / 215.0)
    rr = rr0
    if art_rate:                         # strap artifacts (time preserving)
        mix, prem, burst = ((G.MIX_DEV, (0.15, 0.35), (2, 5))
                            if split.startswith("dev")
                            else (G.MIX_HELD, (0.10, 0.40), (2, 7)))
        rr, _, _ = G.inject(rng, rr0, art_rate, mix, prem, burst)
    tt = np.cumsum(rr)                   # arrival time of each beat (ms)
    keep = np.ones(len(rr), bool)
    holes = []                           # (t_last_beat, t_next_beat, gap_ms)
    gap_at = {}                          # original index -> gap_ms
    for t in starts:
        i = int(np.searchsorted(tt, t))
        cs = np.cumsum(rr[i:i + 40])
        ok = np.flatnonzero((cs > 1000 * GAP_LEN_S[0]) &
                            (cs <= 1000 * GAP_LEN_S[1]))
        if not len(ok) or not keep[i - 1:i + int(ok[-1]) + 2].all():
            continue
        target = rng.uniform(*GAP_LEN_S) * 1000.0
        k = int(ok[np.argmin(np.abs(cs[ok] - target))])
        keep[i:i + k] = False            # beats i .. i+k-1 are lost
        holes.append((float(tt[i - 1]), float(tt[i + k]), int(round(cs[k]))))
        gap_at[i + k] = int(round(cs[k]))
    return dict(rr=rr, rr0=rr0, tt=tt, tt0=np.cumsum(rr0), keep=keep,
                holes=holes, gap_at=gap_at, hr=hr, kind=kind, alpha=alpha)


def run_arm(rr, tt, keep, gap_at, g):
    """Feed the series to a Pipeline and evaluate at EVAL_S."""
    p = D.Pipeline(g=g)
    out = []
    k = 0
    inst = [1000.0 * t for t in EVAL_S]

    def snap(t):
        a, why, n, art, tr = p.evaluate()
        out.append((a if a is not None else float("nan"), why, n,
                    float(art), bool(tr), tuple(p.last_J),
                    bool(getattr(p, "last_tr_rule", tr)),
                    bool(getattr(p, "jpend", False))))
    for i in range(len(rr)):
        if not keep[i]:
            continue
        while k < len(inst) and inst[k] < tt[i]:
            snap(inst[k])
            k += 1
        if i in gap_at:
            p.mark_gap(gap_at[i])
        p.add_beat(float(rr[i]))
    while k < len(inst):
        snap(inst[k])
        k += 1
    return out


def trial(args):
    seed, split, arms, art_rate = args
    rng = np.random.default_rng(seed)
    s = make_series(rng, split, art_rate)
    hard = make_gate(dict(SOFT_ENABLED=False))
    r = dict(seed=seed, kind=s["kind"], hr=s["hr"], design=s["alpha"],
             holes=s["holes"], rec={})
    for a in arms:
        if a == "clean":                 # no artifacts, no gap
            r["rec"][a] = run_arm(s["rr0"], s["tt0"],
                                  np.ones(len(s["rr0"]), bool), {}, hard)
        elif a == "soft_nogap":          # soft mode on a gap-free series
            r["rec"][a] = run_arm(s["rr"], s["tt"],
                                  np.ones(len(s["rr"]), bool), {},
                                  make_gate(ARMS["soft"]))
        elif a == "clean_art":           # artifacts, no gap
            r["rec"][a] = run_arm(s["rr"], s["tt"],
                                  np.ones(len(s["rr"]), bool), {}, hard)
        else:
            r["rec"][a] = run_arm(s["rr"], s["tt"], s["keep"], s["gap_at"],
                                  make_gate(ARMS[a]))
    return r


def run(split, n, arms, art_rate=0.0, seed_off=0, keep_all=False):
    s0 = SPLITS[split]["seed0"] + seed_off
    return [r for r in pmap(trial, [(s0 + k, split, arms, art_rate)
                                    for k in range(n)])
            if keep_all or r["holes"]]


# ----------------------------------------------------------------- analysis
def lost_boxes(n, J, s):
    return len({j // s for j in J if j % s and j // s < n // s})


def gate_ok(rec, rule):
    """Soft-mode gate on a recorded evaluation: junction count and valid
    box fraction per scale (SPEC 4.6.1)."""
    a, why, n, art, tr, J = rec[:6]
    if why != "ok":
        return False
    if not J:
        return True
    if len(J) > rule["jmax"]:
        return False
    for s in range(4, 17):
        nb = n // s
        if nb < 1 or (nb - lost_boxes(n, J, s)) * rule["den"] \
                < nb * rule["num"]:
            return False
    return True


def shown(rec, arm, rule):
    return gate_ok(rec, rule) if arm.startswith("soft") else rec[1] == "ok"


def edge_dist(rec):
    a, why, n, art, tr, J = rec[:6]
    return min(min(j, n - j) for j in J) if J else None


def windows(r, arm, rule):
    """Per evaluation instant of one trial: dict with the post-gap flags and
    the arm's / clean's values."""
    holes = r["holes"]
    first_end = holes[0][1] / 1000.0
    last_end = holes[-1][1] / 1000.0
    out = []
    for k, t in enumerate(EVAL_S):
        in_hole = any(h[0] / 1000.0 <= t < h[1] / 1000.0 for h in holes)
        if in_hole or t < first_end or t > last_end + POST_S:
            continue
        rec = r["rec"][arm][k]
        cl = r["rec"]["clean"][k]
        g_in = sum(h[2] for h in holes if t - 120.0 < h[1] / 1000.0 <= t)
        ks = k - int(round(g_in / 5000.0))
        cs = r["rec"]["clean"][ks][0] if ks >= 0 else float("nan")
        out.append(dict(t=t, since=t - last_end, aff=t <= last_end + 120.0,
                        sh=shown(rec, arm, rule), a=rec[0], c=cl[0], cs=cs,
                        glen=holes[0][2] / 1000.0 if len(holes) == 1
                        else None,
                        csh=cl[1] == "ok", ctr=cl[4], nj=len(rec[5]),
                        edge=edge_dist(rec), design=r["design"],
                        kind=r["kind"], hr=r["hr"], n=rec[2],
                        why=rec[1]))
    return out


def ttv(r, arm, rule):
    """Seconds from the end of the last hole to the first shown evaluation
    (POST_S if none)."""
    last_end = r["holes"][-1][1] / 1000.0
    for k, t in enumerate(EVAL_S):
        if t >= last_end and shown(r["rec"][arm][k], arm, rule):
            return t - last_end
    return POST_S


def stats(ws):
    """Paired statistics of the shown windows (clean also shown). The
    shift control (cs) is the clean alpha1 of the window that ends as many
    seconds earlier as the holes in the window last: the unavoidable
    sampling noise of using different beats, with no junction at all."""
    ws = [w for w in ws if w["sh"] and w["csh"] and math.isfinite(w["a"])
          and math.isfinite(w["c"])]
    if not ws:
        return dict(n=0)
    d = np.array([w["a"] - w["c"] for w in ws])
    es = np.array([w["a"] - w["design"] for w in ws])
    ec = np.array([w["c"] - w["design"] for w in ws])
    fl = np.array([w["cs"] - w["c"] for w in ws if math.isfinite(w["cs"])
                   and w["nj"] > 0])
    sj = np.array([w["a"] - w["c"] for w in ws if math.isfinite(w["cs"])
                   and w["nj"] > 0])
    return dict(n=len(ws), bias=float(d.mean()), sd=float(d.std()),
                rmse=float(math.sqrt((d * d).mean())),
                big=100.0 * float((np.abs(d) > 0.10).mean()),
                ratio=float(es.std() / ec.std()) if ec.std() > 0 else
                float("nan"),
                nj=len(sj),
                sj_sd=float(sj.std()) if len(sj) else float("nan"),
                sj_big=100.0 * float((np.abs(sj) > 0.10).mean())
                if len(sj) else float("nan"),
                fl_sd=float(fl.std()) if len(fl) else float("nan"),
                fl_big=100.0 * float((np.abs(fl) > 0.10).mean())
                if len(fl) else float("nan"))


def summary(rs, arm, rule):
    ws = [w for r in rs for w in windows(r, arm, rule)]
    aff = [w for w in ws if w["aff"]]
    tt = np.array([ttv(r, arm, rule) for r in rs])
    st = stats(ws)
    allsh = [w for w in ws if w["sh"]]
    return dict(
        trials=len(rs), aff=len(aff),
        shown_aff=100.0 * sum(w["sh"] for w in aff) / max(1, len(aff)),
        ttv_med=float(np.median(tt)), ttv_mean=float(tt.mean()),
        ttv30=100.0 * float((tt <= 30.0).mean()),
        n=st.get("n", 0), bias=st.get("bias", float("nan")),
        sd=st.get("sd", float("nan")), rmse=st.get("rmse", float("nan")),
        big=st.get("big", float("nan")), ratio=st.get("ratio", float("nan")),
        sj_big=st.get("sj_big", float("nan")),
        fl_big=st.get("fl_big", float("nan")),
        sj_sd=st.get("sj_sd", float("nan")),
        fl_sd=st.get("fl_sd", float("nan")), nj=st.get("nj", 0),
        shown_all=len(allsh))


HDR = ["arm", "trials", "% shown (affected)", "TTV median s", "TTV mean s",
       "TTV <= 30 s %", "paired n", "bias d", "SD d", "RMSE d",
       "|d|>0.10 %", "SD ratio vs design", "junction windows: |d|>0.10 %",
       "shift control %"]


def line(arm, s):
    return [arm, s["trials"], f"{s['shown_aff']:.1f}", f"{s['ttv_med']:.0f}",
            f"{s['ttv_mean']:.1f}", f"{s['ttv30']:.1f}", s["n"],
            f"{s['bias']:+.4f}", f"{s['sd']:.4f}", f"{s['rmse']:.4f}",
            f"{s['big']:.2f}", f"{s['ratio']:.3f}", f"{s['sj_big']:.2f}",
            f"{s['fl_big']:.2f}"]


def strata(out, rs, arm, rule, title):
    ws = [w for r in rs for w in windows(r, arm, rule)]
    out(f"#### {title}")
    tab = []

    def add(lab, sel):
        st = stats(sel)
        if st["n"] == 0:
            return
        tab.append([lab, len(sel),
                    f"{100.0 * sum(w['sh'] for w in sel) / len(sel):.1f}",
                    st["n"], f"{st['bias']:+.4f}", f"{st['sd']:.4f}",
                    f"{st['rmse']:.4f}", f"{st['big']:.2f}",
                    f"{st['sj_big']:.2f}", f"{st['fl_big']:.2f}",
                    f"{st['ratio']:.3f}"])
    for j in (1, 2, 3):
        add(f"{j} junction(s) in window", [w for w in ws if w["nj"] == j])
    add("junction within 16 beats of a window edge",
        [w for w in ws if w["edge"] is not None and w["edge"] < 16])
    add("junction 16-48 beats from an edge",
        [w for w in ws if w["edge"] is not None and 16 <= w["edge"] < 48])
    add("junction >= 48 beats from both edges",
        [w for w in ws if w["edge"] is not None and w["edge"] >= 48])
    add("steady / slow ramp / drift",
        [w for w in ws if w["kind"] in ("steady", "slow_ramp", "drift")])
    add("sprint / intervals",
        [w for w in ws if w["kind"] in ("sprint", "intervals")])
    add("clean window marked transitional",
        [w for w in ws if w["ctr"] and w["nj"] > 0])
    add("clean window NOT marked transitional",
        [w for w in ws if not w["ctr"] and w["nj"] > 0])
    for lo, hi in ((100, 130), (130, 160), (160, 200)):
        add(f"HR {lo}-{hi} bpm", [w for w in ws if w["nj"] > 0
                                  and lo <= w["hr"] < hi])
    for lo, hi in ((3.0, 4.0), (4.0, 5.0), (5.0, 6.1)):
        add(f"single gap of {lo:.0f}-{min(hi, 6.0):.0f} s",
            [w for w in ws if w["glen"] is not None and w["nj"] > 0
             and lo <= w["glen"] < hi])
    for ln in fmt_table(["stratum", "evals", "% shown", "paired n",
                         "bias d", "SD d", "RMSE d", "|d|>0.10 %",
                         "junction windows |d|>0.10 %",
                         "shift control %", "SD ratio"], tab):
        out(ln)
    out("")


def cdf(out, rs, arms, rule):
    out("#### Share of trials with alpha1 shown at X s after the end of the "
        "last gap")
    tab = []
    for a in arms:
        row = [a]
        for x in (5, 10, 15, 30, 60, 90, 120):
            ok = 0
            for r in rs:
                last_end = r["holes"][-1][1] / 1000.0
                k = next(i for i, t in enumerate(EVAL_S)
                         if t >= last_end + x)
                ok += shown(r["rec"][a][k], a, rule)
            row.append(f"{100.0 * ok / len(rs):.1f}")
        tab.append(row)
    for ln in fmt_table(["arm"] + [f"+{x} s" for x in
                                   (5, 10, 15, 30, 60, 90, 120)], tab):
        out(ln)
    out("")


def report(out, rs, arms, rule, title):
    out(f"### {title}")
    out(f"trials {len(rs)}; gaps per trial "
        f"{np.mean([len(r['holes']) for r in rs]):.2f}; gap length "
        f"{np.mean([h[2] for r in rs for h in r['holes']]) / 1000:.2f} s "
        f"mean; rule {rule}")
    tab = [line(a, summary(rs, a, rule)) for a in arms]
    for ln in fmt_table(HDR, tab):
        out(ln)
    out("")
    cdf(out, rs, arms, rule)


def verdict(out, rs, arm, rule):
    s = summary(rs, arm, rule)
    base = summary(rs, "reset", rule)
    by_nj = {}
    for j in (1, 2, 3):
        ws = [w for r in rs for w in windows(r, arm, rule) if w["nj"] == j]
        by_nj[j] = stats(ws)
    b1 = s["ttv_med"] <= 20.0 and s["shown_aff"] >= 60.0
    b2 = abs(s["bias"]) <= 0.03 and all(
        v["n"] == 0 or abs(v["bias"]) <= 0.03 for v in by_nj.values())
    b3 = s["ratio"] <= 1.25
    b4 = s["big"] <= (base["big"] if base["n"] else 0.0) + 1.0
    exc = s["sj_big"] - s["fl_big"]
    b4b = exc <= 1.0
    out(f"BUDGET for '{arm}' (rule {rule}):")
    out(f"  B1 gain: median TTV {s['ttv_med']:.0f} s (reset "
        f"{base['ttv_med']:.0f} s), shown {s['shown_aff']:.1f} % of the "
        f"affected evaluations (reset {base['shown_aff']:.1f} %): "
        f"{'met' if b1 else 'NOT met'}")
    out("  B2 bias: overall "
        f"{s['bias']:+.4f}; by junctions "
        f"{[round(v['bias'], 4) if v['n'] else None for v in by_nj.values()]}"
        f": {'met' if b2 else 'NOT met'}")
    out(f"  B3 spread: SD ratio {s['ratio']:.3f}: "
        f"{'met' if b3 else 'NOT met'}")
    out(f"  B4 silent (literal): |d|>0.10 {s['big']:.2f} % of {s['n']} shown "
        f"(reset {base['big'] if base['n'] else 0.0:.2f} % of {base['n']}): "
        f"{'met' if b4 else 'NOT met'}")
    out(f"  B4' silent above the shift floor: windows with a junction "
        f"{s['sj_big']:.2f} % vs shift control {s['fl_big']:.2f} % "
        f"(excess {exc:+.2f} pp, n {s['nj']}; SD {s['sj_sd']:.4f} vs "
        f"{s['fl_sd']:.4f}): {'met' if b4b else 'NOT met'}")
    lit = "ALL MET" if b1 and b2 and b3 and b4 else "NOT ALL MET"
    amd = "ALL MET" if b1 and b2 and b3 and b4b else "NOT ALL MET"
    out(f"  => literal budget {lit}; amended budget (B4 replaced by B4') "
        f"{amd}")
    out("")
    return b1 and b2 and b3 and b4, b1 and b2 and b3 and b4b


# ------------------------------------------------------------- dev / held
DEV_N = 300
HELD_N = 500
FROZEN_ARM = "soft"        # chosen on the development set (see main())
ALT_ARM = "soft_resetref"


def dev(out):
    rs = run("dev", DEV_N, tuple(ARMS))
    arms = [a for a in ARMS if a != "clean"]
    report(out, rs, arms, RULE, f"DEV ({SPLITS['dev']['seed0']}+): variants, "
           "no artifacts")
    for a in ("soft", "soft_seg"):
        strata(out, rs, a, RULE, f"dev strata, arm {a}")
    out("#### Gate-rule scan on dev (arm soft)")
    tab = []
    for jmax in (2, 3, 4):
        for num, den in ((3, 5), (7, 10), (4, 5), (9, 10)):
            rule = dict(jmax=jmax, num=num, den=den)
            s = summary(rs, "soft", rule)
            tab.append([jmax, f"{num}/{den}", f"{s['shown_aff']:.1f}",
                        f"{s['ttv_med']:.0f}", s["n"], f"{s['bias']:+.4f}",
                        f"{s['rmse']:.4f}", f"{s['big']:.2f}",
                        f"{s['ratio']:.3f}", f"{s['sj_big']:.2f}",
                        f"{s['fl_big']:.2f}"])
    for ln in fmt_table(["JMAX", "valid frac", "% shown (aff.)",
                         "TTV med", "paired n", "bias d", "RMSE d",
                         "|d|>0.10 %", "SD ratio", "junction win. %",
                         "shift control %"], tab):
        out(ln)
    out("")
    ra = run("dev", DEV_N, ("clean", "clean_art", "reset", "soft",
                            "soft_resetref", "soft_glue", "soft_flush"),
             art_rate=ART_RATE, seed_off=100000)
    report(out, ra, ["clean_art", "reset", "soft", "soft_resetref",
                     "soft_glue", "soft_flush"], RULE,
           f"DEV with {ART_RATE} % strap artifacts injected (corrector "
           "state across the gap; d is vs the artifact-free clean window)")
    return rs, ra


def held(out):
    arms = ("clean", "reset", FROZEN_ARM, ALT_ARM, "soft_glue")
    rs = run("held", HELD_N, arms)
    report(out, rs, [a for a in arms if a != "clean"], RULE,
           f"HELD-OUT ({SPLITS['held']['seed0']}+), no artifacts, frozen "
           f"{FROZEN_ARM}, rule {RULE}")
    strata(out, rs, FROZEN_ARM, RULE, f"held-out strata, arm {FROZEN_ARM}")
    v0 = verdict(out, rs, FROZEN_ARM, RULE)
    arms = ("clean", "clean_art", "reset", FROZEN_ARM, ALT_ARM, "soft_glue")
    ra = run("held", HELD_N, arms, art_rate=ART_RATE, seed_off=100000)
    report(out, ra, [a for a in arms if a != "clean"], RULE,
           f"HELD-OUT with {ART_RATE} % strap artifacts (d is vs the "
           f"artifact-free clean window), frozen {FROZEN_ARM}")
    strata(out, ra, FROZEN_ARM, RULE,
           f"held-out strata with artifacts, arm {FROZEN_ARM}")
    v1 = verdict(out, ra, FROZEN_ARM, RULE)
    out(f"DECISION: literal budget on both sets: "
        f"{'MET' if v0[0] and v1[0] else 'NOT MET'}; amended budget (B4') "
        f"on both sets: {'MET' if v0[1] and v1[1] else 'NOT MET'}")
    out("")
    return rs, ra


# ------------------------------------------- HR step across the hole (dev)
class _Rec(D.Pipeline):
    """Pipeline that also keeps every corrected flag (study only)."""

    def __init__(self, **kw):
        self.allf = []
        super().__init__(**kw)

    def _append(self, out):
        self.allf.extend(f for _, f in out)
        super()._append(out)


def _step_trial(args):
    seed, pct = args
    rng = np.random.default_rng(seed)
    hr = float(rng.uniform(115, 160))
    t_g = 150.0

    def f(t):
        return np.where(t >= t_g, pct / 100.0 * hr, 0.0)
    rr = G.make_rr(rng, DUR_S + 10, hr, float(rng.uniform(0.5, 1.0)),
                   float(rng.uniform(0.01, 0.03)), f, 0.0, 0.5)
    rr = np.maximum(rr, 60000.0 / 215.0)
    tt = np.cumsum(rr)
    i = int(np.searchsorted(tt, t_g * 1000.0))
    cs = np.cumsum(rr[i:i + 40])
    k = int(np.flatnonzero((cs > 4500) & (cs <= 6000))[0])
    keep = np.ones(len(rr), bool)
    keep[i:i + k] = False
    gap_at = {i + k: int(round(cs[k]))}
    res = {}
    for a in ("clean", "soft", "soft_resetref"):
        if a == "clean":
            g, kp, ga = make_gate(dict(SOFT_ENABLED=False)), \
                np.ones(len(rr), bool), {}
        else:
            g, kp, ga = make_gate(ARMS[a]), keep, gap_at
        p = _Rec(g=g)
        mark = None
        for j in range(len(rr)):
            if not kp[j]:
                continue
            if j in ga:
                p.mark_gap(ga[j])
            if j == i + k:
                mark = len(p.allf)
            p.add_beat(float(rr[j]))
            if mark is not None and len(p.allf) >= mark + 80:
                break
        # corrected beats flagged in the 60 beats after the junction
        res[a] = sum(1 for f in p.allf[mark:mark + 60] if f != 0)
    return res


def step_stress(out):
    out("### HR step across a 4.5-6 s hole (dev, 100 series per row, HR "
        "115-160 bpm, no artifacts): mean number of the 60 corrected beats "
        "after the junction that are flagged")
    tab = []
    for pct in (0, 10, 20, 30, -20):
        rs = pmap(_step_trial, [(3900000 + 1000 * (pct + 30) + k, pct)
                                for k in range(100)])
        tab.append([f"{pct:+d} %"] + [f"{np.mean([r[a] for r in rs]):.2f}"
                                      for a in ("clean", "soft",
                                                "soft_resetref")])
    for ln in fmt_table(["HR step", "flagged (no gap)", "flagged (soft, "
                         "keep ref)", "flagged (soft, reset ref)"], tab):
        out(ln)
    out("")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "step":
        step_stress(Out("softgap_step_scratch"))
        return
    out = Out("softgap" if mode == "all" else f"softgap_{mode}_scratch")
    out("# Soft gap study")
    out("")
    if mode in ("all", "dev"):
        dev(out)
        step_stress(out)
    if mode in ("all", "held"):
        held(out)
    out.save()


if __name__ == "__main__":
    main()
