"""Float64 reference implementation of the TrueAlpha1 DFA alpha1 pipeline.

Contents
- dfa_f2 / dfa_alpha1: DFA-1 (Peng et al. 1994/1995) on a RR series,
  vectorised, non-overlapping boxes from the start (optionally also from
  the end).
- dfa_naive: independent loop implementation (np.polyfit per box, explicit
  residuals) used only as a cross-check.
- sp_detrend: smoothness-priors detrending (Tarvainen et al. 2002),
  O(N) banded solver.
- Corrector: the causal, one-pass, bounded-memory artifact detector and
  corrector specified in SPEC.md (float64 version of the watch algorithm).
- Pipeline: streaming window + gate + alpha1 evaluation exactly as SPEC.md,
  in float64 (dfa_f32.py is the independent float32 port).
- lt_correct: offline, non-causal Lipponen-Tarvainen-style correction
  (reimplemented from the published description; NOT Kubios itself).
- delete_flagged / interp_flagged: naive strategies (b) and (c).
"""
import math

import numpy as np
from scipy.linalg import solveh_banded
from scipy.signal import medfilt

SCALES = np.arange(4, 17)          # n = 4..16 beats, all 13 integers


# ---------------------------------------------------------------- DFA core
def dfa_f2(x, scales=SCALES, both_ends=False):
    """Mean squared residual F^2(n) per scale (DFA-1).

    profile y_k = sum_{i<=k} (x_i - mean(x)), k = 1..N (no leading zero).
    Boxes: floor(N/n) non-overlapping boxes from the start; with
    both_ends=True the same number of boxes is also laid from the end
    (Kantelhardt-style 2*floor(N/n) boxes).
    """
    x = np.asarray(x, dtype=np.float64)
    y = np.cumsum(x - x.mean())
    N = len(y)
    out = np.full(len(scales), np.nan)
    for k, n in enumerate(scales):
        n = int(n)
        nb = N // n
        if nb < 1:
            continue
        Y = y[:nb * n].reshape(nb, n)
        if both_ends:
            Y = np.vstack([Y, y[N - nb * n:].reshape(nb, n)])
        xc = np.arange(n) - (n - 1) / 2.0
        sxx = n * (n * n - 1) / 12.0
        d = Y - Y.mean(axis=1, keepdims=True)
        sxy = d @ xc
        syy = (d * d).sum(axis=1)
        res = np.maximum(syy - sxy * sxy / sxx, 0.0)
        out[k] = res.sum() / Y.size
    return out


def slope_weights(scales=SCALES):
    """w_n such that alpha = sum w_n * ln F(n) (least-squares slope)."""
    lx = np.log(np.asarray(scales, dtype=np.float64))
    d = lx - lx.mean()
    return d / (d * d).sum()


W64 = slope_weights()


MS_MIN = 1e-6     # ms^2; F^2(n) below this -> degenerate window (SPEC 7)


def alpha_from_f2(f2, scales=SCALES):
    if not np.all(np.isfinite(f2)) or np.any(f2 <= MS_MIN):
        return float("nan")
    w = slope_weights(scales)
    return float(0.5 * np.dot(w, np.log(f2)))


def dfa_alpha1(x, scales=SCALES, both_ends=False, sp_lambda=None):
    x = np.asarray(x, dtype=np.float64)
    if sp_lambda:
        x = sp_detrend(x, sp_lambda)
    return alpha_from_f2(dfa_f2(x, scales, both_ends), scales)


def dfa_naive(x, scales=SCALES):
    """Independent cross-check: explicit loops, np.polyfit per box,
    explicit residuals, log10 + np.polyfit for the slope."""
    x = [float(v) for v in x]
    mu = sum(x) / len(x)
    y, acc = [], 0.0
    for v in x:
        acc += v - mu
        y.append(acc)
    logn, logf = [], []
    for n in scales:
        n = int(n)
        ss, cnt = 0.0, 0
        for b in range(len(y) // n):
            seg = np.array(y[b * n:(b + 1) * n])
            t = np.arange(1, n + 1, dtype=float)
            p = np.polyfit(t, seg, 1)
            r = seg - np.polyval(p, t)
            ss += float((r * r).sum())
            cnt += n
        logn.append(math.log10(n))
        logf.append(math.log10(math.sqrt(ss / cnt)))
    return float(np.polyfit(logn, logf, 1)[0])


# ------------------------------------------------- smoothness priors (SP)
def sp_detrend(z, lam=500.0):
    """z - (I + lam^2 D2'D2)^-1 z, Tarvainen et al. 2002 (lambda squared,
    as in the authors' formula reproduced in public ports). Pentadiagonal
    SPD system solved with a banded Cholesky (O(N))."""
    z = np.asarray(z, dtype=np.float64)
    N = len(z)
    if N < 3:
        return z - z.mean()
    mu = lam * lam
    # D2'D2 is symmetric pentadiagonal; build its upper bands.
    main = np.full(N, 6.0)
    main[0] = main[-1] = 1.0
    main[1] = main[-2] = 5.0
    off1 = np.full(N - 1, -4.0)
    off1[0] = off1[-1] = -2.0
    off2 = np.ones(N - 2)
    if N == 3:
        main = np.array([1.0, 4.0, 1.0])
        off1 = np.array([-2.0, -2.0])
    ab = np.zeros((3, N))
    ab[0, 2:] = mu * off2
    ab[1, 1:] = mu * off1
    ab[2, :] = 1.0 + mu * main
    trend = solveh_banded(ab, z)
    return z - trend


def sp_detrend_ldl(z, lam=500.0):
    """Same as sp_detrend, written as the explicit pentadiagonal LDL'
    recurrences of SPEC.md section 6 (loop form, float64)."""
    z = np.asarray(z, dtype=np.float64)
    N = len(z)
    mu = lam * lam
    zm = z - z.mean()
    a = np.empty(N)
    b = np.empty(N)
    c = np.empty(N)
    for i in range(N):
        if i == 0 or i == N - 1:
            a[i] = 1.0 + mu * 1.0
        elif i == 1 or i == N - 2:
            a[i] = 1.0 + mu * 5.0
        else:
            a[i] = 1.0 + mu * 6.0
        b[i] = -2.0 * mu if (i == 0 or i == N - 2) else -4.0 * mu
        c[i] = mu
    d = np.zeros(N)
    l1 = np.zeros(N)
    l2 = np.zeros(N)
    for i in range(N):
        di = a[i]
        if i >= 1:
            di -= l1[i - 1] * l1[i - 1] * d[i - 1]
        if i >= 2:
            di -= l2[i - 2] * l2[i - 2] * d[i - 2]
        d[i] = di
        bi = b[i]
        if i >= 1:
            bi -= l1[i - 1] * d[i - 1] * l2[i - 1]
        l1[i] = bi / di
        l2[i] = c[i] / di
    u = np.zeros(N)
    for i in range(N):
        ui = zm[i]
        if i >= 1:
            ui -= l1[i - 1] * u[i - 1]
        if i >= 2:
            ui -= l2[i - 2] * u[i - 2]
        u[i] = ui
    t = np.zeros(N)
    for i in range(N - 1, -1, -1):
        ti = u[i] / d[i]
        if i + 1 < N:
            ti -= l1[i] * t[i + 1]
        if i + 2 < N:
            ti -= l2[i] * t[i + 2]
        t[i] = ti
    return zm - t


def sp_detrend_dense(z, lam=500.0):
    """Dense O(N^3) version, used only by tests to check sp_detrend."""
    z = np.asarray(z, dtype=np.float64)
    N = len(z)
    D2 = np.zeros((N - 2, N))
    for i in range(N - 2):
        D2[i, i:i + 3] = [1.0, -2.0, 1.0]
    A = np.eye(N) + lam * lam * D2.T @ D2
    return z - np.linalg.solve(A, z)


# ------------------------------------------------ causal corrector (SPEC)
# Flags of corrected beats (also stored per raw beat in Corrector.raw_flags)
F_OK, F_MISSED, F_EXTRA, F_ECTOPIC, F_OUTLIER, F_DROPPED = 0, 1, 2, 3, 4, 5


class Params:
    """Detector constants (values chosen on the development set; see
    SPEC.md section 3 and REPORT.md section 5)."""

    def __init__(self, **kw):
        self.K = 11              # reference window (last corrected beats)
        self.TAU_MIN = 0.15      # minimum relative tolerance
        self.TAU_MAX = 0.30      # maximum relative tolerance
        self.MAD_K = 3.0         # tolerance = MAD_K * MAD/median
        self.RR_MIN = 240.0      # ms, hard physiological limits
        self.RR_MAX = 2000.0
        self.KMAX = 5            # max beats merged in one missed interval
        self.LOOK = 5            # lookahead (beats) for sum matching
        self.TAU_MATCH_MIN = 0.04  # tolerance floor for sum matching
        self.RESEED_N = 6        # consecutive outliers -> reseed reference
        self.SEED_N = 3          # beats needed before median is trusted
        self.TAU_SEED = 0.25     # tolerance while seeding (< K beats)
        self.TAU_PREV = 0.08     # trend path: |r - prev| <= TAU_PREV*prev
        self.TAU_WIDE = 0.30     # ... and |r - m| <= TAU_WIDE*m
        for k, v in kw.items():
            if not hasattr(self, k):
                raise KeyError(k)
            setattr(self, k, v)


def _median(v):
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


class Corrector:
    """Causal artifact detector + time-preserving corrector (lookahead
    LOOK beats; SPEC.md section 3).

    feed(rr) consumes one raw RR (ms) and returns a list of corrected beats
    [(value_ms, flag), ...] released by that call (possibly empty).
    raw_flags[i] is the classification of raw beat i (0 = normal).
    """

    def __init__(self, p=None):
        self.p = p or Params()
        self.reset()

    def reset(self):
        self.ref = []            # last K corrected reference values
        self.pend = []           # pending raw beats (value, raw_index)
        self.n_out_run = 0       # consecutive outlier classifications
        self.prev = None         # last beat accepted as normal
        self.raw_flags = []
        self.n_raw = 0

    def _push_ref(self, v):
        self.ref.append(v)
        if len(self.ref) > self.p.K:
            self.ref.pop(0)

    def _tol(self, m, floor=None):
        p = self.p
        if len(self.ref) < p.K:
            return p.TAU_SEED
        mad = _median([abs(v - m) for v in self.ref])
        t = p.MAD_K * mad / m
        return min(max(t, p.TAU_MIN if floor is None else floor), p.TAU_MAX)

    def feed(self, rr):
        self.pend.append((float(rr), self.n_raw))
        self.raw_flags.append(F_OK)
        self.n_raw += 1
        out = []
        while len(self.pend) >= self.p.LOOK + 1:
            out.extend(self._step(final=False))
        return out

    def flush(self):
        out = []
        while self.pend:
            out.extend(self._step(final=True))
        return out

    def _flag_raw(self, k, f):
        for j in range(k):
            self.raw_flags[self.pend[j][1]] = f

    def _emit(self, k, vals, f, push):
        self._flag_raw(k, f)
        del self.pend[:k]
        if push:
            for v in vals:
                self._push_ref(v)
        return [(v, f) for v in vals]

    def _step(self, final):
        p = self.p
        r0 = self.pend[0][0]
        if len(self.ref) < p.SEED_N:
            # seeding: accept r0 when r0..r_{SEED_N-1} (as available) are
            # physiological and within TAU_SEED of their median
            grp = [v for v, _ in self.pend[:p.SEED_N]]
            gm = _median(grp)
            if all(p.RR_MIN <= v <= p.RR_MAX and
                   abs(v - gm) <= p.TAU_SEED * gm for v in grp):
                self.prev = r0
                self.n_out_run = 0
                return self._emit(1, [r0], F_OK, True)
            return self._outlier(r0, None)
        m = _median(self.ref)
        t = self._tol(m)
        lo, hi = m * (1.0 - t), m * (1.0 + t)
        tm = self._tol(m, p.TAU_MATCH_MIN)
        mlo, mhi = m * (1.0 - tm), m * (1.0 + tm)
        ok = lo <= r0 <= hi
        if not ok and p.TAU_PREV > 0 and self.prev is not None:
            ok = (abs(r0 - self.prev) <= p.TAU_PREV * self.prev and
                  abs(r0 - m) <= p.TAU_WIDE * m)
        if ok and p.RR_MIN <= r0 <= p.RR_MAX:
            self.n_out_run = 0
            self.prev = r0
            return self._emit(1, [r0], F_OK, True)
        # sum matching: the shortest run r0..rj (j <= LOOK) whose sum is
        # close to an integer number k of reference beats is replaced by k
        # equal beats (time preserving).
        acc = 0.0
        for j in range(min(len(self.pend), p.LOOK + 1)):
            acc += self.pend[j][0]
            k = int(math.floor(acc / m + 0.5))
            if k < 1 or k > p.KMAX or (j == 0 and k < 2):
                continue
            v = acc / k
            if mlo <= v <= mhi:
                if j == 0:
                    f = F_MISSED
                elif k < j + 1:
                    f = F_EXTRA
                elif k == j + 1:
                    f = F_ECTOPIC
                else:
                    f = F_MISSED
                self.n_out_run = 0
                return self._emit(j + 1, [v] * k, f, True)
        return self._outlier(r0, m)

    def _outlier(self, r0, m):
        """Unclassified beat: replaced by the reference median (or dropped
        when no reference exists yet). Reseed after RESEED_N in a row."""
        self.n_out_run += 1
        if self.n_out_run >= self.p.RESEED_N:
            self.ref = []
            self.n_out_run = 0
        if m is None:          # no reference: keep value, flag it
            return self._emit(1, [r0], F_OUTLIER, False)
        return self._emit(1, [m], F_OUTLIER, False)


def correct_series(rr, p=None):
    """Run the causal corrector over a whole series (convenience)."""
    c = Corrector(p)
    out = []
    for v in rr:
        out.extend(c.feed(v))
    out.extend(c.flush())
    vals = np.array([o[0] for o in out])
    flags = np.array([o[1] for o in out], dtype=int)
    return vals, flags, np.array(c.raw_flags, dtype=int)


# ------------------------------------------------- streaming pipeline (SPEC)
class Gate:
    """Gating constants (SPEC.md section 5)."""
    W_MS = 120000.0       # analysis window (ms of corrected RR)
    N_MIN = 100           # minimum beats in window
    ART_MAX_PCT = 3.0     # show only if flagged corrected beats < 3 %
    RUN_MAX = 9           # show only if longest flagged run <= 9
    CAP = 480             # ring capacity (beats)
    TRANS_BLOCK_MS = 10000.0  # transitional marker: block length (ms)
    TRANS_REL = 0.10      # flag if (max-min block HR) >= 0.10 * mean HR


class Pipeline:
    """Streaming window + gate + alpha1, float64.

    add_beat(rr) feeds a raw RR (ms); mark_gap() resets everything;
    evaluate() returns (alpha_or_None, reason, n, art_pct)."""

    def __init__(self, p=None, g=Gate, both_ends=False, sp_lambda=500.0):
        self.p = p or Params()
        self.g = g
        self.both_ends = both_ends
        self.sp_lambda = sp_lambda
        self.corr = Corrector(self.p)
        self.raw_flags = []      # all raw beats since construction
        self.mark_gap()

    def mark_gap(self):
        for _, idx in self.corr.pend:
            self.corr.raw_flags[idx] = F_DROPPED
        self.raw_flags.extend(self.corr.raw_flags)
        self.corr.reset()
        self.vals = []           # corrected beats since reset (ring CAP)
        self.flags = []
        self.elapsed = 0.0       # ms of corrected RR since reset

    def _append(self, out):
        for v, f in out:
            self.vals.append(v)
            self.flags.append(f)
            self.elapsed += v
            if len(self.vals) > self.g.CAP:
                self.vals.pop(0)
                self.flags.pop(0)

    def add_beat(self, rr):
        self._append(self.corr.feed(rr))

    def all_raw_flags(self):
        return self.raw_flags + self.corr.raw_flags

    def window(self):
        """Newest beats whose cumulative sum <= W_MS."""
        acc, n = 0.0, 0
        for v in reversed(self.vals):
            if acc + v > self.g.W_MS:
                break
            acc += v
            n += 1
        return self.vals[len(self.vals) - n:], self.flags[len(self.flags) - n:]

    def transitional(self, x):
        """SPEC.md section 5.1: block mean HR over the window (oldest first),
        blocks of TRANS_BLOCK_MS of corrected RR, last partial block kept if
        >= half a block; flag if (max - min) >= TRANS_REL * mean HR."""
        g = self.g
        hi, lo = None, None
        acc, cnt, tot_t, tot_n = 0.0, 0, 0.0, 0
        for v in x:
            acc += v
            cnt += 1
            if acc >= g.TRANS_BLOCK_MS:
                hr = 60000.0 * cnt / acc
                hi = hr if hi is None else max(hi, hr)
                lo = hr if lo is None else min(lo, hr)
                tot_t += acc
                tot_n += cnt
                acc, cnt = 0.0, 0
        if acc >= 0.5 * g.TRANS_BLOCK_MS:
            hr = 60000.0 * cnt / acc
            hi = hr if hi is None else max(hi, hr)
            lo = hr if lo is None else min(lo, hr)
        if hi is None:
            return False
        tot_t += acc
        tot_n += cnt
        mean = 60000.0 * tot_n / tot_t
        return (hi - lo) >= g.TRANS_REL * mean

    def evaluate(self):
        """Returns (alpha_or_None, reason, n, art_pct, transitional)."""
        g = self.g
        x, f = self.window()
        n = len(x)
        nf = sum(1 for v in f if v != F_OK)
        art = 100.0 * nf / n if n else 100.0
        run = best = 0
        for v in f:
            run = run + 1 if v != F_OK else 0
            best = max(best, run)
        tr = self.transitional(x)
        if self.elapsed < g.W_MS:
            return None, "warmup", n, art, tr
        if n < g.N_MIN:
            return None, "few_beats", n, art, tr
        if art >= g.ART_MAX_PCT:
            return None, "artifacts", n, art, tr
        if best > g.RUN_MAX:
            return None, "burst", n, art, tr
        a = dfa_alpha1(x, both_ends=self.both_ends,
                       sp_lambda=self.sp_lambda)
        if not math.isfinite(a):
            return None, "degenerate", n, art, tr
        return a, "ok", n, art, tr


# ------------------------------------------ offline strategies (a,b,c,e)
def delete_flagged(rr, raw_flags):
    rr = np.asarray(rr, float)
    return rr[np.asarray(raw_flags) == 0]


def interp_flagged(rr, raw_flags):
    """Replace flagged beats by linear interpolation (beat index) between
    the nearest unflagged neighbours; the beat count is unchanged."""
    rr = np.asarray(rr, float).copy()
    bad = np.asarray(raw_flags) != 0
    good = np.flatnonzero(~bad)
    if len(good) < 2:
        return rr
    rr[bad] = np.interp(np.flatnonzero(bad), good, rr[good])
    return rr


def _qd_threshold(v, alpha=5.2, width=91):
    """alpha * quartile deviation of |v| in a centred moving window
    (truncated at the edges)."""
    a = np.abs(np.asarray(v, float))
    h = width // 2
    pad = np.concatenate([np.full(h, np.nan), a, np.full(h, np.nan)])
    win = np.lib.stride_tricks.sliding_window_view(pad, width)
    q1, q3 = np.nanpercentile(win, [25, 75], axis=1)
    return np.maximum(alpha * (q3 - q1) / 2.0, 1e-9)


def lt_detect(rr, c1=0.13, c2=0.17):
    """Lipponen & Tarvainen (2019)-style beat classification, reimplemented
    from the published description and the open NeuroKit2 description of
    it. Returns dict index->type ('ectopic','missed','extra','longshort')."""
    rr = np.asarray(rr, float)
    n = len(rr)
    drrs = np.diff(rr, prepend=rr[0])
    drrs[0] = drrs[1:].mean() if n > 1 else 0.0
    th1 = _qd_threshold(drrs)
    drrs = drrs / th1
    pad = np.concatenate([[2.0, 2.0], drrs, [2.0, 2.0]])
    k = min(11, n if n % 2 else n - 1)
    medrr = medfilt(rr, max(k, 1))
    mrrs = rr - medrr
    mrrs[mrrs < 0] *= 2.0
    th2 = _qd_threshold(mrrs)
    mrrs = mrrs / th2
    s12 = np.empty(n)
    s22 = np.empty(n)
    for d in range(2, n + 2):
        if pad[d] > 0:
            s12[d - 2] = max(pad[d - 1], pad[d + 1])
        else:
            s12[d - 2] = min(pad[d - 1], pad[d + 1])
        if pad[d] < 0:
            s22[d - 2] = max(pad[d + 1], pad[d + 2])
        else:
            s22[d - 2] = min(pad[d + 1], pad[d + 2])
    res = {}
    i = 0
    while i < n - 2:
        if abs(drrs[i]) <= 1:
            i += 1
            continue
        eq1 = drrs[i] > 1 and s12[i] < -c1 * drrs[i] - c2
        eq2 = drrs[i] < -1 and s12[i] > -c1 * drrs[i] + c2
        if eq1 or eq2:
            res[i] = "ectopic"
            i += 1
            continue
        if not (abs(drrs[i]) > 1 or abs(mrrs[i]) > 3):
            i += 1
            continue
        js = [i]
        if abs(drrs[i + 1]) < abs(drrs[i + 2]):
            js.append(i + 1)
        for j in js:
            eq3 = drrs[j] > 1 and s22[j] < -1
            eq4 = abs(mrrs[j]) > 3
            eq5 = drrs[j] < -1 and s22[j] > 1
            if not (eq3 or eq4 or eq5):
                continue
            eq6 = abs(rr[j] / 2.0 - medrr[j]) < th2[j]
            eq7 = j + 1 < n and abs(rr[j] + rr[j + 1] - medrr[j]) < th2[j]
            if eq5 and eq7:
                res[j] = "extra"
            elif eq3 and eq6:
                res[j] = "missed"
            else:
                res[j] = "longshort"
        i += 1
    return res


def _lt_apply(rr, arts):
    out, flags = [], []
    i, n = 0, len(rr)
    while i < n:
        t = arts.get(i)
        if t == "extra" and i + 1 < n:
            out.append(rr[i] + rr[i + 1])
            flags += [1]
            i += 2
        elif t == "missed":
            out += [rr[i] / 2.0, rr[i] / 2.0]
            flags += [1, 1]
            i += 1
        elif t in ("ectopic", "longshort") and i + 1 < n:
            v = 0.5 * (rr[i] + rr[i + 1])
            out += [v, v]
            flags += [1, 1]
            i += 2
        else:
            out.append(rr[i])
            flags.append(1 if t else 0)
            i += 1
    return np.array(out), np.array(flags)


def lt_correct(rr, max_iter=5):
    """Iterative LT-style correction; stops when the number of detected
    artifacts no longer decreases. Returns (corrected, any_flag_per_beat,
    total_artifacts_detected_first_pass)."""
    x = np.asarray(rr, float)
    flags = np.zeros(len(x), dtype=int)
    prev = None
    first = None
    for _ in range(max_iter):
        if len(x) < 8:
            break
        arts = lt_detect(x)
        if first is None:
            first = len(arts)
        if prev is not None and len(arts) >= prev:
            break
        if not arts:
            break
        x, f = _lt_apply(x, arts)
        flags = f if len(f) != len(flags) else np.maximum(flags, f)
        prev = len(arts)
    return x, flags, first or 0
