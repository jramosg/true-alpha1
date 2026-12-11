#!/usr/bin/env python3
"""Static verification of the TrueAlpha1 project (stdlib only).

Checks the manifest, resources, EN/ES strings, settings, FIT fields, the Monkey
C sources (forbidden APIs, bounded buffers, debug-only replay, the pieces of
the TrueHRV receivers that must survive), the DFA engine against
research/dfa/SPEC.md (constants, reason and verdict codes, scale formulas, no
allocation, recursion or unbounded loop in the hot path, one phase per tick),
the unit-test data converter and version consistency. It does not compile
anything; `--build` additionally compiles a release .prg and checks that
neither the replay nor any test code is in it (needs the Connect IQ SDK and a
key in $CONNECTIQ_KEY).

  python3 tests/verify_project.py [--build]
"""

import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import specconst  # noqa: E402  (the SPEC constant tables, as data)
IQ = "{http://www.garmin.com/xml/connectiq}"
ERRORS = []
N_VECTORS = 28  # research/dfa/vectors/*.json (SPEC section 10), all replayed on the watch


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
        "type": "datafield",
        "entry": "Alpha1App",
        "name": "@Strings.AppName",
        "launcherIcon": "@Drawables.LauncherIcon",
    }
    app_id = a.get("id", "")
    if (
        not re.fullmatch(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            app_id,
            re.IGNORECASE,
        )
        or app_id == "00000000-0000-0000-0000-000000000000"
    ):
        fail(f"manifest.xml: invalid id={app_id!r}")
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

    # Products must match the generator (and so the SDK device files). The
    # device files come with the Connect IQ SDK, which CI does not have.
    devices = os.path.expanduser(
        os.environ.get(
            "CONNECTIQ_DEVICES",
            "~/Library/Application Support/Garmin/ConnectIQ/Devices",
        )
    )
    if not os.path.isdir(devices):
        ok("gen_products.py --check: skipped (Connect IQ SDK devices not found)")
    else:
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
        if p.startswith(("gpsmap", "oregon", "montana", "rino", "etrex")):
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
        (f"resources-icon{n}/drawables/launcher_icon.png", n) for n in (35, 36, 38, 39, 54, 56, 60, 61, 62, 65, 68, 70)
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


# Bytes of a FIT base type, for the size of the developer data of a message.
FIT_TYPE_BYTES = {
    "FLOAT": 4, "DOUBLE": 8, "UINT8": 1, "SINT8": 1, "UINT8Z": 1, "UINT16": 2, "SINT16": 2,
    "UINT16Z": 2, "UINT32": 4, "SINT32": 4, "UINT32Z": 4, "BOOLEAN": 1, "ENUM": 1,
}
# Simulator crashes at 39; 31 passes; 27 ran on a fenix 7 Pro; the watch limit
# is unknown, keep the margin. (docs/FIT_FIELDS.md, "Tamaño de los datos de
# desarrollador por mensaje".)
RECORD_DEV_MAX_BYTES = 31


def fit_record_bytes(fitfields_src, limits_src):
    """Bytes of developer data FitFields.mc declares for the RECORD message:
    the sum over the createField() calls whose :mesgType is MESG_TYPE_RECORD
    (given inline, or through a local `var x = { :mesgType => ... }`) of the
    size of the type times :count when there is one (Limits.X is resolved)."""
    code = strip_mc(fitfields_src)
    consts = {k: int(v) for k, v in re.findall(r"const\s+(\w+)\s*=\s*(\d+)\s*;", strip_mc(limits_src))}
    mesg_var = {
        name: kind
        for name, kind in re.findall(r"var\s+(\w+)\s*=\s*\{\s*:mesgType\s*=>\s*FitContributor\.MESG_TYPE_(\w+)", code)
    }
    total = 0
    for m in re.finditer(r"\bcreateField\s*\(", code):
        depth, j = 1, m.end()
        while j < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[j], 0)
            j += 1
        call = code[m.end() : j - 1]
        t = re.search(r"FitContributor\.DATA_TYPE_(\w+)", call)
        if t is None or t.group(1) not in FIT_TYPE_BYTES:
            fail(f"FitFields.mc: createField call with an unknown data type: {call.strip()[:60]!r}")
            continue
        kind = re.search(r"FitContributor\.MESG_TYPE_(\w+)", call)
        if kind is not None:
            mesg = kind.group(1)
        else:
            tail = re.search(r",\s*(\w+)\s*$", call.strip())
            mesg = mesg_var.get(tail.group(1)) if tail else None
        if mesg is None:
            fail(f"FitFields.mc: cannot tell the message of a createField call: {call.strip()[:60]!r}")
            continue
        if mesg != "RECORD":
            continue
        cnt = re.search(r":count\s*=>\s*([\w.]+)", call)
        n = 1
        if cnt:
            ref = cnt.group(1)
            n = int(ref) if ref.isdigit() else consts.get(ref.split(".")[-1])
            if n is None:
                fail(f"FitFields.mc: cannot resolve :count => {ref}")
                n = 0
        total += FIT_TYPE_BYTES[t.group(1)] * n
    return total


def check_fit_size():
    src, lim = read("source/FitFields.mc"), read("source/Limits.mc")
    n = fit_record_bytes(src, lim)
    if n > RECORD_DEV_MAX_BYTES:
        fail(f"RECORD developer data is {n} bytes (max {RECORD_DEV_MAX_BYTES}: the simulator crashes at 39, 31 passes, "
             "27 ran on a fenix 7 Pro, the watch limit is unknown)")
    # Self-test of the guard: fake createField calls appended to the real source.
    fake12 = ('\nx = f.createField("rr_ms", 2, FitContributor.DATA_TYPE_UINT16,\n'
              "  { :mesgType => FitContributor.MESG_TYPE_RECORD, :count => Limits.RR_SLOTS, :units => \"ms\" });\n")
    fake_rec = '\ny = f.createField("z", 13, FitContributor.DATA_TYPE_UINT32, rec);\n'
    fake_ses = '\nw = f.createField("w", 14, FitContributor.DATA_TYPE_UINT32, ses);\n'
    if fit_record_bytes(src + fake12, lim) != n + 12 or fit_record_bytes(src + fake12, lim) <= RECORD_DEV_MAX_BYTES:
        fail("RECORD size guard self-test: a fake rr_ms UINT16[6] was not counted (+12 bytes) or not rejected")
    if fit_record_bytes(src + fake_rec, lim) != n + 4 or fit_record_bytes(src + fake_ses, lim) != n:
        fail("RECORD size guard self-test: a fake field through the rec / ses variable is counted wrongly")
    if n == 0:
        fail("RECORD size guard found no RECORD createField call")
    else:
        ok(f"RECORD developer data {n} bytes (max {RECORD_DEV_MAX_BYTES}; 27 ran on a watch, simulator crashes at 39); guard self-tested")


def check_fit(en):
    xml_ids = sorted(int(e.attrib["id"]) for e in ET.parse(os.path.join(ROOT, "resources/fitcontributions/fitcontributions.xml")).getroot().iter("fitField"))
    src = read("source/FitFields.mc")
    mc = re.findall(r'createField\(\s*"(\w+)",\s*(\d+),\s*FitContributor\.DATA_TYPE_(\w+)', src)
    ids = sorted(int(i) for _, i, _ in mc)
    # Id 2 (rr_ms) is reserved: it was written by the builds before rr_ticks and is never reused.
    if xml_ids != ids or ids != [i for i in range(14) if i != 2]:
        fail(f"FIT ids differ: fitcontributions.xml {xml_ids}, FitFields.mc {ids} (expected 0..13 without the reserved 2)")
    else:
        ok(f"FIT field ids 0..{max(ids)} (2 reserved) match between fitcontributions.xml and FitFields.mc")
    check_fit_size()
    names = [n for n, _, _ in mc]
    if len(set(names)) != len(names):
        fail("duplicate FIT field names")
    expect = {"alpha1", "artifact_pct", "rr_flag", "rr_ticks", "transitional", "alpha1_avg",
              "time_below_vt1_s", "time_below_vt2_s", "valid_pct", "lap_alpha1_avg", "lap_alpha1_end",
              "warmup_a1", "warmup_readiness"}
    if len(set(ids)) != len(ids) or len(set(xml_ids)) != len(xml_ids):
        fail("FIT field ids are not unique")
    if {n: t for n, _, t in mc}.get("transitional") != "UINT8":
        fail("FIT field transitional must be UINT8")
    types = {n: t for n, _, t in mc}
    if types.get("rr_ticks") != "UINT16":
        fail("FIT field rr_ticks must be UINT16")
    if "rr_ms" in types or 2 in ids:
        fail("FIT id 2 (rr_ms) is reserved and must not be created again: rr_ticks replaced it")
    if {n: int(i) for n, i, _ in mc}.get("rr_ticks") != 11:
        fail("FIT field rr_ticks must keep id 11 (ids never change)")
    rr_block = re.search(r'createField\("rr_ticks".*?\}\);', src, re.S)
    if not rr_block or ":count => Limits.RR_SLOTS" not in rr_block.group(0) or '"1/1024 s"' not in rr_block.group(0):
        fail('FitFields.mc: rr_ticks needs :count => Limits.RR_SLOTS and :units => "1/1024 s"')
    wr_rr = function_body(src, "writeRecord") or ""
    if "tk.setData(_ticksBuf)" not in wr_rr or "fl.setData(_flagBuf)" not in wr_rr or "_rrBuf" in wr_rr:
        fail("FitFields.writeRecord must write rr_ticks and rr_flag together, and no rr_ms")
    if set(names) != expect:
        fail(f"FIT field names {sorted(names)} differ from the documented set")
    for needle in (":count => Limits.RR_SLOTS", "MESG_TYPE_RECORD", "MESG_TYPE_SESSION", "MESG_TYPE_LAP"):
        if needle not in src:
            fail(f"FitFields.mc: missing {needle}")
    if exists("docs/FIT_FIELDS.md"):
        doc = read("docs/FIT_FIELDS.md")
        for n in names:
            if n not in doc:
                fail(f"docs/FIT_FIELDS.md does not document {n}")
        if "-1.0" not in doc:
            fail("docs/FIT_FIELDS.md does not document the -1.0 sentinel")
    else:
        fail("docs/FIT_FIELDS.md missing")
    wr = function_body(read("source/FitFields.mc"), "writeRecord") or ""
    if "alpha1 as Float?" in read("source/FitFields.mc") or "null" in strip_mc(wr).replace("!= null", ""):
        fail("FitFields.writeRecord must always write alpha1 and artifact_pct (sentinel, never skip setData)")
    for needle in ("a.setData(alpha1)", "p.setData(artifactPct)", "t.setData(transitional)"):
        if needle not in wr:
            fail(f"FitFields.writeRecord lacks {needle}")
    if "Limits.FIT_NONE" not in (function_body(read("source/Alpha1Field.mc"), "writeFit") or ""):
        fail("Alpha1Field.writeFit must pass Limits.FIT_NONE for an invalid alpha1")
    if not re.search(r"const FIT_NONE = -1\.0f;", read("source/Limits.mc")):
        fail("Limits.FIT_NONE must be -1.0f")


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------


def check_sources():
    files = mc_files()
    required = {
        "Alpha1App.mc", "Alpha1Field.mc", "Alpha1Engine.mc", "AntHrmReceiver.mc",
        "BleHrmReceiver.mc", "SensorManager.mc", "RrQueue.mc", "FitFields.mc",
        "Layouts.mc", "FieldState.mc", "Settings.mc", "ReplaySource.mc", "Limits.mc",
        "WarmupReadiness.mc", "ReadinessAlert.mc",
    }
    # Tests and their data live outside source/, only test.jungle sees them.
    stray = [n for n in files if "Harness" in n or "Vectors" in n or n.startswith("Tests")]
    if stray:
        fail(f"test code in source/: {stray}")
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
                    "Toybox.ActivityRecording", "Toybox.Timer"):
            if bad in src:
                fail(f"{name}: unexpected {bad}")
        if "Toybox.Attention" in src and "Attention has :vibrate" not in src:
            fail(f"{name}: Toybox.Attention must be guarded with 'Attention has :vibrate'")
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
    for step in ("drainBeats", "checkStale", "engineTick", "refresh", "writeFit"):
        if step not in body:
            fail(f"compute() lacks {step}")
    if "Limits.RR_SLOTS" not in (function_body(fld, "drainBeats") or ""):
        fail("drainBeats() is not bounded by Limits.RR_SLOTS")
    ok("compute()/onUpdate() are guarded; the drain is bounded per call")

    # Engine interface (the stub's, plus what the real engine adds).
    eng = files["Alpha1Engine.mc"]
    if re.search(r"\bSTUB\b", eng) or "NOT A DFA" in eng:
        fail("Alpha1Engine.mc still says it is a stub")
    for m in ("addBeat", "markGap", "tick", "isValid", "getReason", "getAlpha1", "getArtifactPct", "getBeatFlag",
              "getTotalBeats", "isTransitional", "reset", "startEvaluation", "stepEvaluation"):
        if not re.search(r"public function " + m + r"\(", eng):
            fail(f"Alpha1Engine lacks {m}()")
    ok("Alpha1Engine: interface present")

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
    for fn in ("initDebug", "replayActive", "replayStep", "debugLog", "speedOf", "engineTick"):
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
    for rel in ("monkey.jungle", "debug.jungle", "scripts/build.sh"):
        if "tests-mc" in read(rel) or "test.jungle" in read(rel):
            fail(f"{rel} must not reference the tests")
    if "debug.jungle" not in build:
        fail("build.sh debug build must add debug.jungle")
    ok("ReplaySource is (:debug) only; release and export builds exclude it and debug.jungle")


# --------------------------------------------------------------------------
# the DFA engine against research/dfa/SPEC.md
# --------------------------------------------------------------------------


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def f32_hex(x):
    return "%08x" % struct.unpack("<I", struct.pack("<f", x))[0]


def functions(src):
    """{name: body} of every function in a (comment-stripped) source."""
    out = {}
    for m in re.finditer(r"function\s+(\w+)\s*\(", src):
        body = function_body(src[m.start():], m.group(1))
        if body is not None:
            out[m.group(1)] = body
    return out


# Every `while` of the engine and why it ends: any other one needs a review.
ALLOWED_WHILES = {
    "while (_pendN > LOOK)",       # classify() consumes >= 1 of at most LOOK + 1 pending
    "while (j >= 0 && b[j] > v)",  # insertion sort over at most K elements
    "while (n < _ringN)",          # at most CAP ring entries
    "while (_scale <= last)",      # the scale index grows every pass, 13 passes at most
}


def module_consts(src, name):
    body = re.search(r"module " + name + r" \{(.*?)\n\}", src, re.S).group(1)
    return {n: int(v) for n, v in re.findall(r"const (\w+) = (\d+);", body)}


def check_engine():
    raw = read("source/Alpha1Engine.mc")
    src = strip_mc(raw)
    lim = strip_mc(read("source/Limits.mc"))
    limits = dict(re.findall(r"const\s+(\w+)\s*=\s*(-?[\d.]+f?);", lim))

    # 1. SPEC section 2: constants, weights, scale tables.
    consts = {n: v.strip() for n, v in re.findall(r"static const (\w+) = ([^;\[]+);", src)}
    spec = specconst.constants()
    for name, (kind, value, hx) in spec.items():
        got = consts.get(name)
        if got is None:
            fail(f"Alpha1Engine lacks the SPEC constant {name}")
            continue
        if got.startswith("Limits."):
            got = limits.get(got[len("Limits."):], "?")
        if kind == "int":
            try:
                same = int(got, 0) == value
            except ValueError:
                same = False
            if not same:
                fail(f"Alpha1Engine.{name} = {got}, SPEC says {value}")
        elif not got.endswith("f") or f32_hex(float(got[:-1])) != hx:
            fail(f"Alpha1Engine.{name} = {got}, SPEC says {value} (0x{hx})")
    # The SPEC switches (PAIR_ENABLED adopted, LOWHR_ENABLED off by default)
    # and the one way to change them: the test-only setter is (:debug), is
    # defined once and nothing else in source/ calls it.
    for name, want in specconst.flags().items():
        if consts.get(name) != ("true" if want else "false"):
            fail(f"Alpha1Engine.{name} = {consts.get(name)}, SPEC says {str(want).lower()}")
    # The product ships the pair rule ON, the low-HR opening OFF and the short
    # gap ON, as the SPEC says.
    if specconst.flags() != {"PAIR_ENABLED": True, "LOWHR_ENABLED": False, "SOFT_GAP_ENABLED": True}:
        fail(f"SPEC switches are {specconst.flags()}: the product must ship the pair rule on, the low-HR opening off "
             "and the soft gap on")
    if not re.search(r"private var _lowHr as Boolean = LOWHR_ENABLED;", src):
        fail("Alpha1Engine._lowHr must start as LOWHR_ENABLED")
    if not re.search(r"\(:debug\)\s*public function setLowHrForTest\(", src):
        fail("Alpha1Engine.setLowHrForTest must be a (:debug) public function (test only)")
    for name, other in mc_files().items():
        if name != "Alpha1Engine.mc" and re.search(r"setLowHrForTest|_lowHr", strip_mc(other)):
            fail(f"{name} touches the test-only low-HR switch")
    if len(re.findall(r"\b_lowHr\s*=(?!=)", src)) != 1:
        fail("Alpha1Engine._lowHr must be written only by its initialiser and by setLowHrForTest")
    # The junction mark (JUNC) lives in bit 7 of the flag byte: every read of
    # the verdict masks it (P0 and the test accessor), only appendOut writes it.
    if "& 0x7F" not in (function_body(src, "correctedFlagBack") or ""):
        fail("Alpha1Engine.correctedFlagBack must mask the JUNC bit (& 0x7F)")
    if "(fl & 0x7F) != BeatFlag.OK" not in (function_body(src, "startEvaluation") or ""):
        fail("Alpha1Engine.startEvaluation must mask the JUNC bit when it counts the corrected beats")
    if len(re.findall(r"\b_flags\[[^\]]*\]\s*=(?!=)", src)) != 1 or "flag | JUNC" not in (function_body(src, "appendOut") or ""):
        fail("only Alpha1Engine.appendOut may write the flag byte, and it sets JUNC from _juncPending")
    # The soft gap: no hard-reset side effects in the short branch.
    mg = function_body(src, "markGap") or ""
    soft = mg[: mg.index("clearStream()")] if "clearStream()" in mg else mg
    for bad in ("showNothing", "_afterGap", "_phase = 0"):
        if bad in soft:
            fail(f"Alpha1Engine.markGap: the short-gap branch must not touch {bad} (SPEC 4.6.1)")
    wm = re.search(r"static const W = \[(.*?)\]", src, re.S)
    ws = [w.strip() for w in wm.group(1).split(",")] if wm else []
    table = specconst.weights()
    if len(ws) != len(table):
        fail(f"Alpha1Engine.W has {len(ws)} weights, SPEC has {len(table)}")
    else:
        for w, (n, _, hx, sxx, half) in zip(ws, table):
            if not w.endswith("f") or f32_hex(float(w[:-1])) != hx:
                fail(f"Alpha1Engine.W[{n}] = {w}, SPEC says 0x{hx}")
            if f32(n * (n * n - 1) / 12.0) != sxx or (n - 1) * 0.5 != half:
                fail(f"SXX/HALF of scale {n} differ from the SPEC")
    for needle in ("(sc * (sc * sc - 1)).toFloat() / 12.0f", "(sc - 1).toFloat() * 0.5f",
                   "private const SCALE_MIN = 4;"):
        if needle not in src:
            fail(f"Alpha1Engine lacks {needle!r} (SXX, HALF and SCALES of the SPEC)")
    pairs = {"ENGINE_CAP": spec["CAP"][1], "ENGINE_K": spec["K"][1], "ENGINE_PEND": spec["LOOK"][1] + 1,
             "ENGINE_JMAX": spec["JMAX"][1], "GAP_MS": 3000}
    for k, v in pairs.items():
        if limits.get(k) != str(v):
            fail(f"Limits.{k} = {limits.get(k)}, expected {v} (SPEC)")

    # 2. verdict and reason codes.
    text = read("research/dfa/SPEC.md")
    codes = {n: int(v) for n, v in re.findall(r"`(\w+) = (\d)`", text[text.index("Códigos de marca"):][:600])}
    flags = module_consts(src, "BeatFlag")
    for n in ("OK", "MISSED", "EXTRA", "ECTOPIC", "OUTLIER", "DROPPED"):
        if codes.get(n) != flags.get(n):
            fail(f"BeatFlag.{n} = {flags.get(n)}, SPEC says {codes.get(n)}")
    if flags.get("GAP") != 6:
        fail("BeatFlag.GAP must be 6 (the marker after DROPPED = 5)")
    reasons = module_consts(src, "Alpha1Reason")
    gen = read("scripts/gen_test_data.py")
    gen_reasons = dict(re.findall(r'"(\w+)": (\d)', re.search(r"REASONS = \{(.*?)\}", gen, re.S).group(1)))
    names = {"OK": "ok", "WARMUP": "warmup", "FEW_BEATS": "few_beats", "ARTIFACTS": "artifacts", "BURST": "burst",
             "DEGENERATE": "degenerate", "GAPS": "gaps"}
    for k, name in names.items():
        if str(reasons.get(k)) != gen_reasons.get(name):
            fail(f"Alpha1Reason.{k} = {reasons.get(k)} but the test converter encodes {name} as {gen_reasons.get(name)}")

    # 3. the hot path: no allocation, no recursion, bounded loops.
    hot = {n: b for n, b in functions(src).items() if n != "initialize"}
    for n, b in hot.items():
        if re.search(r"\bnew\b", b):
            fail(f"Alpha1Engine.{n}() allocates (new)")
        if re.search(r"=\s*[\[{]|\(\s*[\[{]|return\s*[\[{]", b):
            fail(f"Alpha1Engine.{n}() builds an Array/Dictionary literal")
        if re.search(r"\.(format|toString|toStringWithBase|substring|toCharArray)\(", b) or re.search(r'"" *\+|\+ *""', b):
            fail(f"Alpha1Engine.{n}() builds a String")
        if re.search(r"\.(add|addAll|remove|slice)\(", b):
            fail(f"Alpha1Engine.{n}() grows or copies a container")
        if "Math.pow" in b or "Math.sqrt" in b:
            fail(f"Alpha1Engine.{n}() calls a Math function the SPEC does not use")
        for w in re.findall(r"\bwhile\s*\(.*\)\s*\{", b):
            if w.rstrip(" {") not in ALLOWED_WHILES:
                fail(f"Alpha1Engine.{n}(): unreviewed loop {w!r}")
        if re.search(r"for\s*\(\s*;|while\s*\(\s*true\s*\)", b):
            fail(f"Alpha1Engine.{n}(): unbounded loop")
    calls = {n: {m for m in hot if m != n and re.search(r"(?<![\w.])" + m + r"\s*\(", b)} for n, b in hot.items()}
    selfcall = [n for n, b in hot.items() if re.search(r"(?<![\w.])" + n + r"\s*\(", b)]
    if selfcall:
        fail(f"recursion in Alpha1Engine: {selfcall}")
    state = {}

    def visit(n, path):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            fail(f"recursion in Alpha1Engine: {' -> '.join(path + [n])}")
            return
        state[n] = 1
        for m in calls[n]:
            visit(m, path + [n])
        state[n] = 2

    for n in hot:
        visit(n, [])

    # 4. one phase per tick.
    tick = hot.get("tick", "")
    if (len(re.findall(r"\bstartEvaluation\(\)", tick)) != 1 or len(re.findall(r"\bstepEvaluation\(\)", tick)) != 1
            or re.search(r"\b(for|while)\b", tick)):
        fail("Alpha1Engine.tick() must run exactly one of startEvaluation()/stepEvaluation() and have no loop")
    step = hot.get("stepEvaluation", "")
    for call in ("factorize", "forwardSolve", "backwardSolve", "profile"):
        if len(re.findall(r"\b" + call + r"\(\)", step)) != 1:
            fail(f"stepEvaluation(): {call}() must run in exactly one phase")
    if len(re.findall(r"\bscales\(", step)) != 1 or "SCALES_PER_PHASE" not in step:
        fail("stepEvaluation(): the scales run from one place, SCALES_PER_PHASE at a time")
    # The phases of one evaluation: P0, P1, P2 and ceil(13 / SCALES_PER_PHASE) of scales.
    per = int(re.search(r"private const SCALES_PER_PHASE = (\d+);", src).group(1))
    phases = 3 + -(-13 // per)
    if int(limits["ENGINE_PERIOD"]) != phases:
        fail(f"Limits.ENGINE_PERIOD = {limits['ENGINE_PERIOD']} but the evaluation has {phases} phases")
    fld = strip_mc(read("source/Alpha1Field.mc"))
    comp = function_body(fld, "compute") or ""
    if comp.count("engineTick()") != 1 or "startEvaluation" in comp or "stepEvaluation" in comp:
        fail("compute() must call the engine only through engineTick() (one phase)")
    for body in re.findall(r"function engineTick\(\)\s+as Void\s*\{(.*?)\n    \}", fld, re.S):
        if body.count("_engine.tick()") != 1:
            fail("engineTick() must call _engine.tick() exactly once")

    # 5. the placeholder asterisk and the stub's thresholds are gone.
    if "ART_WARN_PCT" in read("source/Layouts.mc") or '+ "*"' in read("source/Layouts.mc"):
        fail("Layouts.mc still has the placeholder artifact asterisk")
    for stub in ("MAX_ARTIFACT_PCT", "MIN_BEATS", "ENGINE_WINDOW", "MIN_RR_MS"):
        if stub in raw or stub in lim:
            fail(f"stub leftover: {stub}")
    ok(f"engine: SPEC constants, weights, scale formulas and codes match; no allocation, recursion or unbounded "
       f"loop in {len(hot)} functions; tick() = one phase; placeholders gone")


def check_test_data():
    vecs = [f for f in os.listdir(os.path.join(ROOT, "research/dfa/vectors")) if f.endswith(".json")]
    vecs_sorted = sorted(vecs)
    if len(vecs) != N_VECTORS:
        fail(f"research/dfa/vectors has {len(vecs)} vectors, expected {N_VECTORS}")
    if "tests-mc/generated/" not in read(".gitignore"):
        fail(".gitignore must ignore tests-mc/generated/")
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "tests-mc"], capture_output=True, text=True).stdout.split()
    if any("generated" in t for t in tracked):
        fail(f"generated test data is tracked: {tracked}")
    tj = read("test.jungle")
    for needle in ("tests-mc/source", "tests-mc/generated/source", "tests-mc/generated/resources"):
        if needle not in tj:
            fail(f"test.jungle lacks {needle}")
    # The converter is reproducible (two runs, same bytes) and covers every
    # vector. The stream needs numpy: checked when numpy is there.
    try:
        import numpy  # noqa: F401
        extra = []
    except ImportError:
        extra = ["--no-stream"]
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        blobs = []
        for d in (a, b):
            r = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "scripts/gen_test_data.py"), "--out", d] + extra,
                               capture_output=True, text=True)
            if r.returncode != 0:
                fail("gen_test_data.py failed: " + (r.stdout + r.stderr)[-400:])
                return
            out_note = [r.stdout]
            blob = {}
            for dp, _, fs in os.walk(d):
                for f in fs:
                    with open(os.path.join(dp, f), "rb") as fh:
                        blob[os.path.relpath(os.path.join(dp, f), d)] = fh.read()
            blobs.append(blob)
    if blobs[0] != blobs[1]:
        fail("gen_test_data.py is not reproducible (two runs differ)")
    jd = [n for n in blobs[0] if n.startswith("resources/jsondata/V")]
    if len(jd) != N_VECTORS:
        fail(f"the converter wrote {len(jd)} vector resources, expected {N_VECTORS}")
    mc = blobs[0]["source/Vectors.mc"].decode()
    if len(re.findall(r"function t_vec_", mc)) != N_VECTORS or "t_spec_constants" not in mc:
        fail(f"generated Vectors.mc lacks the {N_VECTORS} vector tests or the SPEC constants test")
    # Every vector is replayed. Its `config` reaches the harness (vectors 21,
    # 22: low-HR opening on; nothing else is configured: the soft gap is the
    # default) and every hole carries its length (input.mark_gap_ms; absent: -1
    # for all, the vectors 01-23).
    cfgs = {}
    for f in vecs:
        v = json.load(open(os.path.join(ROOT, "research/dfa/vectors", f)))
        c = v.get("config") or {}
        if c:
            cfgs[f] = c
        want = v["input"].get("mark_gap_ms", [-1] * len(v["input"]["mark_gap_before_beat"]))
        k = vecs_sorted.index(f) + 1
        got = json.loads(blobs[0][f"resources/jsondata/V{k:02d}.json"].decode()).get("gapMs")
        if got != want:
            fail(f"V{k:02d}.json gapMs {got} differs from the vector's mark_gap_ms {want}")
    if sorted(cfgs) != ["21_lowhr_strong_rsa.json", "22_lowhr_rsa_artifacts.json"] or any(
        c != {"LOWHR_ENABLED": True} for c in cfgs.values()
    ):
        fail(f"vector configs {cfgs}: the harness only knows config.LOWHR_ENABLED on vectors 21 and 22")
    if "gapMs" not in read("tests-mc/source/Harness.mc") or "markGap(" not in read("tests-mc/source/Harness.mc"):
        fail("Harness.mc does not pass the length of a hole (gapMs) to markGap()")
    for k in (21, 22):
        if not re.search(r'"lowHr":1', blobs[0][f"resources/jsondata/V{k}.json"].decode()):
            fail(f"V{k}.json lacks the lowHr switch of its config")
    if any(b'"lowHr"' in blobs[0][n] for n in jd if n[-7:-5] not in ("21", "22")):
        fail("a vector without config carries a lowHr switch")
    if 'v.hasKey("lowHr")' not in read("tests-mc/source/Harness.mc"):
        fail("Harness.mc does not apply the lowHr switch of a vector")
    if not extra and "t_stream_10min" not in mc:
        fail("generated Vectors.mc lacks the stream test")
    ok(f"test data: {N_VECTORS} vectors (all of them) converted reproducibly" + ("" if extra else " (+ the 10 min stream)")
       + "; generated data ignored by git; only test.jungle sees tests-mc")


def check_trace_tags():
    """Every `name` [File.mc:a-b] in the docs points at a line range of an
    existing source whose first line mentions that name."""
    n = 0
    for doc in ("docs/METHODS.md", "docs/VALIDATION.md"):
        if not exists(doc):
            fail(f"{doc} missing")
            continue
        for tok, f, a, b in re.findall(r"`([^`]+)`\s*\[(\w+\.mc):(\d+)(?:-(\d+))?\]", read(doc)):
            path = next((p for p in (f"source/{f}", f"tests-mc/source/{f}") if exists(p)), None)
            if path is None:
                fail(f"{doc}: tag [{f}:{a}] names a file that does not exist")
                continue
            lines = read(path).split("\n")
            a, b = int(a), int(b or a)
            if not (1 <= a <= b <= len(lines)):
                fail(f"{doc}: tag {f}:{a}-{b} is outside the file ({len(lines)} lines)")
                continue
            names = re.findall(r"\w+", tok)
            if not any(w in lines[a - 1] for w in names):
                fail(f"{doc}: tag `{tok}` [{f}:{a}] points at a line that does not mention it: {lines[a - 1].strip()!r}")
            n += 1
    if not exists("docs/STORE_LISTING.md"):
        fail("docs/STORE_LISTING.md missing")
    ok(f"docs: {n} trace tags point at the code they name")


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


def check_store_texts():
    """The portal rejects < and > and caps a field at 4000 characters; the
    single paste file of every store/<version>/ folder must equal what its
    one-field files say, and the manifest version must have a folder."""
    import glob

    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import make_portal_paste

    texts = sorted(glob.glob(os.path.join(ROOT, "store", "*.txt"))
                   + glob.glob(os.path.join(ROOT, "store", "*", "*.txt")))
    bad = False
    manifest = open(os.path.join(ROOT, "manifest.xml"), encoding="utf-8").read()
    current = re.search(r'<iq:application[^>]*\bversion="([^"]+)"', manifest)
    if not current or current.group(1) not in make_portal_paste.versions():
        fail(f"store/{current and current.group(1)}/ is missing: every manifest "
             "version needs its listing texts in store/<version>/")
        bad = True
    for f in texts:
        t = open(f, encoding="utf-8").read()
        rel = os.path.relpath(f, ROOT)
        if "<" in t or ">" in t:
            fail(f"{rel}: contains < or >, which the Connect IQ portal rejects")
            bad = True
        if len(t.strip()) > 4000 and not f.endswith("PASTE_IN_PORTAL.txt"):
            fail(f"{rel}: {len(t.strip())} characters, over the 4000 limit")
            bad = True
    for v in make_portal_paste.versions():
        paste = os.path.join(ROOT, "store", v, "PASTE_IN_PORTAL.txt")
        if not os.path.exists(paste) or open(paste, encoding="utf-8").read() != make_portal_paste.build(v):
            fail(f"store/{v}/PASTE_IN_PORTAL.txt is out of date: run scripts/make_portal_paste.py")
            bad = True
    if not bad:
        ok(f"{len(texts)} store text files: no < or >, within 4000 characters, paste file current")


def check_versions(version):
    if not version:
        return
    cl = read("CHANGELOG.md") if exists("CHANGELOG.md") else ""
    if not re.search(rf"## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}", cl):
        fail(f"CHANGELOG.md lacks a dated '## [{version}] - YYYY-MM-DD'")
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
    for sym in (b"ReplaySource", b"debugReplay", b"A1DBG", b"debugScenario", b"Harness", b"A1VEC", b"Vectors",
                b"t_vec_", b"LN_X", b"setLowHrForTest"):
        if sym in prg:
            fail(f"release .prg contains {sym.decode()}")
    ok(f"release .prg builds ({len(prg)} bytes) without the replay or test code")


def main():
    version = check_manifest()
    en, _ = check_resources()
    check_icons_and_images()
    check_fit(en)
    check_sources()
    check_engine()
    check_test_data()
    check_trace_tags()
    check_debug_only()
    check_keys_not_committed()
    check_versions(version)
    check_store_texts()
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
