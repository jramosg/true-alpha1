"""Soft gap v2 (REPORT.md section 5.9, SPEC.md 4.6.1): the soft-gap mode ON,
with the safeguard that a window containing a junction (or still ending
before a pending one) is reported with transitional = true (the `~` flag).

The criteria were written to results/softgap2.txt BEFORE any run; this
script keeps that file up to the line "## RESULTS" and appends its results.

    python -B study_softgap2.py dev     # gate-constant grid on dev (scratch)
    python -B study_softgap2.py held    # held-out, ONCE, frozen constants
    python -B study_softgap2.py         # dev, then held-out

Series generator, gap model, arms and the paired statistics are those of
study_softgap.py; seeds are new (4200000+, 4300000+ dev; 4600000+, 4700000+
held-out; 4800000+, 4900000+ gap-free controls).
"""
import math
import os
import sys

import numpy as np

from common import RESULTS, Out
import study_softgap as S

DEV_N = 300
HELD_N = 500
CTL_N = 200
ART = S.ART_RATE

# Frozen from the development set (see dev(); the rule is in softgap2.txt)
FROZEN_RULE = dict(jmax=3, num=5, den=6)   # dev selection (see dev())
KEEP_REF = True

GRID = [dict(jmax=j, num=n, den=d) for j in (1, 2, 3)
        for n, d in ((4, 5), (5, 6))]


class Log(Out):
    """Out that starts with the pre-registration (kept verbatim)."""

    def __init__(self, name):
        super().__init__(name)
        path = os.path.join(RESULTS, name + ".txt")
        head = []
        if os.path.exists(path):
            for ln in open(path).read().split("\n"):
                head.append(ln)
                if ln.strip() == "## RESULTS":
                    break
        self.lines.extend(head if head and head[-1].strip() == "## RESULTS"
                          else [])


# ------------------------------------------------------------- statistics
def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return 100 * (c - h) / d, 100 * (c + h) / d


def share(ws):
    """(% with |Delta| > 0.10, k, n) over scored windows."""
    ws = [w for w in ws if w["csh"] and math.isfinite(w["a"])
          and math.isfinite(w["c"])]
    k = sum(abs(w["a"] - w["c"]) > 0.10 for w in ws)
    return (100.0 * k / len(ws) if ws else float("nan")), k, len(ws)


def fmt_share(ws):
    p, k, n = share(ws)
    lo, hi = wilson(k, n)
    return f"{p:.2f} % ({k}/{n}; 95 % CI {lo:.2f}-{hi:.2f})"


def windows2(r, arm, rule):
    """S.windows plus the flags: fl (final `~`), rule (block rule alone),
    pend (pending junction), edge2 (one of the first two evaluations after
    the last junction left the window)."""
    base = S.windows(r, arm, rule)
    recs = r["rec"][arm]
    by_t = {t: k for k, t in enumerate(S.EVAL_S)}
    out = []
    for w in base:
        k = by_t[w["t"]]
        rec = recs[k]

        def has(kk):
            return kk >= 0 and (len(recs[kk][5]) > 0 or recs[kk][7])
        free = len(rec[5]) == 0 and not rec[7]
        w = dict(w, fl=rec[4], rule=rec[6], pend=rec[7],
                 edge2=free and (has(k - 1) or has(k - 2)))
        out.append(w)
    return out


def post(rs, arm, rule):
    return [w for r in rs for w in windows2(r, arm, rule)]


# -------------------------------------------------------------- dev tuning
def dev(out, keep_log=True):
    """Gate-constant grid and corrector-state check on the dev sets."""
    a0 = ("clean", "reset", "soft", "soft_resetref")
    a1 = ("clean", "clean_art", "reset", "soft", "soft_resetref")
    r0 = S.run("dev2", DEV_N, a0)
    r1 = S.run("dev2", DEV_N, a1, art_rate=ART, seed_off=100000)
    out("### DEV (seeds 4200000+ no artifacts, 4300000+ 2 % artifacts; "
        f"{DEV_N} series each): gate constants and corrector state")
    rows = []
    for rule in GRID:
        allw = [w for rs in (r0, r1) for w in post(rs, "soft", rule)]
        aff = [w for w in allw if w["aff"]]
        shown = 100.0 * sum(w["sh"] for w in aff) / len(aff)
        p, k, n = share([w for w in allw if w["sh"] and w["nj"] > 0])
        rows.append((rule, shown, p, k, n))
    base = next(x for x in rows
                if x[0] == dict(jmax=3, num=4, den=5))[1]
    out(f"loosest configuration (JMAX 3, 4/5): {base:.1f} % of the affected "
        "evaluations shown (pooled dev sets)")
    out("| JMAX | valid | % shown (affected) | shown flagged junction "
        "windows | with abs Delta > 0.10 | % |")
    out("|---:|---:|---:|---:|---:|---:|")
    for rule, shown, p, k, n in rows:
        out(f"| {rule['jmax']} | {rule['num']}/{rule['den']} | {shown:.1f} "
            f"| {n} | {k} | {p:.2f} |")
    cand = [x for x in rows if x[1] >= 0.85 * base]
    best = min(x[2] for x in cand)
    tied = [x for x in cand if x[2] <= best + 0.3]
    tied.sort(key=lambda x: (x[0]["jmax"], x[0]["num"] == 4), reverse=True)
    pick = tied[0][0]
    out(f"selection (>= 85 % of the loosest share, lowest flagged-window "
        f"error, ties within 0.3 pp -> larger JMAX then 4/5): {pick}")
    # corrector state: keep ref unless reset ref lowers RMSE(Delta) >= 15 %
    out("")
    out("Corrector state across the gap (pooled dev, selected rule):")
    for lab, rs in (("no artifacts", r0), ("2 % artifacts", r1)):
        a = S.summary(rs, "soft", pick)
        b = S.summary(rs, "soft_resetref", pick)
        out(f"  {lab}: keep ref RMSE(Delta) {a['rmse']:.4f} bias "
            f"{a['bias']:+.4f} SD ratio {a['ratio']:.3f}; reset ref "
            f"{b['rmse']:.4f} bias {b['bias']:+.4f} SD ratio "
            f"{b['ratio']:.3f}")
    ra = np.mean([S.summary(rs, "soft", pick)["rmse"] for rs in (r0, r1)])
    rb = np.mean([S.summary(rs, "soft_resetref", pick)["rmse"]
                  for rs in (r0, r1)])
    keep = rb > 0.85 * ra
    out(f"  mean RMSE keep {ra:.4f} vs reset {rb:.4f}: "
        f"{'keep ref (reset does not lower RMSE by 15 %)' if keep else 'SWITCH'}")
    out("")
    return pick, keep


# ---------------------------------------------------------------- held-out
def crit(label, ok, text):
    return f"  {label}: {text}: {'MET' if ok else 'NOT MET'}"


def held_set(out, rs, ctl, arms_name, rule):
    """Evaluate one held-out set against B1-B5; returns dict of booleans."""
    out(f"#### {arms_name}: {len(rs)} series, gaps per series "
        f"{np.mean([len(r['holes']) for r in rs]):.2f}, mean gap "
        f"{np.mean([h[2] for r in rs for h in r['holes']]) / 1000:.2f} s, "
        f"rule {rule}")
    res = {}
    soft = S.summary(rs, "soft", rule)
    rst = S.summary(rs, "reset", rule)
    out("| arm | % shown (affected) | TTV median | TTV mean | TTV <= 30 s % |"
        " bias d | SD d | SD ratio vs design | abs d > 0.10 % (all shown) |")
    out("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for a, s in (("reset", rst), ("soft", soft)):
        out(f"| {a} | {s['shown_aff']:.1f} | {s['ttv_med']:.0f} | "
            f"{s['ttv_mean']:.1f} | {s['ttv30']:.1f} | {s['bias']:+.4f} | "
            f"{s['sd']:.4f} | {s['ratio']:.3f} | {s['big']:.2f} |")
    out("")
    S.cdf(out, rs, ["reset", "soft"], rule)
    # B1-B3
    by = {j: S.stats([w for r in rs for w in S.windows(r, "soft", rule)
                      if w["nj"] == j]) for j in (1, 2, 3)}
    b1 = soft["ttv_med"] <= 20.0 and soft["shown_aff"] >= 60.0
    b2 = abs(soft["bias"]) <= 0.03 and all(
        v["n"] == 0 or abs(v["bias"]) <= 0.03 for v in by.values())
    b3 = soft["ratio"] <= 1.25
    out(crit("B1", b1, f"median TTV {soft['ttv_med']:.0f} s (reset "
             f"{rst['ttv_med']:.0f} s), {soft['shown_aff']:.1f} % of the "
             "affected evaluations shown (reset "
             f"{rst['shown_aff']:.1f} %)"))
    out(crit("B2", b2, f"bias {soft['bias']:+.4f}; by 1/2/3 junctions "
             f"{[round(v['bias'], 4) if v['n'] else None for v in by.values()]}"))
    out(crit("B3", b3, f"SD ratio vs design {soft['ratio']:.3f}"))
    # B4-silent
    sw = post(rs, "soft", rule)
    rw = post(rs, "reset", rule)
    S_pop = [w for w in sw if w["sh"] and not w["fl"]]
    R_pop = [w for w in rw if w["sh"] and not w["fl"]]
    bad = [w for w in S_pop if w["nj"] > 0 or w["pend"]]
    ps, ks, ns = share(S_pop)
    pr, kr, nr = share(R_pop)
    edge = [w for w in S_pop if w["edge2"]]
    pe, ke, ne = share(edge)
    ex, exe = ps - pr, pe - pr
    b4 = len(bad) == 0 and ex <= 1.0 and (ne == 0 or exe <= 1.0)
    out("")
    out("B4-silent populations (shown AND not flagged `~`):")
    out(f"  S soft, all: {fmt_share(S_pop)}")
    out(f"  R reset, all: {fmt_share(R_pop)}")
    out(f"  S soft, first two evaluations after the last junction left the "
        f"window: {fmt_share(edge)}")
    out(f"  S windows that contain a junction or a pending junction "
        f"(must be 0): {len(bad)}")
    out(crit("B4-silent", b4, f"excess over reset {ex:+.2f} pp (edge subset "
             f"{exe:+.2f} pp; upper CI of the edge share "
             f"{wilson(ke, ne)[1]:.2f} %)"))
    # B4-flagged (reported)
    out("")
    out("B4-flagged (reported, not a gate): shown flagged windows, share "
        "with abs Delta > 0.10 (and the window-shift control on the same "
        "windows)")
    fw = [w for w in sw if w["sh"] and w["fl"]]
    jw = [w for w in fw if w["nj"] > 0]
    pw = [w for w in fw if w["nj"] == 0 and w["pend"]]
    rw_ = [w for w in fw if w["nj"] == 0 and not w["pend"]]
    out(f"  flagged, all: {fmt_share(fw)}")
    for lab, sel in (("with a junction", jw),
                     ("pending junction only", pw),
                     ("flagged by the block rule only", rw_)):
        out(f"  {lab}: {fmt_share(sel)}")
    for j in (1, 2, 3):
        sel = [w for w in jw if w["nj"] == j]
        st = S.stats(sel)
        out(f"  {j} junction(s): {fmt_share(sel)}; shift control "
            f"{st.get('fl_big', float('nan')):.2f} %")
    st = S.stats(jw)
    out(f"  all junction windows: soft {st['sj_big']:.2f} % vs shift "
        f"control {st['fl_big']:.2f} % (old B4' excess "
        f"{st['sj_big'] - st['fl_big']:+.2f} pp, now superseded); old "
        f"literal B4 over all shown windows: {soft['big']:.2f} % vs reset "
        f"{rst['big']:.2f} %")
    unfl = [w for w in sw if w["sh"] and not w["fl"]]
    out(f"  shown windows flagged: "
        f"{100.0 * len(fw) / max(1, len(fw) + len(unfl)):.1f} % of "
        f"{len(fw) + len(unfl)}")
    # B5
    out("")
    cl = [r for r in ctl]
    same = tot = fl = 0
    for r in cl:
        a = r["rec"]["soft_nogap"]
        c = r["rec"][r["_clean"]]
        for k, t in enumerate(S.EVAL_S):
            if t < 125:
                continue
            tot += 1
            same += a[k][4] == c[k][4]
            fl += c[k][4]
    b5a = bool(same == tot)
    out(crit("B5a", b5a, f"gap-free control sessions ({len(cl)}): soft "
             f"flags == current rule flags in {same}/{tot} evaluations; "
             f"{100.0 * fl / tot:.2f} % of the windows flagged `~`"))
    jf = [w for w in sw if w["nj"] == 0 and not w["pend"]]
    cf = []
    for r in rs:
        by_t = {t: k for k, t in enumerate(S.EVAL_S)}
        for w in windows2(r, "soft", rule):
            if w["nj"] == 0 and not w["pend"]:
                cf.append(r["rec"][r["_clean"]][by_t[w["t"]]][4])
    sf = [w["rule"] for w in jf]
    exs = 100.0 * (np.mean(sf) - np.mean(cf)) if sf else float("nan")
    b5b = not sf or exs <= 0.5
    out(crit("B5b", b5b, f"junction-free windows of the gap sessions "
             f"({len(sf)}): flagged by the block rule "
             f"{100.0 * np.mean(sf):.2f} % vs {100.0 * np.mean(cf):.2f} % "
             f"for the clean arm at the same instants (excess {exs:+.2f} pp)"))
    aff = [w for w in sw if w["aff"]]
    out(f"  reported: {100.0 * sum(w['fl'] for w in aff) / len(aff):.1f} % "
        f"of the affected evaluations are flagged `~` (soft)")
    allsoft = fl_s = n_s = fl_c = n_c = 0
    for r in rs:
        for k, t in enumerate(S.EVAL_S):
            if t < 125 or any(h[0] / 1000.0 <= t < h[1] / 1000.0
                              for h in r["holes"]):
                continue
            n_s += 1
            fl_s += r["rec"]["soft"][k][4]
            fl_c += r["rec"][r["_clean"]][k][4]
    out(f"  reported: over whole gap sessions {100.0 * fl_s / n_s:.1f} % of "
        f"the windows flagged `~` (soft) vs {100.0 * fl_c / n_s:.1f} % "
        f"(same sessions without the gaps)")
    out("")
    res.update(B1=bool(b1), B2=bool(b2), B3=bool(b3), B4=bool(b4),
               B5=bool(b5a and b5b))
    return res


def held(out, rule):
    out(f"### HELD-OUT (seeds 4600000+ / 4700000+; {HELD_N} series per "
        f"set), frozen constants {rule}, keep_ref={KEEP_REF}")
    out("")
    a0 = ("clean", "reset", "soft")
    a1 = ("clean_art", "clean", "reset", "soft")
    rs0 = S.run("held2", HELD_N, a0)
    rs1 = S.run("held2", HELD_N, a1, art_rate=ART, seed_off=100000)
    c0 = S.run("held2", CTL_N, ("clean", "soft_nogap"), seed_off=200000,
               keep_all=True)
    c1 = S.run("held2", CTL_N, ("clean_art", "soft_nogap"), art_rate=ART,
               seed_off=300000, keep_all=True)
    for r in rs0 + c0:
        r["_clean"] = "clean"
    for r in rs1 + c1:
        r["_clean"] = "clean_art"
    # in the artifact set the reference of Delta is the artifact-free clean
    # series ("clean"); the artifact-bearing gap-free run is clean_art.
    res0 = held_set(out, rs0, c0, "No artifacts", rule)
    for r in rs1:
        r["_clean"] = "clean_art"
    res1 = held_set(out, rs1, c1, "2 % strap artifacts", rule)
    ok = all(res0.values()) and all(res1.values())
    out("DECISION: " + ("ADOPT (SOFT_GAP_ENABLED = true with the `~` flag)"
                        if ok else "DO NOT ADOPT (mode stays disabled)")
        + f"; no artifacts {res0}; artifacts {res1}")
    out("")
    return ok


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    out = Log("softgap2" if mode == "all" else f"softgap2_{mode}_scratch")
    rule = FROZEN_RULE
    if mode in ("all", "dev"):
        pick, keep = dev(out)
        if pick != FROZEN_RULE or keep != KEEP_REF:
            out(f"NOTE: dev selection {pick} / keep_ref={keep} differs "
                f"from FROZEN_RULE {FROZEN_RULE} / KEEP_REF={KEEP_REF}: "
                "update the constants before the held-out run")
    if mode in ("all", "held"):
        held(out, rule)
    out.save()


if __name__ == "__main__":
    main()
