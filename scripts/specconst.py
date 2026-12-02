"""Read the constants of research/dfa/SPEC.md (section 2) as data.

Used by gen_test_data.py (the Monkey C test that compares every engine
constant with the SPEC) and by tests/verify_project.py (static check), so the
SPEC text is the single source of truth. Stdlib only.

constants() -> {NAME: (kind, value, hex)} with kind "int" or "float", value
the number from the table and hex the float32 bit pattern (8 hex digits,
taken from the table when it gives one, else computed from the decimal).
flags() -> {NAME: bool} for the on/off switches of the same table
(`true` / `false` instead of a number: PAIR_ENABLED, LOWHR_ENABLED,
SOFT_GAP_ENABLED). An integer may be written in hex (JUNC = `0x80`).
weights() -> [(n, value, hex, sxx, half)] for the W table.
"""

import os
import re
import struct

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SPEC = os.path.join(ROOT, "research", "dfa", "SPEC.md")


def f32_hex(x):
    return "%08x" % struct.unpack("<I", struct.pack("<f", float(x)))[0]


def _section(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _numbers(cell):
    """The literals in a cell: [(text, hex or None)], in order."""
    out = []
    for m in re.finditer(r"`(-?[\d.e+\-]+f?|0x[0-9a-f]{1,4})`(?:\s*\(`0x([0-9a-f]{8})`\))?",
                         cell):
        out.append((m.group(1), m.group(2)))
    return out


def listed_names():
    """Every name in the first column of the SPEC section 2 tables."""
    text = open(SPEC, encoding="utf-8").read()
    sec = _section(text, "## 2. Constantes", "Tabla `W[n]`")
    names = set()
    for line in sec.splitlines():
        if line.startswith("| `"):
            names.update(re.findall(r"`(\w+)`", _cells(line)[0]))
    return names


def constants():
    text = open(SPEC, encoding="utf-8").read()
    sec = _section(text, "## 2. Constantes", "Tabla `W[n]`")
    out = {}
    for line in sec.splitlines():
        if not line.startswith("| `"):
            continue
        cells = _cells(line)
        names = re.findall(r"`(\w+)`", cells[0])
        vals = _numbers(cells[1])
        if names == ["SCALES"] or len(names) != len(vals):
            continue
        for name, (lit, hx) in zip(names, vals):
            if re.fullmatch(r"-?\d+|0x[0-9a-f]{1,4}", lit):
                out[name] = ("int", int(lit, 0), None)
            else:
                v = float(lit.rstrip("f"))
                out[name] = ("float", v, hx or f32_hex(v))
    return out


def flags():
    text = open(SPEC, encoding="utf-8").read()
    sec = _section(text, "## 2. Constantes", "Tabla `W[n]`")
    out = {}
    for line in sec.splitlines():
        if not line.startswith("| `"):
            continue
        cells = _cells(line)
        names = re.findall(r"`(\w+)`", cells[0])
        m = re.fullmatch(r"\**`(true|false)`\**", cells[1])
        if len(names) == 1 and m:
            out[names[0]] = m.group(1) == "true"
    return out


def weights():
    text = open(SPEC, encoding="utf-8").read()
    sec = _section(text, "Tabla `W[n]`", "Códigos de marca")
    rows = []
    for line in sec.splitlines():
        cells = _cells(line)
        if len(cells) == 5 and re.fullmatch(r"\d+", cells[0]):
            hx = re.search(r"0x([0-9a-f]{8})", cells[2]).group(1)
            rows.append((int(cells[0]), float(cells[1]), hx,
                         float(cells[3]), float(cells[4])))
    return rows


if __name__ == "__main__":
    for k, v in constants().items():
        print(k, v)
    print(flags())
    for r in weights():
        print(r)
