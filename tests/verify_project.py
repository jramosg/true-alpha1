#!/usr/bin/env python3
"""Static verification of the TrueAlpha1 project (stdlib only).

Checks the manifest, resources, EN/ES strings, settings, FIT fields, the Monkey
C sources (forbidden APIs, bounded buffers, debug-only replay, the pieces of
the TrueHRV receivers that must survive) and version consistency. It does not
compile anything; `--build` additionally compiles a release .prg and checks
that the replay code is not in it (needs the Connect IQ SDK and a key in
$CONNECTIQ_KEY).

  python3 tests/verify_project.py [--build]
"""

import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
IQ = "{http://www.garmin.com/xml/connectiq}"
ERRORS = []


def fail(msg):
    ERRORS.append(msg)
    print(f"[FAIL] {msg}")


def ok(msg):
    print(f"[ OK ] {msg}")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def exists(rel):
    return os.path.exists(os.path.join(ROOT, rel))


def strip_mc(src):
    """Source without strings and comments."""
    return re.sub(
        r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',
        lambda m: '""' if m.group(0).startswith('"') else "",
        src,
        flags=re.S,
    )


def mc_files():
    out = {}
    for name in sorted(os.listdir(os.path.join(ROOT, "source"))):
        if name.endswith(".mc"):
            out[name] = read(f"source/{name}")
    return out


def function_body(src, name):
    """Text of the first function called `name` (brace matched), or None."""
    m = re.search(r"function\s+" + re.escape(name) + r"\s*\(", src)
    if not m:
        return None
    i = src.index("{", m.end())
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[i : j + 1]
    return None


# --------------------------------------------------------------------------
# manifest, resources
# --------------------------------------------------------------------------


def check_manifest():
    root = ET.parse(os.path.join(ROOT, "manifest.xml")).getroot()
    app = root.find(f"{IQ}application")
    if app is None:
        fail("manifest.xml: no iq:application")
        return None
    a = app.attrib
    expect = {
        "id": "14b10cb1-e3df-4541-b428-ea0ec54d87ff",
        "type": "datafield",
        "entry": "Alpha1App",
        "name": "@Strings.AppName",
        "launcherIcon": "@Drawables.LauncherIcon",
    }
    for k, v in expect.items():
        if a.get(k) != v:
            fail(f"manifest.xml: {k}={a.get(k)!r}, expected {v!r}")
    major, minor = (int(x) for x in a["minApiLevel"].split(".")[:2])
    if (major, minor) < (3, 1):
        fail("manifest.xml: minApiLevel below 3.1.0 (BluetoothLowEnergy)")
    perms = sorted(p.attrib["id"] for p in app.iter(f"{IQ}uses-permission"))
    if perms != ["Ant", "BluetoothLowEnergy", "FitContributor"]:
        fail(f"manifest.xml: permissions {perms}")
    langs = sorted(el.text for el in app.iter(f"{IQ}language"))
    if langs != ["eng", "spa"]:
        fail(f"manifest.xml: languages {langs}")
    products = [p.attrib["id"] for p in app.iter(f"{IQ}product")]
    if len(products) != len(set(products)):
        fail("manifest.xml: duplicate products")
    if not exists("source/Alpha1App.mc") or "class Alpha1App" not in read(
        "source/Alpha1App.mc"
    ):
        fail("manifest.xml: entry class Alpha1App not found")
    ok(f"manifest: datafield, {len(products)} products, permissions {perms}")

    # Products must match the generator (and so the SDK device files).
    gen = subprocess.run(
        [sys.executable, os.path.join(ROOT, "scripts/gen_products.py"), "--check"],
        capture_output=True,
        text=True,
    )
    if gen.returncode != 0:
        fail("gen_products.py --check: " + (gen.stdout + gen.stderr).strip())
    else:
        ok("gen_products.py --check: " + gen.stdout.strip())
    for p in products:
        if p.startswith(("edge", "gpsmap", "oregon", "montana", "rino", "etrex")):
            fail(f"manifest.xml: out-of-scope product {p}")
    return a["version"]


def check_resources():
    parsed = {}
    for rel in (
        "resources/drawables/drawables.xml",
        "resources/fitcontributions/fitcontributions.xml",
        "resources/settings/properties.xml",
        "resources/settings/settings.xml",
        "resources/strings/strings.xml",
        "resources-spa/strings/strings.xml",
        "resources-debug/settings/properties.xml",
    ):
        try:
            parsed[rel] = ET.parse(os.path.join(ROOT, rel)).getroot()
        except (OSError, ET.ParseError) as exc:
            fail(f"{rel}: {exc}")
    if len(parsed) < 7:
        return {}, {}

    en = {e.attrib["id"]: e.text or "" for e in parsed["resources/strings/strings.xml"].iter("string")}
    es = {e.attrib["id"]: e.text or "" for e in parsed["resources-spa/strings/strings.xml"].iter("string")}
    if set(en) != set(es):
        fail(f"strings EN/ES differ: only EN {sorted(set(en) - set(es))}, only ES {sorted(set(es) - set(en))}")
    else:
        ok(f"EN/ES strings: {len(en)} keys each")
    for k, v in en.items():
        if re.findall(r"\$\d+\$", v) != re.findall(r"\$\d+\$", es.get(k, "")):
            fail(f"placeholder mismatch in string {k}")
        if not v.strip() or not es.get(k, "").strip():
            fail(f"empty string {k}")
        if "?" in es.get(k, "") and "¿" not in es[k]:
            fail(f"Spanish string {k} lacks the opening ¿")

    props = {e.attrib["id"] for e in parsed["resources/settings/properties.xml"].iter("property")}
    debug_props = {e.attrib["id"] for e in parsed["resources-debug/settings/properties.xml"].iter("property")}
    settings_txt = read("resources/settings/settings.xml")
    for ref in re.findall(r"@Properties\.(\w+)", settings_txt):
        if ref not in props:
            fail(f"settings.xml references undefined @Properties.{ref}")
    for rel in ("resources/settings/settings.xml", "resources/fitcontributions/fitcontributions.xml"):
        for ref in re.findall(r"@Strings\.(\w+)", read(rel)):
            if ref not in en:
                fail(f"{rel} references undefined @Strings.{ref}")
    if "debugReplay" in props or "debugReplay" in settings_txt:
        fail("debugReplay must exist only in resources-debug, not in the release resources/settings")
    if "debugReplay" not in debug_props:
        fail("resources-debug lacks the debugReplay property")
    for p in props:
        if p not in settings_txt:
            fail(f"property {p} has no entry in settings.xml")
    defaults = {e.attrib["id"]: (e.text or "").strip() for e in parsed["resources/settings/properties.xml"].iter("property")}
    if defaults.get("vt1") != "0.75" or defaults.get("vt2") != "0.50":
        fail(f"VT1/VT2 defaults must be 0.75 / 0.50, got {defaults.get('vt1')} / {defaults.get('vt2')}")
    ok(f"settings: {len(props)} properties, all in settings.xml; debugReplay only in resources-debug")

    # Every property the code reads exists, every Rez.Strings reference exists.
    src = "\n".join(mc_files().values())
    for key in re.findall(r'(?:number|decimal|flag)\("(\w+)"', src):
        if key not in props and key not in debug_props:
            fail(f"code reads undefined property {key}")
    for ref in set(re.findall(r"Rez\.Strings\.(\w+)", src)):
        if ref not in en:
            fail(f"code references undefined Rez.Strings.{ref}")
    ok("properties and Rez.Strings used by the code all exist")
    return en, parsed


def png_size(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", data[16:24]), len(data)


def check_icons_and_images():
    for rel, want in [("resources/drawables/launcher_icon.png", 40)] + [
        (f"resources-icon{n}/drawables/launcher_icon.png", n) for n in (38, 54, 56, 60, 61, 65, 70)
    ]:
        if not exists(rel):
            fail(f"missing icon {rel}")
            continue
        r = png_size(os.path.join(ROOT, rel))
        if r is None or r[0] != (want, want):
            fail(f"{rel}: expected {want}x{want} PNG, got {r}")
    ok("launcher icons present at every size")
    img = os.path.join(ROOT, "docs", "img")
    names = sorted(n for n in os.listdir(img) if n.endswith(".png")) if os.path.isdir(img) else []
    if not names:
        fail("docs/img has no screenshots")
    for n in names:
        r = png_size(os.path.join(img, n))
        if r is None:
            fail(f"docs/img/{n} is not a PNG")
        elif r[1] > 80 * 1024:
            fail(f"docs/img/{n} is {r[1]} bytes (max 80 KB)")
    if names:
        ok(f"docs/img: {len(names)} small PNG screenshots")


# --------------------------------------------------------------------------
# FIT fields
# --------------------------------------------------------------------------


def check_fit(en):
    xml_ids = sorted(int(e.attrib["id"]) for e in ET.parse(os.path.join(ROOT, "resources/fitcontributions/fitcontributions.xml")).getroot().iter("fitField"))
    src = read("source/FitFields.mc")
    mc = re.findall(r'createField\(\s*"(\w+)",\s*(\d+),\s*FitContributor\.DATA_TYPE_(\w+)', src)
    ids = sorted(int(i) for _, i, _ in mc)
    if xml_ids != ids or ids != list(range(len(ids))):
        fail(f"FIT ids differ: fitcontributions.xml {xml_ids}, FitFields.mc {ids}")
    else:
        ok(f"FIT field ids 0..{len(ids) - 1} match between fitcontributions.xml and FitFields.mc")
    names = [n for n, _, _ in mc]
    if len(set(names)) != len(names):
        fail("duplicate FIT field names")
    expect = {"alpha1", "artifact_pct", "rr_ms", "rr_flag", "alpha1_avg", "time_below_vt1_s", "time_below_vt2_s", "valid_pct"}
    if set(names) != expect:
        fail(f"FIT field names {sorted(names)} differ from the documented set")
    for needle in (":count => Limits.RR_SLOTS", "MESG_TYPE_RECORD", "MESG_TYPE_SESSION"):
        if needle not in src:
            fail(f"FitFields.mc: missing {needle}")
    if exists("docs/FIT_FIELDS.md"):
        doc = read("docs/FIT_FIELDS.md")
        for n in names:
            if n not in doc:
                fail(f"docs/FIT_FIELDS.md does not document {n}")
    else:
        fail("docs/FIT_FIELDS.md missing")


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------


def check_sources():
    files = mc_files()
    required = {
        "Alpha1App.mc", "Alpha1Field.mc", "Alpha1Engine.mc", "AntHrmReceiver.mc",
        "BleHrmReceiver.mc", "SensorManager.mc", "RrQueue.mc", "FitFields.mc",
        "Layouts.mc", "FieldState.mc", "Settings.mc", "ReplaySource.mc", "Limits.mc",
    }
    if not required <= set(files):
        fail(f"missing source files: {sorted(required - set(files))}")
    for name, src in files.items():
        code = strip_mc(src)
        stack = []
        pairs = {"{": "}", "(": ")", "[": "]"}
        for ch in code:
            if ch in pairs:
                stack.append(pairs[ch])
            elif ch in pairs.values():
                if not stack or stack.pop() != ch:
                    fail(f"{name}: unbalanced {ch!r}")
                    break
        if stack:
            fail(f"{name}: unclosed {stack}")
        if "Toybox.Sensor" in src or "registerSensorDataListener" in src:
            fail(f"{name}: Toybox.Sensor / registerSensorDataListener is not allowed in a data field")
        for bad in ("startDeviceScan", "encodeBase64", "Toybox.Communications", "Toybox.Position",
                    "Toybox.ActivityRecording", "Toybox.Timer", "Toybox.Attention"):
            if bad in src:
                fail(f"{name}: unexpected {bad}")
        if re.search(r"\bconst\s+var\b", code):
            fail(f"{name}: invalid 'const var'")
        if re.search(r"\.(add|addAll|remove)\(", code):
            fail(f"{name}: Array.add/addAll/remove: use fixed-size buffers")
        if "System.println" in code and name != "Alpha1Field.mc":
            fail(f"{name}: System.println outside the debug log")
    ok(f"sources: {len(files)} files balanced, no forbidden APIs, no growing containers")

    # Buffers: every `new [N]` is sized from Limits.
    for name, src in files.items():
        for m in re.finditer(r"new\s*\[\s*([^\]]+)\]", strip_mc(src)):
            if not m.group(1).strip().startswith("Limits."):
                fail(f"{name}: buffer size {m.group(1)!r} is not a Limits constant")
    lim = read("source/Limits.mc")
    vals = {k: v for k, v in re.findall(r"const\s+(\w+)\s*=\s*([-\d.f]+);", lim)}
    if int(vals.get("RR_SLOTS", 0)) != 6 or int(vals.get("SPARK_N", 0)) != 120 or int(vals.get("RR_QUEUE", 0)) < 64:
        fail(f"Limits.mc values unexpected: {vals}")
    ok(f"buffers bounded by Limits: {vals}")

    # compute()/onUpdate() never throw.
    fld = files["Alpha1Field.mc"]
    for fn in ("compute", "onUpdate"):
        body = function_body(fld, fn) or ""
        if "try" not in body or "catch" not in body:
            fail(f"Alpha1Field.{fn} is not wrapped in try/catch")
    body = function_body(fld, "compute") or ""
    for step in ("drainBeats", "checkStale", "_engine.tick", "refresh", "writeFit"):
        if step not in body:
            fail(f"compute() lacks {step}")
    if "Limits.RR_SLOTS" not in (function_body(fld, "drainBeats") or ""):
        fail("drainBeats() is not bounded by Limits.RR_SLOTS")
    ok("compute()/onUpdate() are guarded; the drain is bounded per call")

    # Engine interface.
    eng = files["Alpha1Engine.mc"]
    if "STUB" not in eng:
        fail("Alpha1Engine.mc is not marked as a STUB")
    for m in ("addBeat", "addGap", "tick", "isValid", "getAlpha1", "getArtifactPct", "getBeatFlag", "reset"):
        if not re.search(r"public function " + m + r"\(", eng):
            fail(f"Alpha1Engine lacks {m}()")
    ok("Alpha1Engine: interface present and marked STUB")

    # TrueHRV receiver behaviour that must survive the adaptation.
    ant, ble, mgr = files["AntHrmReceiver.mc"], files["BleHrmReceiver.mc"], files["SensorManager.mc"]
    for needle in ("& 0xFFFF", "/ 1024.0f", "beatDelta == 2 && page == 4", "Ant.CHANNEL_TYPE_RX_NOT_TX",
                   "_channel = null", "ch.release()", "DEVICE_TYPE_HRM = 120"):
        if needle not in ant:
            fail(f"AntHrmReceiver.mc lost {needle!r}")
    for needle in ("_gattBusy", "cccdUuid", "/ 1024.0f", "0000180d", "00002a37", "onBleNoRrIntervals",
                   "unpairDevice"):
        if needle not in ble:
            fail(f"BleHrmReceiver.mc lost {needle!r}")
    for needle in ("lockSource", "dispose()", "startWithoutRadios", "_queue.push", "pushGap"):
        if needle not in mgr:
            fail(f"SensorManager.mc lost {needle!r}")
    if "MeasureView" in mgr or "HrvModels" in (ant + ble + mgr) or "AppConfig" in (ant + ble + mgr):
        fail("a receiver still refers to TrueHRV measurement-view types")
    if "dispose()" not in files["Alpha1App.mc"] or "dispose" not in fld:
        fail("the app must dispose the field (radios, reference cycles) in onStop")
    ok("receivers keep rollover, 1/1024 s, Page 4, single-flight GATT, lock-on-first-RR, dispose()")


def check_debug_only():
    files = mc_files()
    rs = files["ReplaySource.mc"]
    if not re.search(r"\(:debug\)\s*class ReplaySource", rs):
        fail("ReplaySource must be annotated (:debug)")
    for name, src in files.items():
        if name == "ReplaySource.mc":
            continue
        lines = src.split("\n")
        for n, line in enumerate(lines):
            if not re.search(r"ReplaySource|_replay\b", line.split("//")[0]):
                continue
            # the nearest annotation at or before the use must be (:debug)
            ann = re.findall(r"\(:(debug|release)\)", "\n".join(lines[:n + 1]))
            if not ann or ann[-1] != "debug":
                fail(f"{name}:{n + 1}: ReplaySource used outside a (:debug) member")
                break
    fld = files["Alpha1Field.mc"]
    for fn in ("initDebug", "replayActive", "replayStep", "debugLog", "speedOf"):
        n_debug = len(re.findall(r"\(:debug\)\s*private function " + fn + r"\(", fld))
        n_rel = len(re.findall(r"\(:release\)\s*private function " + fn + r"\(", fld))
        if n_debug != 1 or n_rel != 1:
            fail(f"Alpha1Field.{fn}: needs one (:debug) and one (:release) version")
    mj = read("monkey.jungle")
    if "debug" in mj.replace("resources-debug", "") and "debug.jungle" in mj:
        fail("monkey.jungle must not include debug.jungle")
    build = read("scripts/build.sh")
    if "-f monkey.jungle -o \"$PRG_PATH\" -y \"$KEY_FILE\" \\\n        -l 2 -r" not in build:
        fail("build.sh --release must compile with -r and without debug.jungle")
    if not re.search(r'-e -o "\$IQ_PATH" -f monkey\.jungle -y "\$KEY_FILE" -r', build):
        fail("build.sh --export must be a release (-r) build without debug.jungle")
    if "debug.jungle" not in build:
        fail("build.sh debug build must add debug.jungle")
    ok("ReplaySource is (:debug) only; release and export builds exclude it and debug.jungle")


def check_keys_not_committed():
    gi = read(".gitignore")
    for pat in ("*.der", "*.pem", "bin/"):
        if pat not in gi:
            fail(f".gitignore lacks {pat}")
    try:
        tracked = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True).stdout.split()
    except OSError:
        tracked = []
    bad = [t for t in tracked if t.endswith((".der", ".pem", ".key", ".prg", ".iq"))]
    if bad:
        fail(f"keys or build outputs are tracked: {bad}")
    else:
        ok("no keys or build outputs tracked")


# --------------------------------------------------------------------------
# versions
# --------------------------------------------------------------------------


def check_versions(version):
    if not version:
        return
    cl = read("CHANGELOG.md") if exists("CHANGELOG.md") else ""
    if f"## [{version}] - unreleased" not in cl:
        fail(f"CHANGELOG.md lacks '## [{version}] - unreleased'")
    rd = read("README.md") if exists("README.md") else ""
    if f"{version}" not in rd:
        fail(f"README.md does not mention version {version}")
    if "pending real-device test" not in " ".join(rd.split()):
        fail("README.md must state ANT+ coexistence as 'pending real-device test'")
    ok(f"version {version} consistent across manifest, CHANGELOG, README")


def check_build():
    key = os.environ.get("CONNECTIQ_KEY")
    if not key or not os.path.exists(key):
        fail("--build needs CONNECTIQ_KEY pointing to a signing key")
        return
    out = subprocess.run(
        [os.path.join(ROOT, "scripts/build.sh"), "--release", "fenix7pro"],
        capture_output=True, text=True, env=dict(os.environ),
    )
    if "BUILD SUCCESSFUL" not in out.stdout:
        fail("release build failed:\n" + out.stdout[-800:] + out.stderr[-400:])
        return
    prg = open(os.path.join(ROOT, "bin/TrueAlpha1-fenix7pro-release.prg"), "rb").read()
    for sym in (b"ReplaySource", b"debugReplay", b"A1DBG"):
        if sym in prg:
            fail(f"release .prg contains {sym.decode()}")
    ok(f"release .prg builds ({len(prg)} bytes) without the replay code")


def main():
    version = check_manifest()
    en, _ = check_resources()
    check_icons_and_images()
    check_fit(en)
    check_sources()
    check_debug_only()
    check_keys_not_committed()
    check_versions(version)
    if "--build" in sys.argv:
        check_build()
    print()
    if ERRORS:
        print(f"{len(ERRORS)} check(s) FAILED")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
