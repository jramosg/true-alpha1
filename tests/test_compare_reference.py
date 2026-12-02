"""Checks for scripts/compare_reference.py (no real data, no network).

Run as a plain script (no pytest needed):

    python3 -B tests/test_compare_reference.py

or with pytest (the test_* functions use plain asserts). Needs numpy and
scipy; fitdecode is optional (a stub module is used when it is missing, the
FIT reader is exercised with fake frames either way).

The "watch" is the float64 causal pipeline of research/dfa/dfa_ref.py fed
with a synthetic RR series from research/dfa/gen.py, evaluated like the
watch does (one value held between evaluations); the "reference" is the same
beats on another clock. This tests the comparison code, not physiology.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import traceback
import types
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "research", "dfa"))

import compare_reference as C  # noqa: E402
import dfa_ref as D  # noqa: E402
import gen as G  # noqa: E402

try:
    import fitdecode
except ImportError:                  # stub: only what the reader touches
    fitdecode = types.ModuleType("fitdecode")
    fitdecode.FIT_FRAME_DATAMESG = 1
    fitdecode.FitReader = None
    sys.modules["fitdecode"] = fitdecode

T0 = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------- fixtures
def sim_watch(wt, wrr, gap_before, refresh_s):
    """What the watch would show: causal pipeline, one record per second,
    alpha1 re-evaluated every `refresh_s` seconds and held in between."""
    pipe = D.Pipeline()
    n, i = len(wt), 0
    ts, a1, art, tr = [], [], [], []
    cur = (np.nan, np.nan, False)
    for tau in range(1, int(wt[-1]) + 1):
        while i < n and wt[i] <= tau:
            if gap_before[i]:
                pipe.mark_gap()
            pipe.add_beat(wrr[i])
            i += 1
        if tau % refresh_s == 0:
            a, _reason, _n, p, t = pipe.evaluate()
            cur = ((np.nan, np.nan, False) if a is None else (a, p, t))
        ts.append(tau)
        a1.append(cur[0])
        art.append(cur[1])
        tr.append(cur[2])
    flags = np.asarray(pipe.all_raw_flags(), int)[:i]
    return (np.array(ts, float), np.array(a1), np.array(art),
            np.array(tr, bool), flags, i)


@lru_cache(maxsize=None)
def make_pair(seed=7, dur=600, shift=7.5, art_pct=0.0, hole=None,
              trim_end=30.0, refresh_s=1):
    """Reference beats and a watch that started `shift` s later, stopped
    `trim_end` s earlier and (optionally) lost the beats in `hole`."""
    rng = np.random.default_rng(seed)
    rr = G.make_rr(rng, dur, 150.0, 0.9, 0.02)
    if art_pct:
        rr, _, _ = G.inject(rng, rr, art_pct, G.MIX_DEV, start_beat=20)
    ref_t = np.cumsum(rr) / 1000.0
    ref = C.Ref(ref_t, rr)
    keep = (ref_t - shift >= 0.5) & (ref_t <= ref_t[-1] - trim_end)
    k0 = int(np.flatnonzero(keep)[0])
    wt, wrr = ref_t[keep] - shift, rr[keep]
    gap_before = np.zeros(len(wt), bool)
    if hole:
        idx = np.flatnonzero(~((wt >= hole[0]) & (wt < hole[1])))
        wt, wrr = wt[idx], wrr[idx]
        gap_before = np.zeros(len(wt), bool)
        gap_before[np.searchsorted(wt, hole[1])] = True
    ts, a1, art, tr, flags, nfed = sim_watch(wt, wrr, gap_before, refresh_s)
    w = C.Watch(wt[:nfed], wrr[:nfed], flags, ts, a1, art, tr)
    return w, ref, {"k0": k0, "shift": shift}


def shifted_bias(w, delta):
    return C.Watch(w.beat_t, w.rr, w.flag, w.a1_t, w.a1 + delta, w.art,
                   w.trans)


# ---------------------------------------------- offset, bias, bias detection
def test_recovers_known_offset():
    w, ref, _ = make_pair()
    res = C.compare(w, ref)
    al = res["alignment"]
    assert abs(al["offset_s"] - 7.5) < 0.05, al
    assert al["quality"] == "good" and al["match_frac"] > 0.95, al
    assert al["ncc_peak"] > 0.5 and al["ncc_peak"] > al["ncc_second_peak"]
    # watch shorter than the reference on both sides
    assert len(w.rr) < len(ref.rr)


def test_recovers_offset_not_multiple_of_grid_and_negative():
    w, ref, _ = make_pair(shift=7.37)
    o = C.compare(w, ref)["alignment"]["offset_s"]
    assert abs(o - 7.37) < 0.05, o
    # watch clock ahead of the reference: negative offset
    swapped = C.estimate_offset(ref.beat_t, ref.rr, w.beat_t, w.rr)
    assert abs(swapped["offset_s"] + 7.37) < 0.05, swapped


def test_identical_beats_have_zero_bias_against_causal_reference():
    w, ref, _ = make_pair()
    res = C.compare(w, ref)
    st = res["methods"]["causal"]["stats"]
    assert st["n"] >= 60, st
    assert abs(st["bias"]) < 1e-6 and st["sd"] < 1e-6, st
    assert abs(st["rmse"]) < 1e-6
    assert res["methods"]["causal"]["gate"]["agreement"] >= 0.95
    # against the independent offline reference: small, not exactly zero
    lt = res["methods"]["lt"]["stats"]
    assert lt["n"] >= 30 and abs(lt["bias"]) < 0.05 and lt["sd"] < 0.10, lt
    assert lt["pearson"] > 0.6


def test_watch_hold_between_evaluations_stays_small():
    w, ref, _ = make_pair(refresh_s=10)
    st = C.compare(w, ref)["methods"]["causal"]["stats"]
    assert st["n"] >= 60 and abs(st["bias"]) < 0.03 and st["sd"] < 0.08, st


def test_detects_injected_alpha1_bias():
    w, ref, _ = make_pair()
    res = C.compare(shifted_bias(w, 0.12), ref)
    b = res["methods"]["causal"]["stats"]["bias"]
    assert abs(b - 0.12) < 0.005, b
    crit = {c["id"]: c for c in res["criteria"]}
    assert crit["C1"]["status"] == "FAIL", crit["C1"]
    assert C.verdict(res["criteria"]) == "FAIL"
    clean = {c["id"]: c for c in C.compare(w, ref)["criteria"]}
    assert clean["C1"]["status"] == "PASS" and clean["C2"]["status"] == "PASS"


def test_manual_offset_override():
    w, ref, _ = make_pair()
    al = C.compare(w, ref, offset=7.5)["alignment"]
    assert al["mode"] == "manual" and al["offset_s"] == 7.5
    assert al["match_frac"] > 0.95
    wrong = C.compare(w, ref, offset=12.0)
    assert wrong["alignment"]["quality"] == "weak"
    crit = {c["id"]: c for c in wrong["criteria"]}
    assert crit["C0"]["status"] == "FAIL"


def test_unequal_lengths_and_signal_gap():
    full, ref, _ = make_pair()
    w, ref2, _ = make_pair(hole=(250.0, 270.0))
    res = C.compare(w, ref2)
    assert abs(res["alignment"]["offset_s"] - 7.5) < 0.05, res["alignment"]
    ok = C.compare(full, ref)
    st, st0 = res["methods"]["causal"], ok["methods"]["causal"]
    assert st["stats"]["n"] < st0["stats"]["n"]
    # after the hole the watch restarts its 120 s warm-up, the reference
    # does not: watch invalid while reference valid
    assert st["gate"]["ref_only"] >= 15, st["gate"]
    assert st["gate"]["agreement"] < 0.95
    crit = {c["id"]: c for c in res["criteria"]}
    assert crit["C4"]["status"] == "FAIL", crit["C4"]


def test_artifact_flags_match_the_causal_corrector():
    w, ref, _ = make_pair(art_pct=3.0)
    res = C.compare(w, ref)
    fl = res["flags"]
    assert fl["n_matched"] >= 0.98 * len(w.rr)
    assert fl["vs_causal"]["ref_flagged"] >= 20
    assert fl["vs_causal"]["precision"] >= 0.97
    assert fl["vs_causal"]["recall"] >= 0.97
    g = fl["vs_lt_gross"]
    assert g["ref_flagged"] >= 20 and g["recall_tol1"] >= 0.8, g
    assert {c["id"]: c for c in res["criteria"]}["C5"]["status"] == "PASS"


# --------------------------------------------------------------- helpers
def test_downward_crossings_and_hysteresis():
    t = np.arange(0.0, 300.0, 5.0)
    a = 0.9 - 0.3 * t / 300.0           # crosses 0.75 at t = 150
    ev = C.downward_crossings(t, a, 0.75)
    assert len(ev) == 1 and 150.0 <= ev[0] <= 160.0, ev
    # noise around the threshold must not create a string of events
    noisy = np.where(np.arange(len(t)) % 2 == 0, 0.76, 0.74)
    assert C.downward_crossings(t, noisy, 0.75) == []
    nan_a = a.copy()
    nan_a[31:34] = np.nan               # invalid points break the run
    assert len(C.downward_crossings(t, nan_a, 0.75)) <= 1


def test_flag_agreement_counts():
    wf = np.array([1, 1, 0, 0, 0, 1, 0, 0], bool)
    rf = np.array([1, 0, 1, 0, 0, 0, 0, 0], bool)
    a = C.flag_agreement(wf, rf)
    assert (a["tp"], a["fp"], a["fn"], a["tn"]) == (1, 2, 1, 4)
    assert a["precision"] == 1 / 3 and a["recall"] == 0.5
    assert a["precision_tol1"] == 2 / 3 and a["recall_tol1"] == 1.0


def test_paired_stats_known_values():
    r = np.linspace(0.5, 1.0, 50)
    s = C.paired_stats(r + 0.1, r)
    assert abs(s["bias"] - 0.1) < 1e-12 and s["sd"] < 1e-12
    assert abs(s["pearson"] - 1.0) < 1e-12 and abs(s["spearman"] - 1.0) < 1e-12
    assert C.paired_stats([0.7], [0.6])["pearson"] is None


# ----------------------------------------------------- reference reader
def _rr_text(rr):
    return "\n".join(f"{v:.1f}" for v in rr) + "\n"


def test_reference_reader_formats():
    rr = np.round(750 + 40 * np.sin(np.arange(60) / 4.0))
    r = C.read_reference(_rr_text(rr))
    assert np.allclose(r.rr, rr)
    assert np.allclose(r.beat_t, np.cumsum(rr) / 1000.0)
    r = C.read_reference("\n".join(f"{v / 1000:.3f}" for v in rr))
    assert np.allclose(r.rr, rr, atol=0.6) and any("seconds" in n
                                                   for n in r.notes)
    t = 100.0 + np.cumsum(rr) / 1000.0
    rows = "\n".join(f"{a:.3f},{b:.0f}" for a, b in zip(t, rr))
    r = C.read_reference("Time (s),RR (ms)\n" + rows)
    assert np.allclose(r.rr, rr) and np.allclose(np.diff(r.beat_t),
                                                 rr[1:] / 1000.0, atol=1e-6)
    r = C.read_reference("time_ms;rr_ms\n" + "\n".join(
        f"{1.7e12 + a * 1000:.0f};{b:.0f}" for a, b in zip(t, rr)))
    assert np.allclose(r.rr, rr) and np.allclose(np.diff(r.beat_t),
                                                 rr[1:] / 1000.0, atol=1e-3)
    r = C.read_reference(rows.replace(",", "\t"))      # headerless 2 cols
    assert np.allclose(r.rr, rr)
    r = C.read_reference("# Elite HRV export\n" + _rr_text(rr))
    assert len(r.rr) == 60
    iso = "\n".join(f"2026-12-01T08:00:{i % 60:02d}.000;{i};{b:.0f}"
                    for i, b in enumerate(rr))
    r = C.read_reference("Phone timestamp;HR [bpm];RR-interval [ms]\n" + iso)
    assert np.allclose(r.rr, rr) and any("not numeric" in n for n in r.notes)
    for bad in ("", "abc\ndef\n", "1\n2\n3\n"):
        try:
            C.read_reference(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted bad reference {bad!r}")


def test_reference_gap_from_time_column_splits_segments():
    rr = np.full(200, 800.0)
    t = np.cumsum(rr) / 1000.0
    t[100:] += 30.0                       # 30 s hole in the time column
    txt = "time,rr\n" + "\n".join(f"{a:.3f},{b:.0f}" for a, b in zip(t, rr))
    r = C.read_reference(txt)
    assert C.seg_bounds(r.beat_t, r.rr) == [(0, 100), (100, 200)]


# ------------------------------------------------------- FIT reader (fake)
class _Field:
    def __init__(self, name, value):
        self.name, self.value = name, value


class _Frame:
    frame_type = fitdecode.FIT_FRAME_DATAMESG

    def __init__(self, name, **values):
        self.name = name
        self.fields = [_Field(k, v) for k, v in values.items()]


def _record(t_s, rr=None, flags=None, a1=-1.0, art=-1.0, trans=0,
            ticks=None):
    vals = {"timestamp": T0 + timedelta(seconds=float(t_s)),
            "heart_rate": 150, "alpha1": a1, "artifact_pct": art,
            "transitional": trans}
    if rr is not None:
        n = len(rr)
        vals["rr_ms"] = list(rr) + [0] * (6 - n)
        vals["rr_flag"] = list(flags or [0] * n) + [0] * (
            6 - len(flags or rr))
    if ticks is not None:
        vals["rr_ticks"] = list(ticks)
    return _Frame("record", **vals)


@contextlib.contextmanager
def fake_fit(frames):
    old = fitdecode.FitReader
    fitdecode.FitReader = lambda *_a, **_k: iter(frames)
    try:
        yield
    finally:
        fitdecode.FitReader = old


def _steady(a, b):
    return [_record(float(t), [500.0, 500.0]) for t in range(a, b)]


def test_fit_reader_fields_and_sentinels():
    frames = [_record(0, [500.0, 500.0], [0, 3], a1=-1.0, art=-1.0),
              _record(1, [510.0], [4], a1=0.82, art=1.5, trans=1),
              _record(2), _FrameNoDev(3)]
    with fake_fit(frames):
        w = C.read_watch_fit(b"")
    assert w.rr.tolist() == [500.0, 500.0, 510.0]
    assert w.flag.tolist() == [0, 3, 4]
    assert np.allclose(np.diff(w.beat_t), [0.5, 0.51])
    assert np.isnan(w.a1[0]) and w.a1[1] == 0.82 and np.isnan(w.a1[2])
    assert np.isnan(w.art[0]) and w.art[1] == 1.5
    assert w.trans.tolist()[:2] == [False, True]


def _FrameNoDev(t):                      # a plain record without TA1 fields
    return _Frame("record", timestamp=T0 + timedelta(seconds=t),
                  heart_rate=150)


def test_fit_reader_pause_with_and_without_gap_marker():
    resume = _record(50, [0, 500.0, 500.0], [6, 0, 0])
    with fake_fit(_steady(0, 30) + [resume] + _steady(51, 90)):
        marked = C.read_watch_fit(b"")
    with fake_fit(_steady(0, 30) + _steady(50, 90)):
        plain = C.read_watch_fit(b"")
    for w in (marked, plain):
        step = np.diff(w.beat_t)
        assert abs(step.max() - 21.0) < 0.1, step.max()      # one gap
        assert (step > 1.0).sum() == 1
        assert C.seg_bounds(w.beat_t, w.rr) == [(0, 60), (60, len(w.rr))]
    assert any("GAP marker" in n for n in marked.notes)
    assert any("without a GAP marker" in n for n in plain.notes)


def test_fit_reader_prefers_rr_ticks_over_rr_ms():
    # New builds write rr_ticks only, old ones rr_ms only (the other tests);
    # a file with both reads the ticks. 1 tick = 1000/1024 ms.
    tk = [800, 801, 802, 803]
    ms = [float(round(t * 1000.0 / 1024.0)) for t in tk]
    exact = [t * 1000.0 / 1024.0 for t in tk]
    assert ms != exact
    ok = [_record(0, ms, ticks=tk + [0, 0]),          # ticks win
          _record(1, ms, [0, 6, 0, 0], ticks=[800, 0, 802, 803, 0, 0])]
    with fake_fit(ok):
        w = C.read_watch_fit(b"")
    assert w.rr.tolist() == exact + [800 * 1000.0 / 1024.0,
                                     802 * 1000.0 / 1024.0,
                                     803 * 1000.0 / 1024.0], w.rr
    assert w.flag.tolist() == [0, 0, 0, 0, 0, 0, 0]   # the GAP slot is skipped
    # A record whose ticks have another slot count falls back to rr_ms, and a
    # file without rr_ticks reads as before.
    odd = [_record(0, ms, ticks=tk), _record(1, ms)]
    with fake_fit(odd):
        w = C.read_watch_fit(b"")
    assert w.rr.tolist() == ms + ms, w.rr
    # A new-style file has rr_ticks and rr_flag but no rr_ms at all.
    only = [_record(0, ms, [0, 6, 0, 0], ticks=[800, 0, 802, 803, 0, 0])]
    only[0].fields = [f for f in only[0].fields if f.name != "rr_ms"]
    assert "rr_ms" not in [f.name for f in only[0].fields]
    with fake_fit(only):
        w = C.read_watch_fit(b"")
    assert w.rr.tolist() == [800 * 1000.0 / 1024.0, 802 * 1000.0 / 1024.0,
                             803 * 1000.0 / 1024.0], w.rr
    # An invalid tick slot (65535) is skipped, not turned into 64 s of RR.
    bad = [_record(0, ms, ticks=[800, 65535, 802, 0, 0, 0])]
    with fake_fit(bad):
        w = C.read_watch_fit(b"")
    assert w.rr.tolist() == [800 * 1000.0 / 1024.0, 802 * 1000.0 / 1024.0]


def test_fit_reader_rejects_files_without_rr():
    with fake_fit([_FrameNoDev(0), _FrameNoDev(1)]):
        try:
            C.read_watch_fit(b"")
        except ValueError as exc:
            assert "rr_ms" in str(exc)
        else:
            raise AssertionError("accepted a FIT without rr_ms")


def _frames_from_watch(w):
    frames = []
    for r in range(len(w.a1_t)):
        t = w.a1_t[r]
        m = (w.beat_t > t - 1.0) & (w.beat_t <= t)
        idx = np.flatnonzero(m)[:6]
        a = w.a1[r]
        frames.append(_record(
            t, [float(round(v)) for v in w.rr[idx]],
            [int(v) for v in w.flag[idx]],
            a1=-1.0 if not np.isfinite(a) else float(a),
            art=-1.0 if not np.isfinite(w.art[r]) else float(w.art[r]),
            trans=int(w.trans[r])))
    return frames


def test_end_to_end_cli_with_fake_fit_and_reference_file():
    w, ref, meta = make_pair()
    # whole-ms RR in both files, as a real recorder would write them
    ref_r = C.Ref(ref.beat_t, np.round(ref.rr))
    frames = _frames_from_watch(w)
    with tempfile.TemporaryDirectory() as d:
        fit = os.path.join(d, "run.fit")
        txt = os.path.join(d, "ref.csv")
        md, js = os.path.join(d, "report.md"), os.path.join(d, "out.json")
        open(fit, "wb").close()
        with open(txt, "w") as fh:
            fh.write("RR\n" + "\n".join(f"{v:.0f}" for v in ref_r.rr) + "\n")
        buf = io.StringIO()
        with fake_fit(frames), contextlib.redirect_stdout(buf):
            code = C.main([fit, txt, "--out", md, "--json", js])
        assert code == 0
        report = open(md).read()
        data = open(js).read()
    assert report.strip() == buf.getvalue().strip()
    for needle in ("Time alignment", "Validity gate", "LoA low",
                   "does not validate physiology", "Acceptance criteria",
                   "| C1 |", "Overall:"):
        assert needle in report, needle
    assert "PASS" in report or "FAIL" in report
    j = json.loads(data)                  # valid JSON: no NaN literals
    assert "NaN" not in data and "caveat" in j
    assert j["alignment"]["quality"] == "good"
    # beat clock of the FIT starts at the first beat: offset is the end
    # time of the beat before the first kept one (+- the record rounding)
    exp = float(ref.beat_t[meta["k0"] - 1])
    assert abs(j["alignment"]["offset_s"] - exp) < 0.1, (
        j["alignment"]["offset_s"], exp)
    st = j["methods"]["causal"]["stats"]
    assert st["n"] >= 50 and abs(st["bias"]) < 0.02, st


def test_cli_reports_unreadable_input_without_traceback():
    with tempfile.TemporaryDirectory() as d:
        fit = os.path.join(d, "x.fit")
        txt = os.path.join(d, "ref.txt")
        open(fit, "wb").close()
        open(txt, "w").write("")
        err = io.StringIO()
        with fake_fit([_FrameNoDev(0)]), contextlib.redirect_stderr(err):
            assert C.main([fit, txt]) == 2
        assert "error:" in err.getvalue()


# ----------------------------------------------------------------- runner
def main():
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_") and callable(f)]
    fails = 0
    for name, fn in tests:
        try:
            fn()
        except Exception:                # noqa: BLE001
            fails += 1
            print(f"[FAIL] {name}")
            traceback.print_exc()
        else:
            print(f"[ OK ] {name}")
    print(f"{len(tests) - fails}/{len(tests)} checks passed"
          if not fails else f"{fails} of {len(tests)} checks FAILED")
    if not fails:
        print("ALL CHECKS PASSED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
