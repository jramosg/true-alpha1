"""Shared helpers: deterministic parallel map and result files."""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
sys.path.insert(0, HERE)


def pmap(fn, items, workers=None):
    """Order-preserving parallel map. Each item must carry its own seed so
    results do not depend on scheduling."""
    items = list(items)
    workers = workers or min(10, os.cpu_count() or 1)
    if workers <= 1 or len(items) < 4:
        return [fn(it) for it in items]
    chunk = max(1, len(items) // (workers * 8))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, items, chunksize=chunk))


class Out:
    """Collects lines, prints them and writes results/<name>.txt."""

    def __init__(self, name):
        self.name = name
        self.lines = []

    def __call__(self, *parts):
        s = " ".join(str(p) for p in parts)
        print(s, flush=True)
        self.lines.append(s)

    def save(self):
        os.makedirs(RESULTS, exist_ok=True)
        with open(os.path.join(RESULTS, self.name + ".txt"), "w") as f:
            f.write("\n".join(self.lines) + "\n")


def fmt_table(header, rows):
    """Markdown table as a list of lines."""
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join("---:" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return out
