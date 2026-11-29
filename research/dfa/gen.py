"""Synthetic RR generator with controllable short-term scaling, exercise
trends, respiratory sinus arrhythmia (RSA), 1/1024 s quantisation and a
strap-like artifact model with per-beat ground-truth labels.

All randomness comes from a numpy Generator passed by the caller.
"""
import math

import numpy as np

TICK_MS = 1000.0 / 1024.0


# --------------------------------------------------------- correlated noise
def fgn(rng, n, H):
    """Fractional Gaussian noise, unit variance, exact (Davies-Harte /
    circulant embedding). Valid for 0 < H < 1."""
    m = 1
    while m < n:
        m *= 2
    k = np.arange(m + 1, dtype=float)
    g = 0.5 * (np.abs(k + 1) ** (2 * H) - 2 * np.abs(k) ** (2 * H)
               + np.abs(k - 1) ** (2 * H))
    c = np.concatenate([g, g[-2:0:-1]])          # length 2m
    lam = np.fft.fft(c).real
    lam = np.maximum(lam, 0.0)                   # tiny negatives -> 0
    M = len(c)
    z = rng.standard_normal(M) + 1j * rng.standard_normal(M)
    x = np.fft.fft(np.sqrt(lam) * z).real / math.sqrt(M)
    return x[:n]


def powerlaw_noise(rng, n, beta):
    """Spectral synthesis of 1/f^beta noise (random amplitudes and phases),
    generated on 8n points and cut at a random offset, standardised.
    DFA asymptotic exponent alpha = (beta + 1) / 2."""
    m = 1
    while m < 8 * n:
        m *= 2
    f = np.arange(1, m // 2 + 1, dtype=float)
    amp = f ** (-beta / 2.0)
    spec = amp * (rng.standard_normal(len(f)) + 1j * rng.standard_normal(
        len(f)))
    x = np.fft.irfft(np.concatenate([[0.0], spec]), m)
    off = int(rng.integers(0, m - n + 1))
    x = x[off:off + n]
    x = x - x.mean()
    s = x.std()
    return x / s if s > 0 else x


CALIB = None   # (beta grid, alpha1 grid), filled by calibrate()


def calibrate(n_long=2 ** 16, reps=4, seed=12345):
    """Numerical mapping beta -> asymptotic DFA alpha1 (n=4..16, reference
    estimator) of the power-law generator, on long series."""
    from dfa_ref import dfa_alpha1
    global CALIB
    rng = np.random.default_rng(seed)
    betas = np.linspace(-1.0, 1.6, 27)
    al = []
    for b in betas:
        al.append(np.mean([dfa_alpha1(powerlaw_noise(rng, n_long, b))
                           for _ in range(reps)]))
    CALIB = (betas, np.array(al))
    return CALIB


def beta_for_alpha1(a):
    """Inverse of the calibration: beta that yields alpha1 = a."""
    if CALIB is None:
        calibrate()
    b, al = CALIB
    return float(np.interp(a, al, b))


def scaling_noise(rng, n, a):
    """Unit-variance noise whose asymptotic short-term DFA alpha1 (n=4..16,
    reference estimator) equals a, via the calibrated power-law generator."""
    return powerlaw_noise(rng, n, beta_for_alpha1(a))


# ------------------------------------------------------- exercise RR series
def hr_profile(kind, t_s, hr0, rng):
    """Heart-rate trajectory in bpm at times t_s (seconds)."""
    t = np.asarray(t_s, float)
    if callable(kind):            # parametric offset in bpm (transitional)
        return hr0 + kind(t)
    if kind == "steady":
        return np.full_like(t, hr0)
    if kind == "ramp":            # incremental test: +0.1 bpm/s
        return hr0 + 0.1 * t
    if kind == "drift":           # slow cardiac drift + small wander
        return hr0 + 0.02 * t + 2.0 * np.sin(2 * np.pi * t / 90.0)
    if kind == "sprint":          # 20 s sprint at t=60 s: +45 bpm, tau 8 s
        on = (t >= 60) & (t < 80)
        post = t >= 80
        hr = np.full_like(t, hr0)
        hr[on] += 45.0 * (1 - np.exp(-(t[on] - 60) / 8.0))
        peak = 45.0 * (1 - math.exp(-20 / 8.0))
        hr[post] += peak * np.exp(-(t[post] - 80) / 30.0)
        return hr
    if kind == "intervals":       # 30 s on / 30 s off, +35 bpm, tau 10 s
        hr = np.full_like(t, hr0)
        phase = np.mod(t, 60.0)
        on = phase < 30
        hr[on] += 35.0 * (1 - np.exp(-phase[on] / 10.0))
        hr[~on] += 35.0 * (1 - math.exp(-3.0)) * np.exp(
            -(phase[~on] - 30) / 10.0)
        return hr
    raise ValueError(kind)


def make_rr(rng, duration_s, hr0, alpha, sd_frac, kind="steady",
            rsa_ms=0.0, resp_hz=0.5, quantize=True, hr_max=230.0,
            full=False):
    """Clean RR series (ms) of about duration_s seconds.

    RR_i = 60000/HR(t_i) + rsa_ms*sin(2 pi f_resp t_i) + sd*noise_i, where
    sd = sd_frac * 60000/hr0 and noise has DFA exponent ~alpha.
    """
    n = int(duration_s * hr_max / 60.0) + 50
    noise = scaling_noise(rng, n, alpha)
    sd = sd_frac * 60000.0 / hr0
    phase0 = rng.uniform(0, 2 * np.pi)
    # beat times: fixed-point iteration t_i = sum_{j<i} RR_j (converges in
    # a few passes because RR varies slowly with t)
    base = np.full(n, 60000.0 / hr0)
    for _ in range(6):
        t = np.concatenate([[0.0], np.cumsum(base)[:-1]])
        base = 60000.0 / hr_profile(kind, t / 1000.0, hr0, rng)
        rr = (base + rsa_ms * np.sin(2 * np.pi * resp_hz * t / 1000.0
                                     + phase0) + sd * noise)
        base = rr
    t_end = np.cumsum(rr)
    if not full:      # full=True keeps all n beats (beat-aligned pairing)
        rr = rr[:int(np.searchsorted(t_end, duration_s * 1000.0)) + 1]
    if quantize:
        rr = np.round(rr / TICK_MS) * TICK_MS
    return rr


# -------------------------------------------------------- artifact model
ART_TYPES = ("missed", "extra", "ectopic", "burst", "dropout")


def inject(rng, rr, rate_pct, mix, prem=(0.15, 0.35), burst_len=(2, 5),
           drop_len=(2, 3), start_beat=0):
    """Apply strap-like artifacts to clean RR.

    rate_pct: target percentage of TRUE beats affected (after start_beat).
    mix: dict type->weight. Returns (raw_rr, truth_flag_per_raw_beat,
    n_true_affected). All types preserve the time axis (sum of RR).
    Types
      missed : beats i,i+1 merged (one R peak missed)
      extra  : beat i split at u ~ U(0.25, 0.75) (spurious R peak)
      ectopic: premature beat, r_i*(1-p), r_{i+1} + p*r_i
      burst  : k true beats replaced by k' random detections in the same
               span, k ~ burst_len, k' ~ U{1..2k}
      dropout: k+1 consecutive beats merged into one interval
    """
    rr = list(map(float, rr))
    n = len(rr)
    target = int(round(rate_pct / 100.0 * (n - start_beat)))
    busy = np.zeros(n, bool)
    busy[:start_beat] = True
    events = []
    types = list(mix)
    w = np.array([mix[t] for t in types], float)
    w /= w.sum()
    affected = 0
    tries = 0
    while affected < target and tries < 10000:
        tries += 1
        t = types[rng.choice(len(types), p=w)]
        if t in ("missed", "ectopic"):
            k = 2
        elif t == "extra":
            k = 1
        elif t == "burst":
            k = int(rng.integers(burst_len[0], burst_len[1] + 1))
        else:
            k = int(rng.integers(drop_len[0], drop_len[1] + 1)) + 1
        i = int(rng.integers(start_beat + 1, n - k - 1))
        if busy[i - 1:i + k + 1].any():
            continue
        busy[i:i + k] = True
        events.append((i, t, k))
        affected += k
    events.sort()
    out, truth = [], []
    j = 0
    for i, t, k in events:
        while j < i:
            out.append(rr[j])
            truth.append(0)
            j += 1
        seg = rr[i:i + k]
        if t == "missed" or t == "dropout":
            out.append(sum(seg))
            truth.append(1)
        elif t == "extra":
            u = rng.uniform(0.25, 0.75)
            out += [seg[0] * u, seg[0] * (1 - u)]
            truth += [1, 1]
        elif t == "ectopic":
            p = rng.uniform(*prem)
            out += [seg[0] * (1 - p), seg[1] + seg[0] * p]
            truth += [1, 1]
        else:  # burst
            span = sum(seg)
            kk = int(rng.integers(1, 2 * k + 1))
            cuts = np.sort(rng.uniform(0, span, kk - 1))
            parts = np.diff(np.concatenate([[0.0], cuts, [span]]))
            out += list(parts)
            truth += [1] * kk
        j = i + k
    while j < n:
        out.append(rr[j])
        truth.append(0)
        j += 1
    out = np.array(out)
    out = np.round(out / TICK_MS) * TICK_MS
    out = np.maximum(out, TICK_MS)
    return out, np.array(truth, int), affected


MIX_DEV = {"missed": 0.35, "extra": 0.25, "ectopic": 0.25, "burst": 0.10,
           "dropout": 0.05}
MIX_HELD = {"missed": 0.20, "extra": 0.35, "ectopic": 0.15, "burst": 0.20,
            "dropout": 0.10}


def scenario(rng, split):
    """Random scenario parameters. 'dev' and 'held' use different ranges.
    alpha and HR are coupled loosely as in running (high HR, low alpha),
    but both ranges overlap to avoid a deterministic relation."""
    if split == "dev":
        alpha = rng.uniform(0.40, 1.10)
        hr = rng.uniform(110, 185)
        sd_frac = rng.uniform(0.008, 0.04)
        rsa = rng.uniform(0.0, 0.015) * 60000.0 / hr
        resp = rng.uniform(0.35, 0.75)
        kind = rng.choice(["steady", "drift", "ramp", "sprint"],
                          p=[0.4, 0.3, 0.2, 0.1])
        prem = (0.15, 0.35)
        burst = (2, 5)
        mix = MIX_DEV
    else:
        alpha = rng.uniform(0.35, 1.15)
        hr = rng.uniform(100, 195)
        sd_frac = rng.uniform(0.005, 0.05)
        rsa = rng.uniform(0.0, 0.025) * 60000.0 / hr
        resp = rng.uniform(0.25, 0.85)
        kind = rng.choice(["steady", "drift", "ramp", "sprint", "intervals"],
                          p=[0.3, 0.25, 0.2, 0.15, 0.1])
        prem = (0.10, 0.40)
        burst = (2, 7)
        mix = MIX_HELD
    if kind == "ramp":
        hr = min(hr, 170.0)
    return dict(alpha=float(alpha), hr=float(hr), sd_frac=float(sd_frac),
                rsa=float(rsa), resp=float(resp), kind=str(kind),
                prem=prem, burst=burst, mix=mix)
