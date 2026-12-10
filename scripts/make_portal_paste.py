#!/usr/bin/env python3
"""Write store/<version>/PASTE_IN_PORTAL.txt: every text field of a listing in
one file, in the order of the Connect IQ portal, to copy and paste. Built from
the single-field files of that version folder so they cannot drift apart.

  python3 scripts/make_portal_paste.py            every store/<version>/ folder
  python3 scripts/make_portal_paste.py 1.1.0      one version

Each store/<version>/ folder holds description_en.txt, description_es.txt,
whats_new_en.txt and whats_new_es.txt. Images are shared and stay in store/.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "store"
NAME_EN = "TrueAlpha1 — Live DFA α1 & Thresholds"
NAME_ES = "TrueAlpha1 — DFA α1 y Umbrales en Vivo"
VERSION_DIR = re.compile(r"^\d+\.\d+\.\d+$")


def versions():
    """Version folders under store/, oldest first."""
    found = [p.name for p in STORE.iterdir() if p.is_dir() and VERSION_DIR.match(p.name)]
    return sorted(found, key=lambda v: tuple(int(n) for n in v.split(".")))


def build(version):
    folder = STORE / version

    def read(name):
        return (folder / name).read_text(encoding="utf-8")

    sections = [
        ("APP NAME (English)", NAME_EN),
        ("APP NAME (Spanish)", NAME_ES),
        ("DESCRIPTION (English)", read("description_en.txt")),
        ("DESCRIPTION (Spanish)", read("description_es.txt")),
        ("WHAT'S NEW (English)", read("whats_new_en.txt")),
        ("WHAT'S NEW (Spanish)", read("whats_new_es.txt")),
    ]
    header = (
        f"TrueAlpha1 {version}: texts for the Connect IQ portal.\n"
        "Copy what is between two ##### lines, without the ##### lines.\n"
        "Plain text, no angle brackets (the portal rejects them).\n"
        "Limit: 4000 characters per field.\n"
    )
    out = [header]
    for title, body in sections:
        out.append(f"##### {title} ({len(body.strip())} chars) #####")
        out.append(body.strip())
    out.append("##### END #####\n")
    return "\n\n".join(out)


if __name__ == "__main__":
    for v in sys.argv[1:] or versions():
        target = STORE / v / "PASTE_IN_PORTAL.txt"
        target.write_text(build(v), encoding="utf-8")
        print("wrote", target)
