#!/usr/bin/env python3
"""Compare a TrueAlpha1 watch recording against a reference RR recording.

    python3 scripts/compare_reference.py WATCH.fit REFERENCE.(csv|txt)
        [--offset-s auto|N] [--out report.md] [--json out.json]

WATCH.fit   FIT file written by the TrueAlpha1 data field (developer fields
            rr_ticks[6], rr_flag[6], alpha1, artifact_pct, transitional;
            rr_ticks holds the exact 1/1024 s ticks. Files of the builds
            before it have rr_ms[6] (whole ms) instead, and are read too).
REFERENCE   RR intervals recorded at the same time by another device or app
            (one RR per line, or time,rr columns; ms or s detected). The
            reference alpha1 is computed offline with the float64 research
            pipeline (research/dfa/dfa_ref.py), two ways:
              lt      offline Lipponen-Tarvainen-style correction of the
                      whole record (a reimplementation, NOT Kubios)
              causal  the causal corrector of SPEC.md (what the watch runs)

What it reports (see docs/REAL_WORLD_VALIDATION.md for the protocol):
time offset between the recordings, alpha1 agreement (Bland-Altman),
validity-gate agreement, beat-level artifact flags, threshold crossings and
the acceptance criteria fixed before looking at data.

Requires numpy and scipy; reading a FIT also needs fitdecode (the analyzer
virtualenv has all three:
analyzer/backend/.venv/bin/python scripts/compare_reference.py ...).

Passing these checks on synthetic data or on one recording does not validate
the physiology of alpha1 (see the caveat printed in every report).
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field

import numpy as np
from scipy import signal, stats

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "research", "dfa"))
import dfa_ref as D  # noqa: E402

GAP_S = 3.0              # a time hole longer than this splits a recording
WATCH_REC_TOL_S = 2.5    # max distance from a grid time to a watch record
MATCH_TOL_S = 0.15       # beat matching tolerance after alignment
ALPHA_THRESHOLDS = (0.75, 0.50)
# Reference gate for the offline LT pipeline: artifacts < 5 % of the window,
# the usual limit for offline HRV analysis (REPORT.md [R3]). The watch uses
# 3 %. The LT reimplementation also marks a few clean exercise beats
# (REPORT.md 5.2), which a 3 % limit would turn into false "invalid" windows.
LT_ART_MAX_PCT = 5.0

# Acceptance criteria. They are fixed in docs/REAL_WORLD_VALIDATION.md BEFORE
# any real data is looked at; do not edit them after seeing results.
CRITERIA = {
    "match_frac_min": 0.90,     # C0 beats matched after alignment
    "n_pairs_min": 30,          # C1/C2 minimum paired windows
    "bias_abs_max": 0.05,       # C1 |bias| of alpha1
    "loa_halfwidth_max": 0.15,  # C2 1.96 * SD of the difference
    "r_min": 0.70,              # C3 Pearson r (needs ref SD >= r_ref_sd_min)
    "r_ref_sd_min": 0.10,
    "gate_agree_min": 0.80,     # C4 gate agrees with the offline LT ref
    "gate_agree_causal_min": 0.95,  # C4 ... and with the float64 causal ref
    "flag_recall_min": 0.80,    # C5 reference-flagged beats the watch flags
    "flag_min_events": 20,      # C5 needs this many reference-flagged beats
    "hr_step_bpm": 5.0,         # C6 crossing within one HR step
}

CAVEAT = (
    "Passing these checks does not validate physiology. They compare two "
    "processing chains on the recordings supplied. Tests on synthetic data "
    "only show that the code does what it was written to do; one session "
    "from one person is n = 1; and a reference built from RR (not from an "
    "ECG you trust) can only show agreement with that reference, not "
    "correctness."
)


# ------------------------------------------------------------------ data
@dataclass
class Watch:
    beat_t: np.ndarray        # s, beat clock, end time of each raw beat
    rr: np.ndarray            # ms, raw beats as received from the strap
    flag: np.ndarray          # int, engine verdict per beat (0 = OK)
    a1_t: np.ndarray          # s, beat clock each record's alpha1 refers to
    a1: np.ndarray            # nan when the record says "not valid"
    art: np.ndarray           # artifact_pct, nan when -1
    trans: np.ndarray         # bool, transitional marker
    notes: list = field(default_factory=list)


@dataclass
class Ref:
    beat_t: np.ndarray        # s, end time of each beat
    rr: np.ndarray            # ms
    notes: list = field(default_factory=list)


# --------------------------------------------------------------- FIT file
def _as_list(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return list(v)
    return [v]


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return float("nan")
    return f if math.isfinite(f) else float("nan")


def _rr_slots(f):
    """The RR slots of one record, in ms. rr_ticks (field 11: the strap's
    1/1024 s ticks, exact; written by current builds in place of rr_ms) is
    preferred over the rounded rr_ms of older builds: ticks * 1000 / 1024 in
    float64 is the very float the watch's engine saw. rr_ms is used when
    rr_ticks is absent or its slot count differs. A slot of 0 (no beat
    / GAP) stays 0; an invalid one (None, 65535) becomes NaN. The reader
    skips both."""
    ms = _as_list(f.get("rr_ms"))
    tk = _as_list(f.get("rr_ticks"))
    if tk and (not ms or len(tk) == len(ms)):
        out = []
        for v in tk:
            k = _num(v)
            out.append(k * 1000.0 / 1024.0 if 0 <= k < 65535
                       else float("nan"))
        return out
    return ms


def read_watch_fit(src) -> Watch:
    """Read a TrueAlpha1 FIT (path or bytes).

    Beat clock: cumulative sum of the raw RR in file order. A GAP marker
    (rr_flag 6), or a hole in the record timestamps that the beats do not
    cover (pause, Smart Recording), re-anchors the clock on the record
    timestamps, as the analyzer does. Each record's alpha1 is placed on the
    beat clock with the median distance between record time and the newest
    beat the record carries.
    """
    try:
        import fitdecode
    except ImportError as exc:
        raise ValueError(
            "fitdecode is not installed; run this script with "
            "analyzer/backend/.venv/bin/python (or pip install fitdecode)"
        ) from exc

    fh = io.BytesIO(bytes(src)) if isinstance(src, (bytes, bytearray)) \
        else open(src, "rb")
    kw = {}
    if hasattr(fitdecode, "CrcCheck"):
        kw["check_crc"] = fitdecode.CrcCheck.WARN
    if hasattr(fitdecode, "ErrorHandling"):
        kw["error_handling"] = fitdecode.ErrorHandling.WARN
    frames = []
    try:
        for frame in fitdecode.FitReader(fh, **kw):
            if frame.frame_type != fitdecode.FIT_FRAME_DATAMESG:
                continue
            if frame.name == "record":
                frames.append({str(f.name).lower(): f.value
                               for f in frame.fields})
    except Exception as exc:  # noqa: BLE001 - report any decoder failure
        raise ValueError(f"cannot read FIT file: {exc}") from exc
    finally:
        fh.close()
    if not frames:
        raise ValueError("FIT file has no record messages")

    notes = []
    first_ts = next((f["timestamp"] for f in frames
                     if f.get("timestamp") is not None), None)
    beat_t, beat_rr, beat_fl = [], [], []
    rec_t, a1, art, trans = [], [], [], []
    deltas = []
    t_cur, pending_gap, last_emit_rec_t = 0.0, False, None
    prev_rec_t, n_holes, n_markers = None, 0, 0
    for i, f in enumerate(frames):
        ts = f.get("timestamp")
        t = (ts - first_ts).total_seconds() if (
            ts is not None and first_ts is not None) else float(i)
        rec_t.append(t)
        v = _num(f.get("alpha1"))
        a1.append(v if (math.isfinite(v) and v > 0) else float("nan"))
        v = _num(f.get("artifact_pct"))
        art.append(v if (math.isfinite(v) and v >= 0) else float("nan"))
        trans.append(bool(f.get("transitional") or 0))

        slots = _rr_slots(f)
        flags = _as_list(f.get("rr_flag"))
        covered = 0.0
        for j, raw in enumerate(slots):
            fl = int(flags[j]) if j < len(flags) and flags[j] is not None \
                else 0
            r = _num(raw)
            if fl != 6 and math.isfinite(r) and 0 < r < 65535:
                covered += r / 1000.0
        jump = (t - prev_rec_t) if prev_rec_t is not None else 0.0
        if jump > GAP_S and beat_rr and covered < jump - 1.5:
            if not pending_gap:
                n_holes += 1
            pending_gap = True
        prev_rec_t = t

        emitted = False
        for j, raw in enumerate(slots):
            fl = int(flags[j]) if j < len(flags) and flags[j] is not None \
                else 0
            if fl == 6:
                n_markers += 1
                if beat_rr:
                    pending_gap = True
                continue
            r = _num(raw)
            if not (math.isfinite(r) and 0 < r < 65535):
                continue
            rs = r / 1000.0
            if pending_gap:
                jmp = (t - last_emit_rec_t) if last_emit_rec_t is not None \
                    else rs
                t_cur += max(rs, jmp)
                pending_gap = False
            else:
                t_cur += rs
            beat_t.append(t_cur)
            beat_rr.append(r)
            beat_fl.append(fl)
            last_emit_rec_t = t
            emitted = True
        if emitted:
            deltas.append(t - t_cur)

    if not beat_rr:
        raise ValueError("FIT file has no rr_ms / rr_ticks beats (was "
                         "'write raw RR' enabled and the field recording?)")
    delta = float(np.median(deltas)) if deltas else 0.0
    rec_t = np.asarray(rec_t, float)
    if n_markers:
        notes.append(f"{n_markers} GAP marker(s) (flag 6) in the file")
    if n_holes:
        notes.append(f"{n_holes} recording hole(s) without a GAP marker "
                     "(pause or Smart Recording?); RR clock re-anchored")
    if n_holes > 5:
        notes.append("many holes: check Data Recording = Every Second")
    n_valid = int(np.isfinite(np.asarray(a1)).sum())
    if n_valid == 0:
        notes.append("no valid alpha1 value in the file")
    return Watch(np.asarray(beat_t, float), np.asarray(beat_rr, float),
                 np.asarray(beat_fl, int), rec_t - delta,
                 np.asarray(a1, float), np.asarray(art, float),
                 np.asarray(trans, bool), notes)


# ---------------------------------------------------------- reference RR
_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def _is_num(s):
    return bool(_NUM.match(s.strip()))


def _split(line, delim):
    if delim is None:
        return line.split()
    return [c.strip() for c in line.split(delim)]


def _pick_delim(line):
    for d in (";", "\t", ","):
        if d in line:
            return d
    return None


def read_reference(src) -> Ref:
    """Read RR intervals: one per line, or time,rr columns (header optional).

    RR in seconds is detected by its magnitude (median < 5). A time column
    (seconds or milliseconds, detected against the RR) gives the beat times
    and so any gaps; without one, times are the cumulative RR.
    """
    if isinstance(src, (bytes, bytearray)):
        text = bytes(src).decode("utf-8-sig", errors="replace")
    elif os.path.exists(str(src)):
        with open(src, "r", encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
    else:
        text = str(src)
    lines = [ln.strip() for ln in text.splitlines()
             if ln.strip() and not ln.strip().startswith("#")]
    if not lines:
        raise ValueError("reference file is empty")
    delim = _pick_delim(lines[0])
    first = _split(lines[0], delim)
    header = None
    if not all(_is_num(c) for c in first if c != ""):
        header = [c.lower() for c in first]
        lines = lines[1:]
    rows = [_split(ln, delim) for ln in lines]
    ncol = max((len(r) for r in rows), default=0)
    if ncol == 0:
        raise ValueError("reference file has no data rows")

    rr_col = t_col = None
    if header:
        for k, h in enumerate(header):
            if rr_col is None and re.search(
                    r"\brr\b|\brr[-_ (\[]|\bibi\b|\bnn\b", h):
                rr_col = k
        for k, h in enumerate(header):
            if k != rr_col and t_col is None and re.search(
                    r"time|^t$|^t[ (\[]", h):
                t_col = k
        if rr_col is None and ncol == 1:
            rr_col = 0
        if rr_col is None:
            raise ValueError(f"no RR column in header {header}")
    elif ncol == 1:
        rr_col = 0

    def col(k):
        out = []
        for r in rows:
            out.append(float(r[k]) if k < len(r) and _is_num(r[k])
                       else float("nan"))
        return np.asarray(out, float)

    if rr_col is None:      # headerless, several columns: try time, rr
        for tc, rc in ((0, 1), (1, 0)):
            if rc >= ncol:
                continue
            tv, rv = col(tc), col(rc)
            ok = np.isfinite(tv) & np.isfinite(rv)
            if ok.sum() > 5 and np.all(np.diff(tv[ok]) >= 0) and (
                    0.2 < np.median(rv[ok]) < 2.5
                    or 200 < np.median(rv[ok]) < 2500):
                t_col, rr_col = tc, rc
                break
        if rr_col is None:
            raise ValueError("cannot tell which column is RR; use a header "
                             "or one RR per line")
    rr = col(rr_col)
    t_raw = col(t_col) if t_col is not None else None
    pre_notes = []
    if t_raw is not None and np.isfinite(t_raw).mean() < 0.5:
        t_raw = None        # e.g. ISO date strings: not usable as seconds
        pre_notes.append("time column is not numeric; ignored, using "
                         "cumulative RR")
    keep = np.isfinite(rr) & (rr > 0)
    if t_raw is not None:
        keep &= np.isfinite(t_raw)
    rr = rr[keep]
    t_raw = t_raw[keep] if t_raw is not None else None
    if len(rr) < 20:
        raise ValueError(f"only {len(rr)} usable RR values in the reference")
    notes = list(pre_notes)
    med = float(np.median(rr))
    if med < 5.0:
        rr = rr * 1000.0
        notes.append("RR in seconds detected, converted to ms")
    elif not 200.0 <= med <= 3000.0:
        raise ValueError(f"median RR {med:.1f} is neither seconds nor ms")
    beat_t = np.cumsum(rr) / 1000.0
    if t_raw is not None and len(rr) > 2:
        dt = float(np.median(np.diff(t_raw)))
        m_ms = float(np.median(rr))
        if dt > 0 and abs(dt * 1000.0 / m_ms - 1.0) < 0.35:
            beat_t = t_raw - t_raw[0] + rr[0] / 1000.0
            notes.append("time column in seconds")
        elif dt > 0 and abs(dt / m_ms - 1.0) < 0.35:
            beat_t = (t_raw - t_raw[0]) / 1000.0 + rr[0] / 1000.0
            notes.append("time column in milliseconds")
        else:
            notes.append("time column does not look like beat times; "
                         "using cumulative RR instead")
        if np.any(np.diff(beat_t) <= 0):
            beat_t = np.cumsum(rr) / 1000.0
            notes.append("time column not increasing; using cumulative RR")
    return Ref(beat_t, rr, notes)


# -------------------------------------------------------------- utilities
def seg_bounds(beat_t, rr, gap_s=GAP_S):
    """Half-open index ranges of beats with no time hole longer than gap_s
    (a hole = beat time step minus the beat's own RR)."""
    n = len(rr)
    if n == 0:
        return []
    if n == 1:
        return [(0, 1)]
    jump = np.diff(beat_t) * 1000.0 - rr[1:]
    cuts = (np.flatnonzero(jump > gap_s * 1000.0) + 1).tolist()
    edges = [0] + cuts + [n]
    return list(zip(edges[:-1], edges[1:]))


def match_beats(wt, rt, tol=MATCH_TOL_S):
    """One-to-one matching of watch beat times to reference beat times
    (both on the reference clock). Returns index arrays (iw, ir)."""
    if len(wt) == 0 or len(rt) == 0:
        return np.zeros(0, int), np.zeros(0, int)
    pos = np.searchsorted(rt, wt)
    lo = np.clip(pos - 1, 0, len(rt) - 1)
    hi = np.clip(pos, 0, len(rt) - 1)
    pick = np.where(np.abs(rt[lo] - wt) <= np.abs(rt[hi] - wt), lo, hi)
    d = np.abs(rt[pick] - wt)
    iw = np.flatnonzero(d <= tol)
    order = np.argsort(d[iw], kind="stable")
    iw, ir = iw[order], pick[iw][order]
    _, first = np.unique(ir, return_index=True)
    iw, ir = iw[first], ir[first]
    o = np.argsort(iw)
    return iw[o], ir[o]


def _ihr_highpass(beat_t, rr, fs, hp_s=20.0):
    t0 = float(beat_t[0])
    n = int((beat_t[-1] - t0) * fs) + 1
    g = t0 + np.arange(n) / fs
    ihr = np.interp(g, beat_t, 60000.0 / rr)
    pos = np.searchsorted(beat_t, g)
    prev = beat_t[np.clip(pos - 1, 0, len(beat_t) - 1)]
    nxt = beat_t[np.clip(pos, 0, len(beat_t) - 1)]
    mask = np.minimum(np.abs(g - prev), np.abs(nxt - g)) <= GAP_S
    k = max(3, int(hp_s * fs))
    ker = np.ones(k) / k
    num = np.convolve(np.where(mask, ihr, 0.0), ker, "same")
    den = np.maximum(np.convolve(mask.astype(float), ker, "same"), 1e-9)
    return t0, np.where(mask, ihr - num / den, 0.0)


def _align_quality(wt, rt, offset, refine):
    """Refine `offset` by median beat residual and measure how many watch
    beats land within MATCH_TOL_S of a reference beat."""
    o = float(offset)
    for _ in range(3 if refine else 0):
        s = wt + o
        pos = np.searchsorted(rt, s)
        lo = np.clip(pos - 1, 0, len(rt) - 1)
        hi = np.clip(pos, 0, len(rt) - 1)
        near = np.where(np.abs(rt[lo] - s) <= np.abs(rt[hi] - s), rt[lo],
                        rt[hi])
        d = near - s
        sel = np.abs(d) <= 0.3
        if not sel.any():
            break
        o += float(np.median(d[sel]))
    s = wt + o
    inside = (s >= rt[0] - 1.0) & (s <= rt[-1] + 1.0)
    iw, ir = match_beats(s, rt)
    frac = float(len(iw) / max(int(inside.sum()), 1))
    drift = None
    if len(iw) >= 50:
        res = rt[ir] - s[iw]
        drift = float(np.polyfit(wt[iw], res, 1)[0] * 3600.0)
    return o, frac, drift


def estimate_offset(wt, wrr, rt, rrr, max_lag_s=600.0, fs=4.0):
    """Offset o (s) with reference_time = watch_time + o.

    Normalised cross-correlation of the high-passed instantaneous HR of both
    beat series (coarse, 1/fs s), then refinement on the median residual of
    nearest-beat matching (sub-second). Quality: correlation peak, margin to
    the best peak more than 10 s away, share of watch beats matched.
    """
    if len(wt) < 30 or len(rt) < 30:
        raise ValueError("not enough beats to estimate the time offset")
    a0, a = _ihr_highpass(wt, wrr, fs)
    b0, b = _ihr_highpass(rt, rrr, fs)
    c = signal.correlate(b, a, mode="full", method="fft")
    lags = np.arange(-(len(a) - 1), len(b))
    min_ov = int(min(120.0 * fs, 0.5 * min(len(a), len(b))))
    i0 = np.maximum(0, -lags)
    i1 = np.minimum(len(a), len(b) - lags)
    ov = i1 - i0
    ok = ov >= max(min_ov, 8)
    ca = np.concatenate([[0.0], np.cumsum(a * a)])
    cb = np.concatenate([[0.0], np.cumsum(b * b)])
    lg, i0o, i1o = lags[ok], i0[ok], i1[ok]
    sa = ca[i1o] - ca[i0o]
    sb = cb[i1o + lg] - cb[i0o + lg]
    ncc = c[ok] / np.sqrt(np.maximum(sa * sb, 1e-12))
    offs = (b0 - a0) + lg / fs
    allowed = np.abs(offs) <= max_lag_s
    if not allowed.any():
        raise ValueError("recordings do not overlap within max-lag")
    ncc_a, offs_a = ncc[allowed], offs[allowed]
    k = int(np.argmax(ncc_a))
    peak = float(ncc_a[k])
    far = np.abs(offs_a - offs_a[k]) > 10.0
    second = float(ncc_a[far].max()) if far.any() else float("nan")
    o, frac, drift = _align_quality(wt, rt, offs_a[k], True)
    good = frac >= CRITERIA["match_frac_min"] and peak >= 0.3
    return {"offset_s": o, "mode": "auto", "coarse_offset_s": float(offs_a[k]),
            "ncc_peak": peak, "ncc_second_peak": second,
            "match_frac": frac, "drift_s_per_h": drift,
            "quality": "good" if good else "weak"}


# ----------------------------------------------------- reference alpha1
_TR = D.Pipeline()      # only its transitional() rule is used


def _gate(x, f, elapsed_ms, art_max):
    """Gate + alpha1 on one corrected window, as Pipeline.evaluate() but
    with the artifact limit (% of corrected beats) as a parameter."""
    g = D.Gate
    n = len(x)
    nf = int(np.sum(np.asarray(f) != 0))
    art = 100.0 * nf / n if n else 100.0
    run = best = 0
    for v in f:
        run = run + 1 if v != 0 else 0
        best = max(best, run)
    tr = bool(_TR.transitional(list(x)))
    if elapsed_ms < g.W_MS:
        return None, "warmup", art, tr
    if n < g.N_MIN:
        return None, "few_beats", art, tr
    if art >= art_max:
        return None, "artifacts", art, tr
    if best > g.RUN_MAX:
        return None, "burst", art, tr
    a = D.dfa_alpha1(np.asarray(x, float), sp_lambda=500.0)
    if not math.isfinite(a):
        return None, "degenerate", art, tr
    return float(a), "ok", art, tr


def _empty_series(n):
    return {"alpha": np.full(n, np.nan), "art": np.full(n, np.nan),
            "trans": np.zeros(n, bool),
            "reason": np.array(["nodata"] * n, dtype=object)}


def _fill(out, k, res):
    a, reason, art, tr = res
    out["alpha"][k] = np.nan if a is None else a
    out["art"][k], out["trans"][k], out["reason"][k] = art, tr, reason


def reference_series(beat_t, rr, grid, method):
    """Reference alpha1 at each grid time (reference clock).

    method 'lt': per continuous segment, offline Lipponen-Tarvainen-style
    correction of the whole segment, then the 120 s window that ends at the
    grid time, gated like the watch. method 'causal': the SPEC.md causal
    pipeline fed beat by beat up to each grid time.
    """
    out = _empty_series(len(grid))
    segs = seg_bounds(beat_t, rr)
    if segs:
        lo, hi = beat_t[0], beat_t[-1]
        out["reason"][(grid >= lo) & (grid <= hi + GAP_S)] = "gap"
    for i0, i1 in segs:
        if i1 - i0 < 8:
            continue
        s_rr = rr[i0:i1]
        t_first = beat_t[i0]
        if method == "lt":
            x, fl, _ = D.lt_correct(s_rr)
            fl = np.asarray(fl) != 0
            if len(fl) != len(x):
                fl = np.zeros(len(x), bool)
            t_start = t_first - s_rr[0] / 1000.0
            cs0 = np.concatenate([[0.0], np.cumsum(x)])
            tc = t_start + cs0[1:] / 1000.0
            for k, g in enumerate(grid):
                if g < tc[0] or g > tc[-1] + GAP_S:
                    continue
                j = int(np.searchsorted(tc, g, side="right"))
                s = int(np.searchsorted(cs0, cs0[j] - D.Gate.W_MS,
                                        side="left"))
                _fill(out, k, _gate(x[s:j], fl[s:j], cs0[j],
                                    LT_ART_MAX_PCT))
        else:
            pipe, fed = D.Pipeline(), i0
            for k, g in enumerate(grid):
                if g < t_first or g > beat_t[i1 - 1] + GAP_S:
                    continue
                while fed < i1 and beat_t[fed] <= g:
                    pipe.add_beat(rr[fed])
                    fed += 1
                a, reason, _n, art, tr = pipe.evaluate()
                _fill(out, k, (a, reason, art, tr))
    return out


def reference_beat_flags(rr, beat_t):
    """Per raw beat: flagged by the offline LT detector (first pass), the
    same restricted to gross beats (more than the watch's own minimum
    tolerance TAU_MIN away from the median of the 11 neighbours, so the
    watch is not penalised for beats it is designed to accept), and the
    causal corrector."""
    lt = np.zeros(len(rr), bool)
    gross = np.zeros(len(rr), bool)
    ca = np.zeros(len(rr), bool)
    tau = D.Params().TAU_MIN
    for i0, i1 in seg_bounds(beat_t, rr):
        seg = rr[i0:i1]
        if len(seg) < 8:
            continue
        pad = np.pad(seg, 5, mode="edge")
        med = np.median(np.lib.stride_tricks.sliding_window_view(pad, 11),
                        axis=1)
        for i in D.lt_detect(seg):
            lt[i0 + i] = True
            gross[i0 + i] = abs(seg[i] - med[i]) > tau * med[i]
        c = D.Corrector()
        for v in seg:
            c.feed(v)
        c.flush()
        ca[i0:i1] = np.asarray(c.raw_flags) != 0
    return lt, gross, ca


# -------------------------------------------------------------- statistics
def paired_stats(w, r):
    w, r = np.asarray(w, float), np.asarray(r, float)
    n = len(w)
    out = {"n": n, "bias": None, "sd": None, "loa_low": None,
           "loa_high": None, "rmse": None, "pearson": None,
           "spearman": None}
    if n < 2:
        return out
    d = w - r
    out["bias"] = float(d.mean())
    out["sd"] = float(d.std(ddof=1))
    out["loa_low"] = out["bias"] - 1.96 * out["sd"]
    out["loa_high"] = out["bias"] + 1.96 * out["sd"]
    out["rmse"] = float(np.sqrt(np.mean(d * d)))
    if n >= 3 and w.std() > 0 and r.std() > 0:
        out["pearson"] = float(np.corrcoef(w, r)[0, 1])
        out["spearman"] = float(stats.spearmanr(w, r)[0])
    return out


def downward_crossings(t, a, thr, hyst=0.02, persist=3):
    """Times where alpha1 falls below thr for `persist` consecutive valid
    grid points after having been above thr + hyst. NaN breaks a run."""
    ev, armed, run, start = [], False, 0, None
    for ti, ai in zip(t, a):
        if not math.isfinite(ai):
            run, start = 0, None
            continue
        if ai >= thr + hyst:
            armed, run, start = True, 0, None
        elif ai < thr:
            if armed:
                if run == 0:
                    start = ti
                run += 1
                if run >= persist:
                    ev.append(float(start))
                    armed, run, start = False, 0, None
        else:
            run, start = 0, None
    return ev


def _hr_at(rt, rr, t, half=15.0):
    m = (rt >= t - half) & (rt <= t + half)
    if not m.any():
        return float("nan")
    return float(np.median(60000.0 / rr[m]))


def crossing_agreement(grid, wa, ra, ref, thr, max_dt=120.0):
    """Match downward crossings of the watch series to the reference's.
    Times are on the reference clock."""
    cw = downward_crossings(grid, wa, thr)
    cr = downward_crossings(grid, ra, thr)
    pairs, used = [], set()
    for tw in cw:
        best = None
        for j, tr_ in enumerate(cr):
            if j in used:
                continue
            if abs(tr_ - tw) <= max_dt and (
                    best is None or abs(tr_ - tw) < abs(cr[best] - tw)):
                best = j
        if best is not None:
            used.add(best)
            tr_ = cr[best]
            pairs.append({"t_watch_s": tw, "t_ref_s": tr_,
                          "dt_s": tw - tr_,
                          "hr_watch": _hr_at(ref.beat_t, ref.rr, tw),
                          "hr_ref": _hr_at(ref.beat_t, ref.rr, tr_)})
    dts = [abs(p["dt_s"]) for p in pairs]
    dhr = [abs(p["hr_watch"] - p["hr_ref"]) for p in pairs
           if math.isfinite(p["hr_watch"]) and math.isfinite(p["hr_ref"])]
    return {"threshold": thr, "n_watch": len(cw), "n_ref": len(cr),
            "n_matched": len(pairs), "pairs": pairs,
            "median_abs_dt_s": float(np.median(dts)) if dts else None,
            "median_abs_dhr_bpm": float(np.median(dhr)) if dhr else None}


def flag_agreement(wf, rf):
    """Counts of watch flags (wf) against reference flags (rf) on matched
    beats, strict and with +-1 beat tolerance."""
    wf, rf = np.asarray(wf, bool), np.asarray(rf, bool)
    k = np.ones(3)
    wd = np.convolve(wf.astype(float), k, "same") > 0
    rd = np.convolve(rf.astype(float), k, "same") > 0
    tp = int(np.sum(wf & rf))
    fp = int(np.sum(wf & ~rf))
    fn = int(np.sum(~wf & rf))
    tn = int(np.sum(~wf & ~rf))

    def ratio(a, b):
        return float(a / b) if b else None
    return {"n_beats": int(len(wf)), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "watch_flagged": int(wf.sum()), "ref_flagged": int(rf.sum()),
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "precision_tol1": ratio(int(np.sum(wf & rd)), int(wf.sum())),
            "recall_tol1": ratio(int(np.sum(rf & wd)), int(rf.sum()))}


def _gate_block(wv, rv, include):
    w, r = wv[include], rv[include]
    a = int(np.sum(w & r))
    b = int(np.sum(w & ~r))     # watch valid, reference invalid
    c = int(np.sum(~w & r))     # watch invalid, reference valid
    d = int(np.sum(~w & ~r))
    n = a + b + c + d
    agree = (a + d) / n if n else None
    kappa = None
    if n:
        pe = ((a + b) * (a + c) + (c + d) * (b + d)) / (n * n)
        kappa = (agree - pe) / (1 - pe) if pe < 1 else None
    return {"n": n, "both_valid": a, "watch_only": b, "ref_only": c,
            "both_invalid": d, "agreement": agree, "kappa": kappa,
            "false_accept": (b / (a + b)) if (a + b) else None}


# ------------------------------------------------------------- comparison
def _method_block(grid, ref, ser, wv_alpha, w_valid, w_trans, have):
    r_alpha = ser["alpha"]
    r_valid = np.isfinite(r_alpha)
    include = have & ~((ser["reason"] == "warmup") & ~w_valid)
    both = have & w_valid & r_valid & ~w_trans & ~ser["trans"]
    st = paired_stats(wv_alpha[both], r_alpha[both])
    st["n_valid_watch"] = int((have & w_valid).sum())
    st["n_valid_ref"] = int((have & r_valid).sum())
    st["ref_sd"] = float(np.std(r_alpha[both], ddof=1)) \
        if both.sum() > 2 else None
    wa = np.where(have & w_valid, wv_alpha, np.nan)
    cross = [crossing_agreement(grid, wa, r_alpha, ref, thr)
             for thr in ALPHA_THRESHOLDS]
    return {"stats": st, "gate": _gate_block(have & w_valid, r_valid,
                                             include),
            "crossings": cross,
            "_both": both}


def compare(watch: Watch, ref: Ref, offset="auto", grid_s=5.0,
            max_lag_s=600.0):
    """Core comparison on arrays. Returns a dict (keys starting with '_'
    hold numpy arrays and are not written to JSON)."""
    notes = list(watch.notes) + list(ref.notes)
    if offset in (None, "auto"):
        al = estimate_offset(watch.beat_t, watch.rr, ref.beat_t, ref.rr,
                             max_lag_s)
    else:
        o, frac, drift = _align_quality(watch.beat_t, ref.beat_t,
                                        float(offset), False)
        al = {"offset_s": o, "mode": "manual", "ncc_peak": None,
              "ncc_second_peak": None, "match_frac": frac,
              "drift_s_per_h": drift,
              "quality": "good" if frac >= CRITERIA["match_frac_min"]
              else "weak"}
    o = al["offset_s"]
    wt_ref = watch.beat_t + o
    iw, ir = match_beats(wt_ref, ref.beat_t)

    g0 = max(ref.beat_t[0], watch.a1_t[0] + o)
    g1 = min(ref.beat_t[-1], watch.a1_t[-1] + o)
    if g1 - g0 < 60.0:
        raise ValueError("recordings overlap less than 60 s after alignment")
    grid = g0 + grid_s * np.arange(int((g1 - g0) / grid_s) + 1)
    tau = grid - o
    idx = np.searchsorted(watch.a1_t, tau, side="right") - 1
    idx_c = np.clip(idx, 0, len(watch.a1_t) - 1)
    have = (idx >= 0) & (tau - watch.a1_t[idx_c] <= WATCH_REC_TOL_S)
    w_alpha = watch.a1[idx_c]
    w_valid = have & np.isfinite(w_alpha)
    w_trans = have & watch.trans[idx_c]

    methods, arrays = {}, {}
    for name in ("lt", "causal"):
        ser = reference_series(ref.beat_t, ref.rr, grid, name)
        blk = _method_block(grid, ref, ser, w_alpha, w_valid, w_trans, have)
        arrays[name] = {"series": ser, "both": blk.pop("_both")}
        methods[name] = blk

    f_lt, f_gross, f_ca = reference_beat_flags(ref.rr, ref.beat_t)
    wf = watch.flag[iw] != 0
    flags = {"n_watch_beats": int(len(watch.rr)),
             "n_matched": int(len(iw)),
             "vs_lt": flag_agreement(wf, f_lt[ir]),
             "vs_lt_gross": flag_agreement(wf, f_gross[ir]),
             "vs_causal": flag_agreement(wf, f_ca[ir])}

    n_ind = float(np.sum(arrays["lt"]["both"]) * grid_s
                  / (D.Gate.W_MS / 1000.0))
    res = {
        "alignment": al,
        "grid_s": grid_s,
        "n_grid": int(len(grid)),
        "overlap_s": float(g1 - g0),
        "n_independent_windows_approx": n_ind,
        "watch": {"n_beats": int(len(watch.rr)),
                  "n_records_alpha": int(np.isfinite(watch.a1).sum())},
        "reference": {"n_beats": int(len(ref.rr))},
        "methods": methods,
        "flags": flags,
        "notes": notes,
        "_grid": grid, "_arrays": arrays,
        "_watch_alpha": np.where(w_valid, w_alpha, np.nan),
    }
    res["criteria"] = evaluate_criteria(res)
    return res


# -------------------------------------------------------------- criteria
def _crit(cid, text, value, thr, status):
    return {"id": cid, "text": text, "value": value, "threshold": thr,
            "status": status}


def evaluate_criteria(res):
    C = CRITERIA
    lt = res["methods"]["lt"]
    st = lt["stats"]
    out = []

    mf = res["alignment"]["match_frac"]
    out.append(_crit("C0", "Beats matched after time alignment (share of "
                     "watch beats within 150 ms of a reference beat)",
                     mf, f">= {C['match_frac_min']}",
                     "PASS" if mf >= C["match_frac_min"] else "FAIL"))

    enough = st["n"] >= C["n_pairs_min"]
    na = f"N/A (< {C['n_pairs_min']} paired windows)"
    out.append(_crit("C1", "Bias of alpha1 (watch - offline reference), "
                     "valid non-transitional windows",
                     st["bias"], f"abs(bias) <= {C['bias_abs_max']}",
                     (("PASS" if abs(st["bias"]) <= C["bias_abs_max"]
                       else "FAIL") if enough else na)))
    hw = 1.96 * st["sd"] if st["sd"] is not None else None
    out.append(_crit("C2", "Half-width of the 95 % limits of agreement "
                     "(1.96 SD of the difference)",
                     hw, f"<= {C['loa_halfwidth_max']}",
                     (("PASS" if hw <= C["loa_halfwidth_max"] else "FAIL")
                      if enough and hw is not None else na)))
    r = st["pearson"]
    if (enough and r is not None and st["ref_sd"] is not None
            and st["ref_sd"] >= C["r_ref_sd_min"]):
        s3 = "PASS" if r >= C["r_min"] else "FAIL"
    else:
        s3 = (f"N/A (needs >= {C['n_pairs_min']} windows and reference SD "
              f">= {C['r_ref_sd_min']})")
    out.append(_crit("C3", "Pearson r watch vs offline reference", r,
                     f">= {C['r_min']}", s3))

    g = lt["gate"]
    gc = res["methods"]["causal"]["gate"]
    if (g["n"] >= C["n_pairs_min"] and g["agreement"] is not None
            and gc["agreement"] is not None):
        ok = (g["agreement"] >= C["gate_agree_min"]
              and gc["agreement"] >= C["gate_agree_causal_min"])
        s4 = "PASS" if ok else "FAIL"
    else:
        s4 = "N/A (too few windows)"
    out.append(_crit("C4", "Validity-gate agreement (watch valid vs "
                     "reference valid) with the offline LT reference and "
                     "with the float64 causal pipeline run on the "
                     "reference beats",
                     {"lt": g["agreement"], "causal": gc["agreement"]},
                     f"lt >= {C['gate_agree_min']} and causal >= "
                     f"{C['gate_agree_causal_min']}", s4))

    fl = res["flags"]["vs_lt_gross"]
    if fl["ref_flagged"] >= C["flag_min_events"] and \
            fl["recall_tol1"] is not None:
        s5 = "PASS" if fl["recall_tol1"] >= C["flag_recall_min"] else "FAIL"
    else:
        s5 = f"N/A (< {C['flag_min_events']} gross reference-flagged beats)"
    out.append(_crit("C5", "Recall (+-1 beat) of the beats the offline LT "
                     "detector flags and that deviate > 15 % from their "
                     "neighbours, by the watch verdicts",
                     fl["recall_tol1"], f">= {C['flag_recall_min']}", s5))

    for cx in lt["crossings"]:
        v = cx["median_abs_dhr_bpm"]
        if cx["n_matched"] == 0:
            s6 = ("N/A (no crossing in either series)"
                  if cx["n_watch"] == 0 and cx["n_ref"] == 0
                  else "FAIL (crossing seen in only one series)")
        else:
            s6 = "PASS" if v is not None and v <= C["hr_step_bpm"] else "FAIL"
        out.append(_crit(
            f"C6@{cx['threshold']:.2f}",
            f"HR at the alpha1 = {cx['threshold']:.2f} downward crossing, "
            "median absolute difference watch vs reference",
            v, f"<= {C['hr_step_bpm']} bpm (one step)", s6))
    return out


def verdict(criteria):
    st = [c["status"] for c in criteria]
    if any(s.startswith("FAIL") for s in st):
        return "FAIL"
    core = [c["status"] for c in criteria if c["id"] in ("C0", "C1", "C2")]
    if all(s == "PASS" for s in core):
        return "PASS (criteria evaluated; N/A items are not evidence)"
    return "INCOMPLETE (core criteria C0-C2 could not be evaluated)"


# ----------------------------------------------------------------- report
def _f(x, nd=3):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "n/a"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    return f"{x:.{nd}f}"


def _pct(x):
    return "n/a" if x is None else f"{100.0 * x:.1f} %"


def _value(v):
    if isinstance(v, dict):
        return ", ".join(f"{k} {_f(x)}" for k, x in v.items())
    return _f(v)


def render_markdown(res, watch_name="WATCH.fit", ref_name="REFERENCE"):
    al = res["alignment"]
    L = ["# TrueAlpha1: comparison with a reference recording", "",
         f"- Watch file: `{watch_name}` ({res['watch']['n_beats']} beats, "
         f"{res['watch']['n_records_alpha']} records with a valid alpha1)",
         f"- Reference: `{ref_name}` ({res['reference']['n_beats']} beats)",
         f"- Grid: one alpha1 per {_f(res['grid_s'], 0)} s on the reference "
         f"clock, {res['n_grid']} grid times, overlap "
         f"{_f(res['overlap_s'], 0)} s", ""]
    L += ["> " + CAVEAT, ""]

    L += ["## 1. Time alignment", "",
          f"- Offset (reference time = watch time + offset): "
          f"**{_f(al['offset_s'], 2)} s** ({al['mode']})",
          f"- Quality: **{al['quality']}**; watch beats matched within "
          f"150 ms: {_pct(al['match_frac'])}"]
    if al["mode"] == "auto":
        L.append(f"- Correlation peak {_f(al['ncc_peak'])}, best peak more "
                 f"than 10 s away {_f(al['ncc_second_peak'])}, coarse "
                 f"estimate {_f(al['coarse_offset_s'], 2)} s")
    L.append("- Clock drift between recordings: "
             + (f"{_f(al['drift_s_per_h'], 2)} s/h"
                if al["drift_s_per_h"] is not None
                else "n/a (fewer than 50 matched beats)"))
    L += ["- The watch shows alpha1 with a delay by design (5 beats of "
          "lookahead for the verdicts and one evaluation every 10 s): "
          "about 2 to 12 s. It is not corrected here and adds to the "
          "crossing time differences.", ""]

    names = {"lt": "offline Lipponen-Tarvainen-style correction (primary)",
             "causal": "causal corrector of SPEC.md (diagnostic)"}
    L += ["## 2. alpha1: watch vs reference", "",
          "Only windows where both are valid and neither is marked "
          "transitional. Consecutive 5 s windows overlap by 96 %: the "
          f"{res['methods']['lt']['stats']['n']} paired windows are not "
          "independent. Roughly "
          f"{_f(res['n_independent_windows_approx'], 1)} non-overlapping "
          "120 s windows' worth of data.", "",
          "| Reference pipeline | n | bias | SD diff | LoA low | LoA high "
          "| RMSE | Pearson | Spearman |", "|---|---:|---:|---:|---:|---:|"
          "---:|---:|---:|"]
    for k in ("lt", "causal"):
        s = res["methods"][k]["stats"]
        L.append(f"| {names[k]} | {s['n']} | {_f(s['bias'])} | "
                 f"{_f(s['sd'])} | {_f(s['loa_low'])} | "
                 f"{_f(s['loa_high'])} | {_f(s['rmse'])} | "
                 f"{_f(s['pearson'])} | {_f(s['spearman'])} |")
    L.append("")
    for k in ("lt", "causal"):
        s = res["methods"][k]["stats"]
        if s["n"] < 2:
            L.append(f"- {k}: not computable, fewer than 2 paired windows "
                     f"(watch valid {s['n_valid_watch']}, reference valid "
                     f"{s['n_valid_ref']} of the windows with a watch "
                     "record).")
    L.append("")

    L += ["## 3. Validity gate", "",
          "Windows with a watch record, excluding those where the "
          "reference is still in warm-up and the watch shows nothing. "
          "The watch gate is artifacts < 3 %; the offline LT reference "
          f"uses < {LT_ART_MAX_PCT:g} % (usual offline limit), so windows "
          "between 3 and 5 % are expected as *reference only*; the "
          "causal reference uses the watch's own 3 %.", "",
          "| Reference pipeline | n | both valid | watch only | reference "
          "only | both invalid | agreement | kappa | false accept |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k in ("lt", "causal"):
        g = res["methods"][k]["gate"]
        L.append(f"| {k} | {g['n']} | {g['both_valid']} | "
                 f"{g['watch_only']} | {g['ref_only']} | "
                 f"{g['both_invalid']} | {_pct(g['agreement'])} | "
                 f"{_f(g['kappa'])} | {_pct(g['false_accept'])} |")
    L += ["", "*watch only* = the watch shows a value and the reference "
          "gate does not. *reference only* = the reverse.", ""]

    fl = res["flags"]
    L += ["## 4. Beat-level artifact verdicts", "",
          f"{fl['n_matched']} of {fl['n_watch_beats']} watch beats matched "
          "to a reference beat (one to one, 150 ms). Watch verdict = "
          "`rr_flag` not 0. Strict = same beat index; tol1 = within one "
          "beat (a pair of beats is flagged together or in part).", "",
          "| Reference detector | watch flagged | ref flagged | TP | FP | FN "
          "| precision | recall | precision tol1 | recall tol1 |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, nm in (("vs_lt", "offline LT detector (first pass)"),
                  ("vs_lt_gross", "same, only beats > 15 % off their "
                   "neighbours (criterion C5)"),
                  ("vs_causal", "causal corrector in float64")):
        a = fl[k]
        L.append(f"| {nm} | {a['watch_flagged']} | {a['ref_flagged']} | "
                 f"{a['tp']} | {a['fp']} | {a['fn']} | "
                 f"{_f(a['precision'])} | {_f(a['recall'])} | "
                 f"{_f(a['precision_tol1'])} | {_f(a['recall_tol1'])} |")
    L += ["", "The causal row should agree almost exactly when both "
          "recorders saw the same beats (it checks the port, not the "
          "physiology). The LT rows are the independent reference. The "
          "LT detector also marks some clean exercise beats "
          "(`research/dfa/REPORT.md` 5.2), which lowers precision and "
          "recall in the first row; the second row leaves out the beats "
          "the watch is designed to accept (tolerance floor 15 %).", ""]

    L += ["## 5. Threshold crossings (downward)", "",
          "A crossing = alpha1 below the threshold for 3 consecutive valid "
          "grid points after being 0.02 above it. Each series uses its own "
          "valid windows.", "",
          "| Reference pipeline | threshold | watch | reference | matched "
          "| median abs time diff (s) | median abs HR diff (bpm) |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for k in ("lt", "causal"):
        for cx in res["methods"][k]["crossings"]:
            L.append(f"| {k} | {cx['threshold']:.2f} | {cx['n_watch']} | "
                     f"{cx['n_ref']} | {cx['n_matched']} | "
                     f"{_f(cx['median_abs_dt_s'], 1)} | "
                     f"{_f(cx['median_abs_dhr_bpm'], 1)} |")
    L.append("")

    L += ["## 6. Acceptance criteria (fixed before looking at data)", "",
          "Evaluated against the offline LT reference. See "
          "`docs/REAL_WORLD_VALIDATION.md`.", "",
          "| id | criterion | value | threshold | result |",
          "|---|---|---:|---|---|"]
    for c in res["criteria"]:
        L.append(f"| {c['id']} | {c['text']} | {_value(c['value'])} | "
                 f"{c['threshold']} | **{c['status']}** |")
    L += ["", f"**Overall: {verdict(res['criteria'])}**", ""]
    if res["notes"]:
        L += ["## Notes", ""] + [f"- {n}" for n in res["notes"]] + [""]
    L += ["---", CAVEAT, ""]
    return "\n".join(L)


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()
                if not str(k).startswith("_")}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if math.isfinite(o) else None
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def to_json(res):
    out = _clean(res)
    out["verdict"] = verdict(res["criteria"])
    out["criteria_thresholds"] = dict(CRITERIA)
    out["caveat"] = CAVEAT
    return json.dumps(out, indent=2)


# -------------------------------------------------------------------- CLI
def run(watch_path, ref_path, offset="auto", out=None, json_path=None,
        max_lag_s=600.0):
    watch = read_watch_fit(watch_path)
    ref = read_reference(ref_path)
    res = compare(watch, ref, offset, max_lag_s=max_lag_s)
    md = render_markdown(res, os.path.basename(str(watch_path)),
                         os.path.basename(str(ref_path)))
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(md)
    if json_path:
        with open(json_path, "w", encoding="utf-8") as fh:
            fh.write(to_json(res))
    return res, md


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Compare a TrueAlpha1 FIT with a reference RR file.")
    ap.add_argument("watch", help="TrueAlpha1 .fit file")
    ap.add_argument("reference", help="reference RR file (.csv or .txt)")
    ap.add_argument("--offset-s", default="auto",
                    help="auto (default) or seconds to add to watch times "
                    "to get reference times")
    ap.add_argument("--max-lag-s", type=float, default=600.0,
                    help="largest offset searched (default 600)")
    ap.add_argument("--out", help="write the Markdown report here")
    ap.add_argument("--json", help="write the results as JSON here")
    a = ap.parse_args(argv)
    off = "auto" if a.offset_s == "auto" else float(a.offset_s)
    try:
        res, md = run(a.watch, a.reference, off, a.out, a.json, a.max_lag_s)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
