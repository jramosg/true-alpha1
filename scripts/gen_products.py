#!/usr/bin/env python3
"""Generate the <iq:products> block of manifest.xml from the Connect IQ SDK.

A product is a target when its device file says that a data field gets at
least MIN_HEAP bytes of heap, the device supports the manifest's
minApiLevel, and it is a watch (Edge bike computers and outdoor handhelds
are out of scope, see EXCLUDE_PREFIXES).

  gen_products.py            print the product ids (one per line)
  gen_products.py --write    rewrite the generated block inside manifest.xml
  gen_products.py --check    exit 1 if manifest.xml is not up to date

The block sits between the BEGIN/END GENERATED PRODUCTS comments; nothing
else in manifest.xml is touched.
"""

import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MANIFEST = os.path.join(ROOT, "manifest.xml")
DEVICES = os.path.expanduser(
    os.environ.get(
        "CONNECTIQ_DEVICES",
        "~/Library/Application Support/Garmin/ConnectIQ/Devices",
    )
)
MIN_HEAP = 131072
# Out of scope: bike computers and handheld GPS units.
EXCLUDE_PREFIXES = (
    "edge", "gpsmap", "oregon", "montana", "rino", "etrex",
)
# Devices that listed fine but failed to compile, with the reason.
EXCLUDE_IDS = {}
BEGIN = "<!-- BEGIN GENERATED PRODUCTS (scripts/gen_products.py) -->"
END = "<!-- END GENERATED PRODUCTS -->"


def manifest_min_api():
    text = open(MANIFEST, encoding="utf-8").read()
    m = re.search(r'minApiLevel="(\d+)\.(\d+)', text)
    return (int(m.group(1)), int(m.group(2))) if m else (3, 2)


def device_api(info):
    m = re.search(r"(\d+)\.(\d+)", info.get("deviceGroup", ""))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def products():
    min_api = manifest_min_api()
    out = []
    for dev in sorted(os.listdir(DEVICES)):
        path = os.path.join(DEVICES, dev, "compiler.json")
        if not os.path.exists(path) or dev.startswith(EXCLUDE_PREFIXES):
            continue
        if dev in EXCLUDE_IDS:
            continue
        info = json.load(open(path, encoding="utf-8"))
        limit = next(
            (a["memoryLimit"] for a in info.get("appTypes", [])
             if a.get("type") == "datafield"),
            0,
        )
        if limit >= MIN_HEAP and device_api(info) >= min_api:
            out.append((dev, limit))
    return out


def block(indent="            "):
    lines = [indent + BEGIN]
    lines += [f'{indent}<iq:product id="{d}"/>' for d, _ in products()]
    lines.append(indent + END)
    return "\n".join(lines)


def current_text():
    text = open(MANIFEST, encoding="utf-8").read()
    pat = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)
    if not pat.search(text):
        sys.exit("manifest.xml has no GENERATED PRODUCTS markers")
    return text, pat


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "":
        for dev, _ in products():
            print(dev)
        return 0
    text, pat = current_text()
    new = pat.sub(lambda _: block().lstrip(), text)
    if arg == "--check":
        if new != text:
            print("manifest.xml products are stale: run gen_products.py --write")
            return 1
        print(f"manifest.xml products up to date ({len(products())} devices)")
        return 0
    if arg == "--write":
        open(MANIFEST, "w", encoding="utf-8").write(new)
        print(f"wrote {len(products())} products to manifest.xml")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
