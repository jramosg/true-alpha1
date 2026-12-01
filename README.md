# TrueAlpha1

A Garmin Connect IQ **data field** for running that shows live **DFA alpha1**
(the short-term fractal scaling exponent of the RR intervals over a 120 s
window) from a chest strap, next to heart rate and pace, and writes both raw RR
intervals (with per-beat artifact verdicts) and live alpha1 values to the FIT
file for offline analysis.

**Version 0.1.0, personal beta.** Tested end to end in the Connect IQ 9.3.0
simulator with the full validated DFA alpha1 pipeline (`source/Alpha1Engine.mc`
ported from `research/dfa/SPEC.md`), bit-exact with the reference `float32`
port across 18 test vectors and a 10-minute continuous stream. It has not yet
run on a physical watch with a chest strap.

## What you see

One field, three sizes, chosen automatically from the size of the slot on the
data screen (relative to the screen, round or rectangular, no per-device layout
files):

| Size | Content |
|------|---------|
| Small | alpha1, large, coloured, with the zone marker + trend arrow, or the reason it is not valid |
| Medium | alpha1 + heart rate + pace (or speed, or lap average pace) |
| Large | medium + artifact %, live lap alpha1 (or strap battery on connect / ≤ 20 %) and a 10-minute sparkline of alpha1 with the VT1 / VT2 lines |

Colour: alpha1 at or above VT1 (0.75) green, between VT2 (0.50) and VT1 amber,
below VT2 red, grey `--` when not valid. Colour is never the only cue: the zone
is also printed (`AER`, `TRN`, `ANA`), with a `~` suffix when a sharp heart-rate
change inside the 120 s window may have inflated alpha1 (`transitional`), and a
vector trend arrow (`↑` / `→` / `↓`) over recent valid evaluations. Optional
haptic vibration alerts (*Off / Below VT1 / Below VT1 and VT2*) fire only after
3 consecutive non-transitional evaluations below threshold, with hysteresis.

When alpha1 is not valid the field shows `--` and the reason (`Searching`,
`No RR data`, `Warm-up`, `Gap`, `No signal`, `Artifacts`, `Low HR`, `Flat RR`);
it never shows a number it cannot stand behind and never bridges a signal gap.
The quality gate requires a full 120 s corrected window, at least 100 beats,
under 3 % corrected beats, and no consecutive artifact burst longer than 9
beats.

In a slot too small for the marker, only the value is shown. If the bezel cuts
a round slot so that three columns do not fit, the medium layout stacks and
falls back to small if needed.

Simulator screenshots (synthetic replay data; colours follow the simulator's
MIP/AMOLED palettes) are in `docs/img/`:

| Large | Medium | Small |
|-------|--------|-------|
| ![large, aerobic](docs/img/fenix7pro-L-aer.png) | ![medium](docs/img/fenix7pro-M.png) | ![small](docs/img/fenix7pro-S.png) |
| ![large, transition](docs/img/fenix7pro-L-trn.png) | ![medium, AMOLED](docs/img/fr965-M.png) | ![small, fr255](docs/img/fr255-S.png) |
| ![large, anaerobic](docs/img/fenix7pro-L-ana.png) | ![medium, venu 3](docs/img/venu3-M.png) | |
| ![large, not valid](docs/img/fenix7pro-L-nosignal.png) | ![medium, rectangular](docs/img/venusq2-M.png) | |

## Connecting the strap

The watch does not expose RR intervals to a Connect IQ data field during an
activity, so the field talks to the strap directly over ANT+ or BLE. The
*Sensor* setting chooses `Auto` (both radios, locking onto whichever delivers
an RR interval first and stopping the other), `ANT+ only`, or `BLE only`.

* **BLE.** Most straps accept one BLE connection at a time. If the watch (or a
  phone, or a bike computer) has the strap paired over BLE, the field cannot
  take it: forget or disable the BLE pairing in the watch's sensor settings
  first (or use ANT+ if your strap supports both). The field connects to the
  closest strap advertising the Heart Rate Service, or, with *BLE strap: Last
  used*, only to the one it used last (by name).
* **ANT+.** ANT+ is a broadcast, so other receivers can listen to the same strap
  at the same time. In principle this works alongside the watch's own ANT+
  pairing; this has **not been verified for a data field**: pending real-device
  test (including whether a free ANT channel is available while the watch has
  its own sensors open). The field searches for any ANT+ strap, for the last
  one used, or for a fixed device id.
* The strap must send RR intervals (a heart-rate-only strap shows `No RR data`).

## Installing on a watch for a run

1. Build the release `.prg` for your watch (needs the Connect IQ SDK and your
   signing key; the repository contains no key):
   ```
   export CONNECTIQ_KEY=/path/to/your/developer_key.der
   scripts/build.sh --release fenix7pro
   ```
   This produces `bin/TrueAlpha1-fenix7pro-release.prg`. **Never** install a
   debug build (`scripts/build.sh fenix7pro`): debug builds enable the
   synthetic `ReplaySource`.
2. Connect the watch by USB and copy `bin/TrueAlpha1-<device>-release.prg` to
   `GARMIN/Apps/` on the watch.
3. On the watch, add the field to a data screen of your Run activity:
   *Settings > Activities & Apps > Run > Data Screens*, add/edit a field, and
   choose *Connect IQ > TrueAlpha1*.
4. **Before your first run:** allow ~2 minutes of running for the initial
   `Warm-up` window to fill before expecting a live alpha1 number. If using
   BLE, ensure the chest strap is not already claimed via BLE by the watch or
   your phone.

Settings (Garmin Connect app / Connect IQ): sensor mode, ANT+ strap, BLE strap,
VT1 and VT2 thresholds, pace / speed / lap average pace, heart-rate source
(strap falling back to watch, or watch), haptic zone alerts, and whether to
write raw RR to the FIT. English and Spanish.

## FIT file

11 developer fields: per second (`RECORD`), `alpha1` (`-1.0` when invalid),
`artifact_pct` (`-1.0` when window empty), `transitional` (`0`/`1`), and raw
`rr_ms[6]` + `rr_flag[6]` with the engine's causal verdict (`OK`, `MISSED`,
`EXTRA`, `ECTOPIC`, `OUTLIER`, `DROPPED`, `GAP`). Per session (`SESSION`,
flushed periodically and on `onTimerStop()`): `alpha1_avg`, `time_below_vt1_s`,
`time_below_vt2_s`, `valid_pct`. Per lap (`LAP`, discarding the first 120 s of
each lap so previous-lap beats never contaminate a step test or block):
`lap_alpha1_avg` and `lap_alpha1_end`. Names, ids, sentinel convention and the
array scheme are in [docs/FIT_FIELDS.md](docs/FIT_FIELDS.md). The ids and
names are not meant to be compatible with Intervals.icu or any other service.

## Devices

93 watches: every product in the SDK whose device file gives a data field at
least 128 KB of heap (`scripts/gen_products.py` generates the list in
`manifest.xml` from the SDK device files). Devices with less (for example
fenix 6 and Forerunner 245, 32 KB) cannot run it. Edge bike computers and
handheld GPS units are out of scope in v0.1.0.

## Limitations & documentation

* Tuned and evaluated for running heart rates (100–195 bpm); below ~100 bpm
  the artifact detector over-corrects and the field often shows `--`.
* Ectopic beats with 10–15 % prematurity fall below the minimum threshold and
  are not detected. Sharp HR changes inflate alpha1 for ~2 min (flagged with
  `~`, not corrected).
* No respiration rate, power, readiness, or automatic threshold detection in
  v0.1.0 (see [docs/FUTURE_IMPROVEMENTS.md](docs/FUTURE_IMPROVEMENTS.md)).
* Further reading: [docs/STORE_LISTING.md](docs/STORE_LISTING.md) (Connect IQ
  Store copy & comparison), [docs/METHODS.md](docs/METHODS.md) (Monkey C engine
  vs `SPEC.md`), [docs/VALIDATION.md](docs/VALIDATION.md) (test evidence and
  10-phase watchdog design), [docs/FIT_FIELDS.md](docs/FIT_FIELDS.md),
  [research/dfa/REPORT.md](research/dfa/REPORT.md).

## What was verified, and what was not

Verified (Connect IQ SDK & simulator 9.3.0; offline Python checks):

* All 30 Monkey C unit tests (`scripts/run_tests.sh`) pass on `fenix7pro`,
  `fr955`, `fenix6pro`, and `fenix8solar47mm`: 18 SPEC vectors and a 10-minute
  stream bit-exact against `research/dfa/dfa_f32.py`, `Math.ln` accuracy, gap
  abort semantics, 0-byte hot-path allocation, 13,632-byte engine footprint,
  phase timing, and fuzzing.
* `tests/verify_project.py --build`: manifest, permissions, EN/ES strings,
  settings, FIT ids, bounded buffers, engine SPEC constants/weights/hot-path
  rules, doc trace tags, and release `.prg` builds verified free of
  `ReplaySource` and test symbols. Multi-device `.iq` export compiles across
  all 93 products (139 device builds).
* 10-phase evaluation (`Limits.ENGINE_PERIOD = 10`, refreshing every 10 s)
  gives a 4x–12x margin against the simulator's `compute()` watchdog.

Not verified (needs a real strap and watch on a run):

* ANT+ and BLE reception inside a data field (adapted from TrueHRV's receivers
  which worked in a watch app on a fenix 7 Pro, not yet tested in a data
  field), including battery page/service readouts.
* ANT+ channel availability while the watch has its own sensors open.
* The `compute()` watchdog and timing on physical watch hardware.
* Real-watch FIT output (array serialization, `-1.0` chart handling in Garmin
  Connect, long-run file size) and whether `compute()` runs while the field is
  off-screen.

## Working on it

```
scripts/build.sh [device]            debug .prg (synthetic RR replay on)
scripts/build.sh --sim fenix7pro     build and run in the simulator
scripts/build.sh --release [device]  release .prg for a watch
scripts/build.sh --export            multi-device .iq
scripts/run_tests.sh [device ...]    unit tests in the simulator
scripts/gen_products.py --write      regenerate the device list and icon overrides
scripts/make_icons.py                render the launcher icons
scripts/screenshots.sh               capture simulator screen states
python3 tests/verify_project.py      static checks (--build also compiles a release)
```

If `monkeydo` hangs, kill stale simulator helpers with `pkill -f MonkeyDoDeux`
and run again.

Layout of the code: `Alpha1Field` (the data field), `Alpha1Engine` (validated
DFA alpha1 pipeline), `SensorManager` with `AntHrmReceiver` and
`BleHrmReceiver` (adapted from TrueHRV), `RrQueue`, `FitFields`, `Layouts`,
`FieldState`, `Settings`, `Limits` (every buffer size), and `ReplaySource`
(debug builds only).
