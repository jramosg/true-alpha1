"""Independent float32 port of SPEC.md (mimics Monkey C Float arithmetic).

Every intermediate is a numpy.float32 scalar and operations follow the
order written in SPEC.md. Fixed-size preallocated arrays and ring indices
are used, as on the watch. `ln` is the correctly rounded natural log of
the float32 argument, rounded to float32 (SPEC.md section 7).

This file is deliberately written from SPEC.md, not from dfa_ref.py.
"""
import math

import numpy as np

f32 = np.float32

# ---- constants (SPEC.md section 2)
K = 11
TAU_MIN = f32(0.15)
TAU_MAX = f32(0.30)
MAD_K = f32(3.0)
TAU_SEED = f32(0.25)
RR_MIN = f32(240.0)
RR_MAX = f32(2000.0)
KMAX = 5
LOOK = 5
TAU_MATCH_MIN = f32(0.04)
TAU_PREV = f32(0.08)
TAU_WIDE = f32(0.30)
# v0.2 rules (SPEC.md sections 4.4.1 and 4.4.2). The pair rule is adopted;
# the low-HR opening is implemented but DISABLED (it breaks the 53 bpm
# strong-RSA harmonic-lock test; REPORT.md section 5.8). The switches exist
# for the studies and the tests.
PAIR_ENABLED = True              # compensated short-long pair rule
LOWHR_ENABLED = False            # TAU_MIN opens gradually at low heart rate
TAU_DIP = f32(0.08)              # floor of the dip tolerance (pair rule)
M_LOW = f32(600.0)               # ms: floor starts to open above this m
M_SPAN = f32(300.0)              # ms: ... and is fully open M_SPAN above
TAU_OPEN = f32(0.10)             # extra floor when fully open
# Soft gap (SPEC.md section 4.6.1, v0.3, adopted): a signal hole of at most
# G_SOFT_MS keeps the window; the first beat after it carries the JUNC marker
# bit, the DFA skips the boxes that straddle it and every window that
# contains a junction (or ends before a pending one) is flagged
# transitional. Integer constants only.
SOFT_GAP_ENABLED = True          # False: every hole is a hard reset (4.6)
G_SOFT_MS = 6000                 # longest hole kept as a junction (ms)
JMAX = 3                         # junctions allowed in one window
VALID_NUM = 5                    # per scale: valid boxes >= VALID_NUM /
VALID_DEN = 6                    # VALID_DEN of the grid boxes
JUNC = 0x80                      # marker bit in the per-beat flag byte
FLAG_MASK = 0x7F                 # the verdict code lives in the low bits
RESEED_N = 6
SEED_N = 3
W_MS = f32(120000.0)
N_MIN = 100
ART_MAX_PCT = f32(3.0)
RUN_MAX = 9
TRANS_BLOCK_MS = f32(10000.0)
TRANS_HALF_MS = f32(5000.0)
TRANS_REL = f32(0.10)
CAP = 480
MU = f32(250000.0)
MS_MIN = f32(1e-6)             # ms^2, degenerate-window floor             # lambda^2, lambda = 500
SCALES = tuple(range(4, 17))

# slope weights w_n = (ln n - mean) / sum (ln n - mean)^2, computed in
# float64 and rounded once to float32 (SPEC.md table W)
_lx = [math.log(n) for n in SCALES]
_m = sum(_lx) / len(_lx)
_s = sum((v - _m) ** 2 for v in _lx)
W = tuple(f32((v - _m) / _s) for v in _lx)
SXX = {n: f32(n * (n * n - 1) / 12.0) for n in SCALES}
HALF = {n: f32((n - 1) * 0.5) for n in SCALES}

OK, MISSED, EXTRA, ECTOPIC, OUTLIER, DROPPED = 0, 1, 2, 3, 4, 5


class Ops:
    """Operation counters (adds/subs, muls, divs, logs, compares)."""

    def __init__(self):
        self.add = self.mul = self.div = self.log = self.cmp = 0


def ln32(x):
    return f32(math.log(float(x)))


class Alpha1F32:
    def __init__(self, count_ops=False):
        self.ops = Ops() if count_ops else None
        # preallocated storage
        self.ref = [f32(0)] * K          # ring of reference values
        self.sortbuf = [f32(0)] * K
        self.pend = [f32(0)] * (LOOK + 1)
        self.ring = np.zeros(CAP, dtype=np.float32)
        self.rflag = np.zeros(CAP, dtype=np.uint8)
        self.x = np.zeros(CAP, dtype=np.float32)
        self.dd = np.zeros(CAP, dtype=np.float32)
        self.l1 = np.zeros(CAP, dtype=np.float32)
        self.u = np.zeros(CAP, dtype=np.float32)
        self.junc = [0] * JMAX            # junction indices of the snapshot
        self.jn = 0
        self.jover = False                # more than JMAX junctions
        self.fail = "degenerate"          # why alpha_of_x returned None
        self.raw_flags = []               # test/diagnostic only
        self.out_log = []                 # test/diagnostic only
        self.reset()

    # ------------------------------------------------------------ state
    def reset(self):
        self.ref_n = 0
        self.ref_head = 0                 # next write position
        self.pend_n = 0
        self.pend_idx = [0] * (LOOK + 1)
        self.prev = None
        self.out_run = 0
        self.ring_n = 0
        self.ring_head = 0
        self.elapsed = f32(0)
        self.full = False
        self.junc_pending = False

    def mark_gap(self, gap_ms=-1):
        """gap_ms: measured length of the hole in ms, or -1 when unknown
        (sensor change, reconnection, start of the activity): hard reset."""
        for j in range(self.pend_n):       # pending raw beats are dropped
            self.raw_flags[self.pend_idx[j]] = DROPPED
        if SOFT_GAP_ENABLED and 0 <= gap_ms <= G_SOFT_MS and self.ring_n > 0:
            # soft gap (SPEC 4.6.1): keep ring, ref, elapsed, full
            self.pend_n = 0
            self.prev = None
            self.out_run = 0
            self.junc_pending = True
            return
        self.reset()

    # ---------------------------------------------------------- helpers
    def _ref_push(self, v):
        self.ref[self.ref_head] = v
        self.ref_head = (self.ref_head + 1) % K
        if self.ref_n < K:
            self.ref_n += 1

    def _ref_clear(self):
        self.ref_n = 0
        self.ref_head = 0

    def _median_of(self, vals, n):
        b = self.sortbuf
        for i in range(n):              # insertion sort into sortbuf
            v = vals[i]
            j = i - 1
            while j >= 0 and b[j] > v:
                b[j + 1] = b[j]
                j -= 1
            b[j + 1] = v
        if n % 2 == 1:
            return b[n // 2]
        return (b[n // 2 - 1] + b[n // 2]) * f32(0.5)

    def _ref_values(self):
        # oldest -> newest order is irrelevant for the median
        return [self.ref[i] for i in range(self.ref_n)]

    def _append_out(self, v, flag):
        self.out_log.append((f32(v), flag))
        self.ring[self.ring_head] = v
        self.rflag[self.ring_head] = (flag | JUNC) if self.junc_pending \
            else flag
        self.junc_pending = False
        self.ring_head = (self.ring_head + 1) % CAP
        if self.ring_n < CAP:
            self.ring_n += 1
        if not self.full:
            self.elapsed = f32(self.elapsed + v)
            if self.elapsed >= W_MS:
                self.full = True

    def _consume(self, k, flag):
        for j in range(k):
            self.raw_flags[self.pend_idx[j]] = flag
        for j in range(k, self.pend_n):
            self.pend[j - k] = self.pend[j]
            self.pend_idx[j - k] = self.pend_idx[j]
        self.pend_n -= k

    # -------------------------------------------------------- per beat
    def add_beat(self, rr):
        rr = f32(rr)
        self.pend[self.pend_n] = rr
        self.pend_idx[self.pend_n] = len(self.raw_flags)
        self.raw_flags.append(OK)
        self.pend_n += 1
        while self.pend_n >= LOOK + 1:
            self._classify()

    def flush(self):
        while self.pend_n > 0:
            self._classify()

    def _accept(self, k, vals, flag):
        self._consume(k, flag)
        for v in vals:
            self._append_out(v, flag)
        if flag == OK:
            self._ref_push(vals[0])
            self.out_run = 0
        else:
            if flag == ECTOPIC:            # same number of beats: enters ref
                for v in vals:             # (the push precedes the reseed)
                    self._ref_push(v)
            self.out_run += 1
            if self.out_run >= RESEED_N:
                self._ref_clear()
                self.out_run = 0

    def _tolerance(self, vals, m, floor):
        if self.ref_n < K:
            return TAU_SEED
        dev = [abs(f32(v - m)) for v in vals]
        mad = self._median_of(dev, self.ref_n)
        t = f32(f32(MAD_K * mad) / m)
        if t < floor:
            t = floor
        if t > TAU_MAX:
            t = TAU_MAX
        return t

    def _classify(self):
        r0 = self.pend[0]
        if self.ref_n < SEED_N:
            g = min(self.pend_n, SEED_N)
            gm = self._median_of(self.pend, g)
            ok = True
            for j in range(g):
                v = self.pend[j]
                if v < RR_MIN or v > RR_MAX:
                    ok = False
                if abs(f32(v - gm)) > f32(TAU_SEED * gm):
                    ok = False
            if ok:
                self.prev = r0
                self._accept(1, [r0], OK)
                return
            self._outlier(None)
            return
        vals = self._ref_values()
        m = self._median_of(vals, self.ref_n)
        floor = TAU_MIN
        if LOWHR_ENABLED and m > M_LOW:
            u = f32(f32(m - M_LOW) / M_SPAN)
            if u > f32(1.0):
                u = f32(1.0)
            floor = f32(TAU_MIN + f32(TAU_OPEN * u))
        t = self._tolerance(vals, m, floor)
        tm = self._tolerance(vals, m, TAU_MATCH_MIN)
        one = f32(1.0)
        lo = f32(f32(one - t) * m)
        hi = f32(f32(one + t) * m)
        mlo = f32(f32(one - tm) * m)
        mhi = f32(f32(one + tm) * m)
        if PAIR_ENABLED and self.pend_n >= 2:
            td = self._tolerance(vals, m, TAU_DIP)
            r1 = self.pend[1]
            if r0 < f32(f32(one - td) * m) and r1 > f32(f32(one + td) * m):
                v = f32(f32(r0 + r1) / f32(2.0))
                if v >= mlo and v <= mhi:
                    self._accept(2, [v, v], ECTOPIC)
                    return
        ok = r0 >= lo and r0 <= hi
        if not ok and self.prev is not None:
            ok = (abs(f32(r0 - self.prev)) <= f32(TAU_PREV * self.prev) and
                  abs(f32(r0 - m)) <= f32(TAU_WIDE * m))
        if ok and r0 >= RR_MIN and r0 <= RR_MAX:
            self.prev = r0
            self._accept(1, [r0], OK)
            return
        acc = f32(0)
        for j in range(min(self.pend_n, LOOK + 1)):
            acc = f32(acc + self.pend[j])
            k = int(math.floor(f32(f32(acc / m) + f32(0.5))))
            if k < 1 or k > KMAX or (j == 0 and k < 2):
                continue
            v = f32(acc / f32(k))
            if v >= mlo and v <= mhi:
                if j == 0:
                    flag = MISSED
                elif k < j + 1:
                    flag = EXTRA
                elif k == j + 1:
                    flag = ECTOPIC
                else:
                    flag = MISSED
                self._accept(j + 1, [v] * k, flag)
                return
        self._outlier(m)

    def _outlier(self, m):
        self.out_run += 1
        if self.out_run >= RESEED_N:
            self._ref_clear()
            self.out_run = 0
        r0 = self.pend[0]
        self._consume(1, OUTLIER)
        self._append_out(r0 if m is None else m, OUTLIER)

    # ------------------------------------------------------ evaluation
    def snapshot(self):
        """Copy the window (newest beats with cumulative sum <= W_MS) into
        x[0..N-1], oldest first. Returns (N, flagged, max_run, trans)."""
        acc = f32(0)
        n = 0
        while n < self.ring_n:
            idx = (self.ring_head - 1 - n) % CAP
            t = f32(acc + self.ring[idx])
            if t > W_MS:
                break
            acc = t
            n += 1
        nf = 0
        run = best = 0
        self.jn = 0
        self.jover = False
        # transitional marker state (O(1))
        bt = f32(0)
        bc = 0
        tt = f32(0)
        tc = 0
        hi = f32(-1)
        lo = f32(1e9)
        for j in range(n):
            idx = (self.ring_head - n + j) % CAP
            v = self.ring[idx]
            self.x[j] = v
            fl = int(self.rflag[idx])
            if (fl & JUNC) and j > 0:
                if self.jn < JMAX:
                    self.junc[self.jn] = j
                    self.jn += 1
                else:
                    self.jover = True
            if (fl & FLAG_MASK) != OK:
                nf += 1
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
            bt = f32(bt + v)
            bc += 1
            if bt >= TRANS_BLOCK_MS:
                hr = f32(f32(f32(60000.0) * f32(bc)) / bt)
                if hr > hi:
                    hi = hr
                if hr < lo:
                    lo = hr
                tt = f32(tt + bt)
                tc += bc
                bt = f32(0)
                bc = 0
        if bt >= TRANS_HALF_MS:
            hr = f32(f32(f32(60000.0) * f32(bc)) / bt)
            if hr > hi:
                hi = hr
            if hr < lo:
                lo = hr
        trans = False
        if hi >= f32(0):
            tt = f32(tt + bt)
            tc += bc
            mean = f32(f32(f32(60000.0) * f32(tc)) / tt)
            trans = bool(f32(hi - lo) >= f32(TRANS_REL * mean))
        self.trans_rule = trans           # block rule alone (diagnostics)
        if self.jn > 0 or self.jover or self.junc_pending:
            trans = True                  # SPEC 4.6.1: junction flag
        return n, nf, best, trans

    def evaluate(self):
        """Returns (alpha or None, reason, N, art_pct, transitional)."""
        n, nf, best, tr = self.snapshot()
        art = f32(f32(f32(100.0) * f32(nf)) / f32(n)) if n else f32(100.0)
        if not self.full:
            return None, "warmup", n, art, tr
        if n < N_MIN:
            return None, "few_beats", n, art, tr
        if art >= ART_MAX_PCT:
            return None, "artifacts", n, art, tr
        if best > RUN_MAX:
            return None, "burst", n, art, tr
        if self.jover:
            return None, "gaps", n, art, tr
        a = self.alpha_of_x(n)
        if a is None:
            return None, self.fail, n, art, tr
        return a, "ok", n, art, tr

    def alpha_of_x(self, n, sp=True):
        o = self.ops
        x = self.x
        self.fail = "degenerate"
        # step E1: mean and centring
        s = f32(0)
        for j in range(n):
            s = f32(s + x[j])
        mean = f32(s / f32(n))
        for j in range(n):
            x[j] = f32(x[j] - mean)
        if o:
            o.add += 2 * n
            o.div += 1
        # step E2: smoothness priors, pentadiagonal LDL' factorisation
        dd, l1 = self.dd, self.l1
        if not sp:
            n_sp = 0
        else:
            n_sp = n
        one = f32(1.0)
        for i in range(n_sp):
            if i == 0 or i == n - 1:
                a = f32(one + MU)
            elif i == 1 or i == n - 2:
                a = f32(one + f32(MU * f32(5.0)))
            else:
                a = f32(one + f32(MU * f32(6.0)))
            if i == 0 or i == n - 2:
                b = f32(MU * f32(-2.0))
            else:
                b = f32(MU * f32(-4.0))
            di = a
            if i >= 1:
                di = f32(di - f32(f32(l1[i - 1] * l1[i - 1]) * dd[i - 1]))
            if i >= 2:
                l2m2 = f32(MU / dd[i - 2])
                di = f32(di - f32(f32(l2m2 * l2m2) * dd[i - 2]))
            dd[i] = di
            bi = b
            if i >= 1:
                l2m1 = f32(MU / dd[i - 1])
                bi = f32(bi - f32(f32(l1[i - 1] * dd[i - 1]) * l2m1))
            l1[i] = f32(bi / di)
        # forward substitution L u = x (x is still needed at the end)
        u = self.u
        for i in range(n_sp):
            ui = x[i]
            if i >= 1:
                ui = f32(ui - f32(l1[i - 1] * u[i - 1]))
            if i >= 2:
                ui = f32(ui - f32(f32(MU / dd[i - 2]) * u[i - 2]))
            u[i] = ui
        # backward substitution L' t = D^-1 u, detrended = x - t
        # t is written into u (u[i] is no longer needed once t[i] is made)
        for i in range(n_sp - 1, -1, -1):
            ti = f32(u[i] / dd[i])
            if i + 1 < n:
                ti = f32(ti - f32(l1[i] * u[i + 1]))
            if i + 2 < n:
                ti = f32(ti - f32(f32(MU / dd[i]) * u[i + 2]))
            u[i] = ti
        for i in range(n_sp):
            x[i] = f32(x[i] - u[i])
        if o and sp:
            # per element (interior rows, constants A*/B* precomputed):
            # factor 6 mul 3 sub 3 div; forward 2 mul 2 sub 1 div;
            # backward 2 mul 2 sub 2 div; final 1 sub
            o.div += 6 * n
            o.mul += 10 * n
            o.add += 8 * n
        # step E3: profile y_k = sum_{i<=k} (x_i - mean(x))
        s = f32(0)
        for j in range(n):
            s = f32(s + x[j])
        mean = f32(s / f32(n))
        y = f32(0)
        for j in range(n):
            y = f32(y + f32(x[j] - mean))
            x[j] = y
        if o:
            o.add += 3 * n
            o.div += 1
        # step E4: per-scale fluctuation
        acc = f32(0)
        for k, sc in enumerate(SCALES):
            nb = n // sc
            if nb < 1:
                return None
            sxx = SXX[sc]
            half = HALF[sc]
            tot = f32(0)
            nbv = 0
            for b in range(nb):
                base = b * sc
                skip = False
                for q in range(self.jn):   # boxes straddling a junction
                    jj = self.junc[q]
                    if jj > base and jj < base + sc:
                        skip = True
                if skip:
                    continue
                nbv += 1
                sy = f32(0)
                for j in range(sc):
                    sy = f32(sy + x[base + j])
                ybar = f32(sy / f32(sc))
                sxy = f32(0)
                syy = f32(0)
                for j in range(sc):
                    d = f32(x[base + j] - ybar)
                    xc = f32(f32(j) - half)
                    sxy = f32(sxy + f32(xc * d))
                    syy = f32(syy + f32(d * d))
                res = f32(syy - f32(f32(sxy * sxy) / sxx))
                if res < 0:
                    res = f32(0)
                tot = f32(tot + res)
            if nbv * VALID_DEN < nb * VALID_NUM:
                self.fail = "gaps"
                return None
            ms = f32(tot / f32(nbv * sc))
            if o:
                o.add += nbv * sc * 5 + nbv * 2
                o.mul += nbv * sc * 2 + nbv
                o.div += nbv * 2 + 1
            if not ms > MS_MIN:
                return None
            acc = f32(acc + f32(W[k] * ln32(ms)))
            if o:
                o.log += 1
                o.mul += 1
                o.add += 1
        return f32(f32(0.5) * acc)


def run_vector(rr, eval_at=(), gaps=(), gap_ms=None):
    """Feed a sequence; evaluate after the beats whose 0-based index is in
    eval_at; call mark_gap() before beats whose index is in gaps (with the
    measured hole length gap_ms[i] in ms; -1 or missing = unknown, hard).
    Returns (pipeline, list of evaluation results)."""
    p = Alpha1F32()
    res = []
    ev = set(eval_at)
    gp = set(gaps)
    gm = gap_ms or {}
    for i, v in enumerate(rr):
        if i in gp:
            p.mark_gap(gm.get(i, -1))
        p.add_beat(v)
        if i in ev:
            res.append((i,) + p.evaluate())
    return p, res
