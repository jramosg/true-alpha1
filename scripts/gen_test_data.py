#!/usr/bin/env python3
"""Convert the DFA test vectors into resources for the Monkey C unit tests.

Reads research/dfa/vectors/*.json (read-only) and writes, under --out
(default tests-mc/generated, git-ignored, never part of a debug or release
build: only test.jungle points at it):

  resources/jsondata/V01..V28.json  one compact JSON per vector
  resources/jsondata/S01.json       a 10 minute stream (see below)
  resources/jsondata.xml            the <jsonData> resource list
  source/Vectors.mc                 Vectors.load(i), Vectors.stream() and one
                                    (:test) function per vector

The stream S01 is a 150 -> 180 bpm run of 600 s with about 2 % artifacts and
one signal gap at 360 s, generated with a fixed seed by research/dfa/gen.py
and evaluated by the independent float32 port (research/dfa/dfa_f32.py). Its
beats arrive grouped per second and the engine is driven through tick()
exactly as the data field does (one phase per second, an evaluation every 5
s), so the expected value of an evaluation is the one the float32 port gives
for the window at its first phase, whatever beats arrive while it runs.

Compact vector schema (hex strings have no 0x, 8 digits):
  name, ticks[], gaps[], gapMs[] input: RR in 1/1024 s, gap before beat i and
                                 the length of that hole in ms (-1: unknown:
                                 input.mark_gap_ms, absent = -1 for all)
  lowHr                          only when the vector carries
                                 config.LOWHR_ENABLED (vectors 21, 22: 1;
                                 SPEC 4.4.2): the harness switches the rule
                                 to that value before replaying (a vector
                                 without it uses the engine's default)
  eAfter[], eReason[], eN[], eArt[], eTrans[], eAlpha[]   evaluations
      (eAlpha is "" when no alpha1 is expected; reason codes are
      Alpha1Reason: ok 0, warmup 1, few_beats 2, artifacts 3, burst 4,
      degenerate 5, gaps 6)
  raw[]                          verdict of each raw beat (0 if still pending)
  cHex                           every corrected beat, float32 hex, joined
  cFlags[]                       the verdict of each corrected beat
Stream only: perTick[] (beats arriving before the tick's compute()),
  eTick[] (tick of the evaluation's first phase), eDone[] (tick when its
  result must be visible).

All the vectors are replayed (the soft-gap mode of SPEC 4.6.1 is part of
the product). Any config key of a vector must be in CONFIG_KEYS, else the
script stops: the harness has to be taught what it means first.

  gen_test_data.py [--out DIR] [--no-stream]
"""

import argparse
import glob
import json
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import specconst  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DFA = os.path.join(ROOT, "research", "dfa")
REASONS = {"ok": 0, "warmup": 1, "few_beats": 2, "artifacts": 3, "burst": 4,
           "degenerate": 5, "gaps": 6}
STREAM_SEED = 20261129
STREAM_SECONDS = 600
STREAM_GAP_TICK = 360
N_VECTORS = 28    # research/dfa/vectors/*.json, all replayed
# config keys of a vector the harness knows how to apply (key in the vector
# JSON -> key in the compact schema). A new one must be wired in
# tests-mc/source/Harness.mc (Session.initialize) before it is listed here.
CONFIG_KEYS = {"LOWHR_ENABLED": "lowHr"}


def engine_period():
    """compute() calls per evaluation, from source/Limits.mc."""
    with open(os.path.join(ROOT, "source", "Limits.mc"), encoding="utf-8") as f:
        return int(re.search(r"const ENGINE_PERIOD = (\d+);", f.read()).group(1))


def hex8(v):
    return "%08x" % struct.unpack("<I", struct.pack("<f", float(v)))[0]


def strip0x(h):
    assert h.startswith("0x") and len(h) == 10, h
    return h[2:]


def dumps(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n"


def f32_ms(ticks):
    import numpy as np
    f = np.float32
    return [f(f(f(t) * f(1000.0)) / f(1024.0)) for t in ticks]


def convert_vector(path):
    v = json.load(open(path))
    inp, exp = v["input"], v["expected"]
    # The MC side computes rr = (ticks * 1000.0f) / 1024.0f, exact in float32
    # (ticks * 125 < 2^24); the vector carries the same number.
    assert all(t * 1000.0 / 1024.0 == b
               for t, b in zip(inp["rr_ticks"], inp["rr_ms"])), path
    ev = exp["evaluations"]
    cfg = v.get("config", {})
    unknown = sorted(set(cfg) - set(CONFIG_KEYS))
    if unknown:
        sys.exit(f"{path}: config {unknown} is not applied by the harness")
    gaps = inp["mark_gap_before_beat"]
    gap_ms = inp.get("mark_gap_ms", [-1] * len(gaps))
    assert len(gap_ms) == len(gaps), path
    out = {
        "name": v["name"],
        "ticks": inp["rr_ticks"],
        "gaps": gaps,
        "gapMs": gap_ms,
        "eAfter": [e["after_beat"] for e in ev],
        "eReason": [REASONS[e["reason"]] for e in ev],
        "eN": [e["n"] for e in ev],
        "eArt": [strip0x(e["art_pct_hex"]) for e in ev],
        "eTrans": [1 if e["transitional"] else 0 for e in ev],
        "eAlpha": [strip0x(e["alpha1_hex"]) if "alpha1_hex" in e else ""
                   for e in ev],
        "raw": exp["raw_flags"],
        "cHex": "".join(strip0x(h) for h in exp["corrected_hex"]),
        "cFlags": exp["corrected_flags"],
    }
    for key, short in CONFIG_KEYS.items():
        if key in cfg:
            out[short] = 1 if cfg[key] else 0
    return out


def build_stream():
    """The 10 minute stream, expected values from the float32 port."""
    import numpy as np
    sys.path.insert(0, DFA)
    import dfa_f32 as F  # noqa: E402
    import gen as G  # noqa: E402

    rng = np.random.default_rng(STREAM_SEED)
    # +30 bpm over the run: 150 -> 180 bpm.
    rr = G.make_rr(rng, STREAM_SECONDS + 5, 150.0, 0.8, 0.02,
                   kind=lambda t: 30.0 * np.minimum(t / STREAM_SECONDS, 1.0),
                   rsa_ms=8.0, resp_hz=0.55)
    rr, _, _ = G.inject(rng, rr, 2.0, G.MIX_HELD)
    ticks = [max(1, int(round(float(x) * 1024.0 / 1000.0))) for x in rr]
    ms = f32_ms(ticks)
    end = np.cumsum([float(x) for x in ms])
    arrival = [int(math.ceil(e / 1000.0)) for e in end]
    keep = [i for i, a in enumerate(arrival) if a <= STREAM_SECONDS]
    ticks = [ticks[i] for i in keep]
    ms = [ms[i] for i in keep]
    arrival = [arrival[i] for i in keep]
    period = engine_period()
    n_ticks = STREAM_SECONDS + period
    per_tick = [0] * n_ticks
    for a in arrival:
        per_tick[a] += 1
    assert max(per_tick) <= 6, max(per_tick)       # RR_SLOTS per compute()
    gap_idx = next(i for i, a in enumerate(arrival) if a >= STREAM_GAP_TICK)

    q = F.Alpha1F32()
    evals = []
    i = 0
    for c in range(n_ticks):
        for _ in range(per_tick[c]):
            if i == gap_idx:
                q.mark_gap()
            q.add_beat(ms[i])
            i += 1
        if c % period == 0:
            a, reason, n, art, tr = q.evaluate()
            done = c + period - 1 if reason in ("ok", "degenerate") else c
            evals.append((c, done, a, reason, n, art, tr))
    assert i == len(ms)
    reasons = sorted(set(e[3] for e in evals))
    assert "ok" in reasons and "warmup" in reasons, reasons
    return {
        "name": "S01_stream_10min",
        "ticks": ticks,
        "gaps": [gap_idx],
        "gapMs": [-1],
        "perTick": per_tick,
        "eTick": [e[0] for e in evals],
        "eDone": [e[1] for e in evals],
        "eReason": [REASONS[e[3]] for e in evals],
        "eN": [e[4] for e in evals],
        "eArt": [hex8(e[5]) for e in evals],
        "eTrans": [1 if e[6] else 0 for e in evals],
        "eAlpha": [hex8(e[2]) if e[2] is not None else "" for e in evals],
        "raw": q.raw_flags,
        "cHex": "".join(hex8(v) for v, _ in q.out_log),
        "cFlags": [f for _, f in q.out_log],
    }


def spec_constants_test():
    """A (:test) comparing every engine constant with SPEC.md section 2."""
    out = ["(:test)",
           "function t_spec_constants(logger as Test.Logger) as Boolean {",
           "    var t = new Tally();"]
    for name, (kind, val, hx) in specconst.constants().items():
        if kind == "int":
            out.append(f'    t.num("{name}", Alpha1Engine.{name}, {val});')
        else:
            out.append(f'    t.flt("{name}", Alpha1Engine.{name}, "{hx}");')
    for name, val in specconst.flags().items():
        out.append(f'    t.num("{name}", Alpha1Engine.{name} ? 1 : 0, '
                   f'{1 if val else 0});')
    for n, _, hx, sxx, half in specconst.weights():
        out.append(f'    t.flt("W[{n}]", Alpha1Engine.W[{n - 4}], "{hx}");')
    out += ['    return t.report("spec_constants", logger);', "}", ""]
    return out


def ln_table():
    """(x, ln x) pairs: ln as dfa_f32.ln32 computes it (the correctly
    rounded float32 of the natural log of the float32 argument)."""
    xs = []
    for e in range(-20, 21):
        for m in range(0, 1024, 61):
            xs.append((1024 + m) / 1024.0 * 2.0 ** e)
    for k in range(1, 9):
        xs += [1.0 + k * 2.0 ** -23, 1.0 - k * 2.0 ** -24]
    xs += [1.0e-6, 0.2, 0.24, 5.0, 17.5, 4096.0, 1.0e5, 1.0e6, 1.0e7]
    px = [hex8(x) for x in xs]
    py = [hex8(math.log(struct.unpack("<f", struct.pack("<f", x))[0]))
          for x in xs]
    return "".join(px), "".join(py)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "tests-mc",
                                                  "generated"))
    ap.add_argument("--no-stream", action="store_true",
                    help="skip the stream (it needs numpy)")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(DFA, "vectors", "*.json")))
    if len(files) != N_VECTORS:
        sys.exit(f"expected {N_VECTORS} vectors in {DFA}/vectors, "
                 f"found {len(files)}")
    jd = os.path.join(args.out, "resources", "jsondata")
    names = []
    for k, path in enumerate(files, 1):
        vec = convert_vector(path)
        names.append(vec["name"])
        write(os.path.join(jd, f"V{k:02d}.json"), dumps(vec))
    ids = [f"V{k:02d}" for k in range(1, len(files) + 1)]
    if not args.no_stream:
        write(os.path.join(jd, "S01.json"), dumps(build_stream()))
        ids.append("S01")

    xml = ['<resources>']
    for i in ids:
        xml.append(f'    <jsonData id="{i}" filename="jsondata/{i}.json"/>')
    xml.append('</resources>')
    write(os.path.join(args.out, "resources", "jsondata.xml"),
          "\n".join(xml) + "\n")

    mc = ["// GENERATED by scripts/gen_test_data.py. Do not edit, do not "
          "commit.",
          "import Toybox.Lang;", "import Toybox.Test;",
          "import Toybox.WatchUi;", "", "module Vectors {",
          "    const COUNT = %d;" % len(files), "    const NAMES = ["]
    mc += [f'        "{n}",' for n in names]
    mc[-1] = mc[-1].rstrip(",")
    lx, ly = ln_table()
    mc += ["    ] as Array<String>;", "",
           f'    const LN_X = "{lx}";', f'    const LN_Y = "{ly}";', "",
           "    function load(i as Number) as Dictionary {"]
    for k in range(len(files)):
        mc += [f"        if (i == {k}) {{",
               f"            return WatchUi.loadResource(Rez.JsonData.V{k + 1:02d})"
               " as Dictionary;",
               "        }"]
    mc += ["        return WatchUi.loadResource(Rez.JsonData.V01) as "
           "Dictionary;", "    }", ""]
    if not args.no_stream:
        mc += ["    function stream() as Dictionary {",
               "        return WatchUi.loadResource(Rez.JsonData.S01) as "
               "Dictionary;", "    }"]
    mc += ["}", ""]
    mc += spec_constants_test()
    for k, n in enumerate(names):
        mc += ["(:test)",
               f"function t_vec_{n}(logger as Test.Logger) as Boolean {{",
               f"    return Harness.runVector({k}, logger);", "}", ""]
    if not args.no_stream:
        mc += ["(:test)",
               "function t_stream_10min(logger as Test.Logger) as Boolean {",
               "    return Harness.runStream(Vectors.stream(), logger);",
               "}", ""]
    write(os.path.join(args.out, "source", "Vectors.mc"), "\n".join(mc))
    print(f"wrote {len(files)} vectors"
          + ("" if args.no_stream else " and the stream")
          + f" to {os.path.relpath(args.out, ROOT)}")


if __name__ == "__main__":
    main()
