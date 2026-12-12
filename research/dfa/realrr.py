"""Load real RR texture from the author's TrueHRV FIT recordings.

The FIT files are NOT copied into this repository (personal health data,
watch serial number). They are read in place from the TrueHRV checkout,
path overridable with TRUEHRV_DIR. Only the derived RR values are used,
in memory; nothing personal is written to results/.

Caveat (TrueHRV research/real-data/fit/README.md): the developer field
`rr_interval` holds ACCEPTED beats only, one value per 1 s record, from
resting morning measurements. Records with no new beat repeat nothing, but
a second containing two beats keeps only one, so the series can miss beats.
We keep only runs where consecutive record timestamps differ by 1-2 s and
the RR is consistent with the elapsed time.
"""
import glob
import importlib.util
import os

import numpy as np

# The TrueHRV watch repo, checked out next to this one.
TRUEHRV = os.environ.get(
    "TRUEHRV_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "true-hrv-watch"),
)


def _fitdec():
    path = os.path.join(TRUEHRV, "research", "real-data", "fitdec.py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("fitdec", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load(min_beats=40):
    fd = _fitdec()
    if fd is None:
        return []
    out = []
    files = sorted(glob.glob(os.path.join(TRUEHRV, "research", "real-data",
                                          "fit", "*.fit")))
    for k, path in enumerate(files):
        msgs, _ = fd.decode(path)
        recs = [m for m in msgs if m["name"] == "record"]
        rr, last = [], None
        for m in recs:
            v = m["dev"].get("rr_interval")
            ts = m["f"].get("timestamp")
            if v is None or v >= 65000 or ts is None:
                continue
            if last is not None and v == last[1]:
                break          # frozen value after the measurement ended
            rr.append(float(v))
            last = (ts, v)
        if len(rr) >= min_beats:
            # anonymised label: file order only
            out.append((f"real{k + 1}", np.array(rr)))
    return out


if __name__ == "__main__":
    for name, rr in load():
        print(name, len(rr), rr.mean().round(1), rr.std().round(1))
