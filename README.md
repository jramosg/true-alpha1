# TrueAlpha1

A Garmin Connect IQ **data field** for running that shows live **DFA alpha1**
(the short-term fractal scaling exponent of the RR intervals, over a window of
about two minutes) from a chest strap, next to heart rate and pace, and writes
the raw RR and the alpha1 values to the FIT file so a run can be reprocessed
offline.

**Version 0.1.0, personal beta, alpha quality.** Only its author uses it. The
alpha1 value on the screen is **not meaningful yet**: the calculation is a
deterministic stub (a function of the mean RR) that exists so the rest of the
app can be built and tested. The validated algorithm (artifact correction
included) is developed separately in `research/dfa/` and will be ported into
`source/Alpha1Engine.mc` later.

## What you see

One field, three sizes, chosen from the size of the slot on the data screen
(relative to the screen, round or rectangular, no per-device layout files):

| Size | Content |
|------|---------|
| Small | alpha1, large, coloured, with the zone marker or the reason it is not valid |
| Medium | alpha1 + heart rate + pace (or speed) |
| Large | medium + artifact %, strap battery and a 10 minute sparkline of alpha1 with the VT1 / VT2 lines |

Colour: alpha1 at or above VT1 (0.75) green, between VT2 (0.50) and VT1 amber,
below VT2 red, grey `--` when not valid. Colour is never the only cue: the zone
is also printed (`AER`, `TRN`, `ANA`), with a `*` when more than 5 % of the
beats in the window were artifacts. When alpha1 is not valid the field shows
`--` and the reason (`Searching`, `No RR data`, `Warm-up`, `No signal`,
`Artifacts`); it never shows a number it cannot stand behind and never bridges
a signal gap. The 5 % marker is a placeholder until the validated pipeline
defines its own quality rules.

In a slot too small for the marker, only the value is shown (colour only). If
the bezel cuts a slot so much that three columns do not fit, the medium layout
stacks, then falls back to the small one.

Simulator screenshots (synthetic replay data, stub values; the colours are the
simulator's MIP/AMOLED palettes) are in `docs/img/`:

| Large | Medium | Small |
|-------|--------|-------|
| ![large, aerobic](docs/img/fenix7pro-L-aer.png) | ![medium](docs/img/fenix7pro-M.png) | ![small](docs/img/fenix7pro-S.png) |
| ![large, transition](docs/img/fenix7pro-L-trn.png) | ![medium, AMOLED](docs/img/fr965-M.png) | ![small, fr255](docs/img/fr255-S.png) |
| ![large, anaerobic](docs/img/fenix7pro-L-ana.png) | ![medium, venu 3](docs/img/venu3-M.png) | |
| ![large, not valid](docs/img/fenix7pro-L-nosignal.png) | ![medium, rectangular](docs/img/venusq2-M.png) | |

## Connecting the strap

The watch does not give RR intervals to a data field during an activity, so the
field talks to the strap directly, over ANT+ or over BLE. The setting
*Sensor* chooses `Auto` (both radios, the first one that delivers an RR
interval wins and the other is stopped), `ANT+ only` or `BLE only`.

* **BLE.** Most straps accept one BLE connection at a time. If the watch (or a
  phone, or a bike computer) has the strap paired as a sensor, the field cannot
  take it: forget the strap in the watch's sensor settings first. The field
  connects to the closest strap that advertises the Heart Rate Service, or,
  with *BLE strap: Last used*, only to the one it used last (by name).
* **ANT+.** ANT+ is a broadcast, so other receivers can listen to the same strap
  at the same time. In principle this works alongside the watch's own ANT+
  pairing; this has **not been verified for a data field**: pending real-device
  test (including whether a free ANT channel is available while the watch has
  its own sensors open). The field searches for any ANT+ strap, for the last
  one used, or for a fixed device id.
* The strap must send RR intervals (a heart-rate-only band shows `No RR data`).

## Installing on a watch

1. Build the release file for your watch (needs the Connect IQ SDK and your own
   signing key; the repository contains no key):
   ```
   export CONNECTIQ_KEY=/path/to/your/developer_key.der
   scripts/build.sh --release fenix7pro
   ```
   This produces `bin/TrueAlpha1-fenix7pro-release.prg`. The debug build
   (`scripts/build.sh fenix7pro`) contains the simulator replay and must not
   be used for a real run.
2. Connect the watch by USB and copy the `.prg` to `GARMIN/Apps/` on the watch.
3. On the watch add the field to a data screen of the running activity:
   *Settings > Activities & Apps > Run > Data Screens*, add a field, choose
   Connect IQ and TrueAlpha1.

Settings (Garmin Connect app / Connect IQ): sensor mode, ANT+ strap, BLE strap,
VT1 and VT2, pace or speed, heart-rate source (strap, falling back to the watch,
or watch), and whether to write the raw RR to the FIT.

## FIT file

Per second: `alpha1` (only when valid), `artifact_pct`, and the raw RR of that
second with a per-beat flag (`rr_ms[6]`, `rr_flag[6]`). Per session:
`alpha1_avg`, `time_below_vt1_s`, `time_below_vt2_s`, `valid_pct`. Names, ids and
the array scheme are in [docs/FIT_FIELDS.md](docs/FIT_FIELDS.md). The ids and
names are not meant to be compatible with Intervals.icu or any other service.

## Devices

93 watches: every product in the SDK whose device file gives a data field at
least 128 KB of heap (`scripts/gen_products.py` generates the list in
`manifest.xml` from the SDK device files). Devices with less (for example
fenix 6 and Forerunner 245, 32 KB) cannot run it. Edge bike computers and
handheld GPS units are out of scope.

## Limitations

* The alpha1 calculation is a stub (see above).
* No respiration rate, power, readiness, automatic threshold detection or long
  plots; no Edge devices; not published anywhere.
* The field runs only while the data screen with it is part of the activity;
  it does not start an activity.
* Memory (simulator): 36 to 37 KB of heap in use on the 256 KB devices, 45 KB
  on a fenix 6 Pro (128 KB class, 82 KB free); buffers are fixed-size.

## What was verified, and what was not

Verified (Connect IQ simulator 9.3.0, debug build with the replay; static
checks):

* The project compiles with no errors for the 93 products (the compiler
  reports 139 device builds for the `.iq` export) and the release build has no
  `ReplaySource` code.
* The field runs in the simulator without exceptions (error counter 0, all eight
  FIT fields created and written without an exception) on a round MIP watch
  (fenix 7 Pro), round AMOLED watches (fr965, venu 3), a small round one
  (fr255), a rectangular one (venu sq 2) and two 128 KB-class ones (fenix 6 Pro,
  fenix 8 Solar 47 mm), in the data-field layouts the simulator offers.
* A 10 minute run on the fenix 7 Pro (620 `compute()` calls): free heap constant
  at 222,168 bytes (36,328 in use of 258,496), slowest `compute()` 5 ms,
  including three simulated 5 s signal gaps, which show `--` and `No signal`
  and are not bridged. Simulator timing says nothing about a real watch.
* `tests/verify_project.py`: manifest, permissions, EN/ES strings, settings,
  FIT ids, forbidden APIs, bounded buffers, replay not in release builds
  (`--build` also compiles the release `.prg` and looks for the replay in it).

Not verified (needs a real strap or watch):

* ANT+ and BLE reception inside a data field; the receivers are the TrueHRV
  ones, which worked on a real fenix 7 Pro in a watch app, but never in a data
  field. The ANT+ battery page and the BLE Battery Service are untested with a
  strap.
* ANT channel availability while the watch has its own sensors.
* The `compute()` watchdog and timing on real hardware (the simulator is not
  representative).
* The FIT output on a real watch (how the array fields are written, whether
  `alpha1` repeats on invalid seconds).
* Whether `compute()` keeps running while the data screen is not visible (the
  RR queue holds 128 beats, about 30 seconds, then drops the oldest and marks a
  gap).

## Working on it

```
scripts/build.sh [device]            debug .prg (synthetic RR replay on)
scripts/build.sh --sim fenix7pro     build and run in the simulator
scripts/build.sh --release [device]  release .prg for a watch
scripts/build.sh --export            multi-device .iq
scripts/gen_products.py --write      regenerate the device list and icon overrides
scripts/make_icons.py                render the launcher icons
python3 tests/verify_project.py      static checks (--build also compiles a release)
```

If `monkeydo` hangs, kill stale simulator helpers with `pkill -f MonkeyDoDeux`
and run again.

Layout of the code: `Alpha1Field` (the data field), `Alpha1Engine` (the stub;
the interface to keep), `SensorManager` with `AntHrmReceiver` and
`BleHrmReceiver` (adapted from TrueHRV), `RrQueue`, `FitFields`, `Layouts`,
`FieldState`, `Settings`, `Limits` (every buffer size) and `ReplaySource`
(debug builds only).
