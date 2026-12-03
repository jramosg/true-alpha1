#!/usr/bin/env python3
"""Write store/beta_edge/PASTE_IN_PORTAL.txt: every text field of the Edge
beta listing in one file, in the order of the Connect IQ portal, to copy and
paste. Built from the single-field files so they cannot drift apart.

  python3 scripts/make_portal_paste.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BETA = ROOT / "store" / "beta_edge"
NAME_EN = "TrueAlpha1 — Live DFA α1 & Thresholds"
NAME_ES = "TrueAlpha1 — DFA α1 y Umbrales en Vivo"

SECTIONS = [
    ("APP NAME (English)", NAME_EN),
    ("APP NAME (Spanish)", NAME_ES),
    ("DESCRIPTION (English)", (BETA / "description_en.txt").read_text(encoding="utf-8")),
    ("DESCRIPTION (Spanish)", (BETA / "description_es.txt").read_text(encoding="utf-8")),
    ("WHAT'S NEW (English)", (BETA / "whats_new_en.txt").read_text(encoding="utf-8")),
    ("WHAT'S NEW (Spanish)", (BETA / "whats_new_es.txt").read_text(encoding="utf-8")),
]

HEADER = (
    "TrueAlpha1 1.1.0 (Edge beta): texts for the Connect IQ portal.\n"
    "Copy what is between two ##### lines, without the ##### lines.\n"
    "Plain text, no angle brackets (the portal rejects them).\n"
    "Limit: 4000 characters per field.\n"
)


def build():
    out = [HEADER]
    for title, body in SECTIONS:
        out.append(f"##### {title} ({len(body.strip())} chars) #####")
        out.append(body.strip())
    out.append("##### END #####\n")
    return "\n\n".join(out)


if __name__ == "__main__":
    (BETA / "PASTE_IN_PORTAL.txt").write_text(build(), encoding="utf-8")
    print("wrote", BETA / "PASTE_IN_PORTAL.txt")
