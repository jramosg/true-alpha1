# TrueAlpha1

[![Connect IQ Store](https://img.shields.io/badge/Connect%20IQ-TrueAlpha1-007CC3?logo=garmin&logoColor=white)](https://apps.garmin.com/apps/f45763c7-44c3-4c9d-b8f7-904053d25e66)
[![License: PolyForm Noncommercial](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue)](LICENSE)

A Garmin Connect IQ **data field** for running that shows live **DFA alpha1**
(the short-term fractal scaling exponent of the RR intervals over a 120 s
window) from a chest strap, next to heart rate and pace, and writes both raw RR
intervals (with per-beat artifact verdicts) and live alpha1 values to the FIT
file for offline analysis.

**Version 1.1.1 is on the [Connect IQ Store](https://apps.garmin.com/apps/f45763c7-44c3-4c9d-b8f7-904053d25e66); `1.2.0` adds the live submaximal Warm-up Readiness Index (native `DataFieldAlert`, separate run/bike on-device baselines, 6-hour split-session guard, steep running slope filter, acute hypoxic altitude + camp acclimation, and FIT `warmup_readiness` field) on top of the Edge 8-field cockpit — see [docs/EDGE_BIKE.md](docs/EDGE_BIKE.md) and [docs/FIT_FIELDS.md](docs/FIT_FIELDS.md).** Tested end to end in the Connect IQ 9.3.0
simulator with the full validated DFA alpha1 pipeline (`source/Alpha1Engine.mc`
ported from `research/dfa/SPEC.md`), bit-exact with the reference `float32`
port across the 28 research test vectors (the short signal gap included) and a
10-minute continuous stream.
Two kinds of real run exist: a fenix 7 Pro Solar (firmware 26.09, 47 minutes,
chest strap; see "Evidence from a real run" below) and an Edge 540 (firmware
31.76, 50 minutes indoors with a power meter; see
[docs/EDGE_BIKE.md](docs/EDGE_BIKE.md)). Each is a single run on a single
device, so most of the hardware questions remain open.

## What you see

One field, three sizes, chosen automatically from the size of the slot on the
data screen (relative to the screen, round or rectangular, no per-device layout
files):

| Size | Content |
|------|---------|
| Small | alpha1, large, coloured, with the zone marker + trend arrow, or the reason it is not valid |
| Medium | alpha1 + heart rate + pace (or speed, or lap average pace) |
| Large | medium + artifact %, live lap alpha1 (or strap battery on connect / ≤ 20 %) and a 10-minute sparkline of alpha1 with the VT1 / VT2 lines |

### On a bike (Edge, or a watch on a bike profile)

With the *Next to alpha1* setting on `Auto` (the default), the field looks at
the activity profile: a cycling or e-bike profile shows the **bike set**
instead of pace. `Pace / speed` and `Bike` force one or the other.

| Cell | What it is |
|------|------------|
| `A1 AER` | live alpha1, coloured by zone, with zone + trend arrow (or reason) |
| `W 3s` | power averaged over the last 1, 3 (default), 5, 10 or 30 s (or `HR` without power meter) |
| `HR` | heart rate (strap, falling back to the device) — directly below alpha1 (`km/h` without power meter) |
| `Lap W` | mean power of the current lap, zeros (coasting) included — directly below `W 3s` (`Lap km/h` without power meter) |
| `Lap A1` | alpha1 of the lap, first 120 s of each lap discarded (with settle countdown) |
| `A1 3m` | alpha1 averaged over the last N minutes (setting, 1 to 10, default 3) |
| `Art %` | artifacts in the window (amber at 1.5 %, red at 3 %) |
| `RPM` | cadence in rpm (shows `Batt %` on connect or in red at 20 % or below) |

In Edge 1-Field mode these 8 cells sit in an equal-width, equal-height 4×2
grid above the 10-minute sparkline; 2-Fields shows the top 3×2 (6 cells).
The alpha1 cells are coloured by zone. The rolling alpha1 averages the valid,
non-transitional evaluations (one every 10 s) of the window; each evaluation
already looks back 120 s, so this is a smoother pacing aid, not a more
accurate alpha1. It shows `--` until three evaluations are in the window.
Power comes from the head unit (`Activity.Info.currentPower`); without a
power meter the power cells show `--`. See [docs/EDGE_BIKE.md](docs/EDGE_BIKE.md).

Colour: alpha1 at or above VT1 (0.75) green, between VT2 (0.50) and VT1 amber,
below VT2 red, grey `--` when not valid. Colour is never the only cue: the zone
is also printed (`AER`, `TRN`, `ANA`), with a `~` suffix when a sharp heart-rate
change inside the 120 s window may have inflated alpha1 (`transitional`), or
for about two minutes after a short signal gap (up to 6 s: the window is kept,
the value comes back flagged while the gap is inside it), and a
vector trend arrow (`↑` / `→` / `↓`) over recent valid evaluations. Optional
haptic vibration alerts (*Off / Below VT1 / Below VT1 and VT2*) fire only after
3 consecutive non-transitional evaluations below threshold, with hysteresis.

When alpha1 is not valid the field shows `--` and the reason (`Searching`,
`No RR data`, `Warm-up`, `Gap`, `No signal`, `Artifacts`, `Low HR`, `Flat RR`);
a number appears only when the quality gate passes: a full 120 s corrected
window, at least 100 beats, under 3 % corrected beats, and no consecutive
artifact burst longer than 9 beats. After 3 s without beats the field hides the
value; a gap of up to 6 s keeps the window (nothing is interpolated across it),
and a signal gap longer than 6 s, of unknown length or with lost beats
restarts the window (drops of up to five beats are reconstructed as `MISSED`,
see [docs/METHODS.md](docs/METHODS.md)). The gate is not infallible:
ectopic beats with under about 8 % prematurity pass it (see Limitations).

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
VT1 and VT2 thresholds, what is shown next to alpha1 (auto, pace / speed, or
the bike set), power averaging (1 to 30 s), the minutes of the rolling alpha1,
pace / speed / lap average pace, heart-rate source (strap falling back to the
device, or the device), haptic zone alerts, whether to write raw RR to the
FIT, and the FIT value for "no alpha1" (the FIT invalid value by default, or
`-1.0` for audit). English and Spanish.

### Installing on an Edge

Same `.prg` route as for a watch, with an Edge product (`scripts/build.sh
--release edge840`, then copy it to `GARMIN/Apps/` over USB). Add the field in
the Edge's data screens of a cycling profile (*Activity Profiles > <profile> >
Data Screens > Connect IQ > TrueAlpha1*). It builds for 16 Edge
products, runs in the simulator and was tested on an Edge 540
(see [docs/EDGE_BIKE.md](docs/EDGE_BIKE.md)).

## FIT file

11 developer fields: per second (`RECORD`), `alpha1` (the FIT invalid value
`FF FF FF FF` when invalid, or `-1.0` with the `fitInvalid` setting on Audit;
Garmin Connect draws `-1.0` as a negative area), `artifact_pct` (no value when
the window is empty, same setting), `transitional` (`0`/`1`: a sharp heart-rate change or a short signal gap in
the window), and raw
`rr_ticks[6]` + `rr_flag[6]` with the engine's causal verdict
(`OK`, `MISSED`, `EXTRA`, `ECTOPIC`, `OUTLIER`, `DROPPED`, `GAP`). `rr_ticks`
(id 11, 1/1024 s) is the raw RR as the strap's exact ticks, so replaying a file
reproduces the watch's alpha1 bit for bit (`ticks * 1000 / 1024` is the float
the engine saw). Recordings made with earlier builds carry `rr_ms[6]` (whole
milliseconds, id 2, now reserved) instead; the analyzer reads both. `rr_ticks`
replaces `rr_ms` rather than joining it: both together are 39 bytes of RECORD
developer data and crash the simulator (27 ran on a watch; see
[docs/FIT_FIELDS.md](docs/FIT_FIELDS.md)). Per session (`SESSION`,
flushed periodically and on `onTimerStop()`): `alpha1_avg`, `time_below_vt1_s`,
`time_below_vt2_s`, `valid_pct`. Per lap (`LAP`, discarding the first 120 s of
each lap so previous-lap beats never contaminate a step test or block):
`lap_alpha1_avg` and `lap_alpha1_end`. Names, ids, the "no value" convention and the
array scheme are in [docs/FIT_FIELDS.md](docs/FIT_FIELDS.md). The ids and
names are not meant to be compatible with Intervals.icu or any other service.

Two things the raw RR (`rr_ticks[6]`, `rr_flag[6]`) depends on:

* **Recording must be "Every Second".** Set the watch's data recording
  (Settings > System > Data Recording, the menu name varies by watch) to
  *Every Second*. With *Smart* recording the watch writes sparse `RECORD`
  messages and the per-second `rr_ticks[6]` arrays of the seconds in between are
  never written, so beats are missing from the file. The data field cannot
  detect this setting and gives no warning. `alpha1` on the screen is
  unaffected.
* **Pauses are marked.** While the activity timer is not running (manual
  pause, auto-pause, before the start) the watch writes no `RECORD`. The
  engine keeps running, so the live alpha1 does not change, but the beats whose
  verdict becomes final in that time are discarded instead of staged, and the
  first recorded second afterwards starts with a `GAP` marker (`rr_ticks` 0,
  `rr_flag` 6) before any beat, so a reader starts a new segment instead of
  joining the RR across the pause. The marker is also written if the engine's
  queue ever overflows. Not yet checked on a real watch.

## Devices

93 watches and 16 Edge bike computers (Edge 530, 540, 550, 830, 840, 850,
1030, 1030 Plus, 1030 Bontrager, 1040, 1050, 1060, Explore 2, Explore 3,
Explore 3 Plus, MTB): every product in the SDK whose device file gives a data
field at least 128 KB of heap (`scripts/gen_products.py` generates the list in
`manifest.xml` from the SDK device files). Devices with less (for example
fenix 6, Forerunner 245, Edge 130 and Edge 520, 32 KB) cannot run it, and
neither can the API 3.1 and older Edges (520 Plus, 820, Explore, 1000).
Handheld GPS units are out of scope. The Edge targets are listed above.

## Limitations & documentation

* Tuned and evaluated for running heart rates (100–195 bpm); below ~100 bpm
  the artifact detector over-corrects and the field often shows `--`.
* Ectopic beats with 10–15 % prematurity are caught by the compensated
  short-long pair rule (83 % sensitivity on held-out synthetic series); below
  about 8 % they are not detected. Sharp HR changes inflate alpha1 for ~2 min
  (flagged with `~`, not corrected). The optional opening of the tolerance
  floor at low heart rate is implemented but off (`LOWHR_ENABLED = false`,
  see [docs/METHODS.md](docs/METHODS.md)).
* The artifact corrector's reference takes back beats reconstructed as ectopic
  (same number of beats) but not missed- or extra-beat ones, which lowered the
  false flags on real resting recordings from 30 to 18; the pre-registered
  criterion for the held-out artifact interval was not met, see CHANGELOG.
* No respiration rate or automatic threshold detection yet
  (see [docs/FUTURE_IMPROVEMENTS.md](docs/FUTURE_IMPROVEMENTS.md)).
* Further reading: [docs/STORE_LISTING.md](docs/STORE_LISTING.md) (Connect IQ
  Store copy & comparison), [docs/METHODS.md](docs/METHODS.md) (Monkey C engine
  vs `SPEC.md`), [docs/VALIDATION.md](docs/VALIDATION.md) (test evidence and
  10-phase watchdog design), [docs/FIT_FIELDS.md](docs/FIT_FIELDS.md),
  [research/dfa/REPORT.md](research/dfa/REPORT.md).

## What was verified, and what was not

Verified (Connect IQ SDK & simulator 9.3.0; offline Python checks):

* All 59 Monkey C unit tests (`scripts/run_tests.sh`) pass on `fenix7pro`
  and `edge840` (the 56 before the bike set also passed on `fr955`,
  `fenix6pro` and `fenix8solar47mm`; the three bike tests were not run there): all 28 SPEC vectors (the short
  signal gap of SPEC 4.6.1 included) and a 10-minute stream bit-exact against
  `research/dfa/dfa_f32.py`, `Math.ln` accuracy, gap semantics (a short gap
  keeps the window, a long one restarts it, an evaluation in progress
  survives a short one, the queue-to-engine hole handling), the pair-rule and low-HR switch tests, 0-byte
  hot-path allocation, 13,720-byte engine footprint, phase timing, and
  fuzzing.
* `tests/verify_project.py --build`: manifest, permissions, EN/ES strings,
  settings, FIT ids, bounded buffers, engine SPEC constants/weights/hot-path
  rules, doc trace tags, and release `.prg` builds verified free of
  `ReplaySource` and test symbols. Multi-device `.iq` export compiles across
  all 93 products (139 device builds).
* 10-phase evaluation (`Limits.ENGINE_PERIOD = 10`, refreshing every 10 s)
  gives a 4x–12x margin against the simulator's `compute()` watchdog.

Evidence from a real run (one run: fenix 7 Pro Solar, firmware 26.09, 47
minutes, 10 laps of 1 km at about 5:00 to 5:40 /km, heart rate 115 to 139 bpm):

* The field ran at 1 Hz for the whole run with no gap in the 2 833 `RECORD`s,
  and the 11 developer fields were written (the `rr_ms[6]` / `rr_flag[6]` arrays
  serialised correctly; file size 291 KiB for 47 minutes).
* RR reception inside a data field worked: 6 082 beats stored (2.15 per second,
  never more than 5 in one record). According to the runner, the strap was
  connected to the watch over BLE and to the field over ANT+ at the same time.
* `compute()` kept running while the field was off-screen: the runner switched
  data screens many times and the recording stayed continuous (the number and
  length of the switches were not logged).
* Garmin Connect draws the `-1.0` sentinel as a filled negative area on its
  "DFA alpha1" graph (axis -2 to 2) for the warm-up and for the seconds hidden by
  the quality gate, which distorts the chart. The default for seconds without a
  valid alpha1 is therefore now the FIT "invalid" value (setting *FIT value when
  no alpha1*, `Audit: -1.0` is still selectable). How Connect draws that value
  has not been observed yet.
* The 10-phase evaluation published a value every 10 s (258 publications,
  median spacing 10 s). alpha1 was valid for 90.7 % of the run; the first value
  came at 155 s (artifacts of 11 to 14 % in the first 100 s) and one 109 s
  stretch was hidden by the artifact gate (3.4 % against the 3 % limit).
* The pause/gap marker path ran: one `GAP` (flag 6) at 1 s, from beats received
  before the timer started.
* Replaying the stored beats through the float32 port reproduces what the watch
  published: with the RR reconstructed from 1/1024 s ticks (the FIT stores
  rounded milliseconds), 43 % of the published values are bit-identical and 94 %
  differ by less than 0.001 (maximum 0.002); blocks of the run where no RR falls
  in an ambiguous millisecond bin are 100 % identical. This checks the port, not
  the physiology.

Not verified (needs more runs, other straps or other tests):

* ANT+ for the field while the watch also uses ANT+ for the same strap (the run
  above had the watch on BLE), and the field over BLE. On an Edge, the same
  question for a strap that the bike computer itself has paired (the Edge 540
  ride had no native heart rate in its FIT).
* The `compute()` watchdog margin on hardware (the field was not killed during
  the run, but no per-phase time is recorded).
* How Garmin Connect draws the FIT invalid value (needs one run with the new
  default), the new `rr_ticks[6]` field on a watch (the run above used the
  previous layout with `rr_ms[6]`), and the limit of developer data per `RECORD`
  message on a watch (27 bytes worked there; the simulator crashes at 39).
* Pauses and auto-pause on hardware, and any comparison with an ECG or Kubios.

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

## License

Code under the **[PolyForm Noncommercial License 1.0.0](LICENSE)**: you may read, use, modify and share it for **noncommercial** purposes (personal use, study, research, teaching). Commercial use, including redistributing the app or derivatives in paid stores or services, needs written permission from the copyright holder. This is a source-available license, not an OSI open source one. The TrueAlpha1 name and logo are not covered by the license.

## Related repositories

This repository holds only the watch app, its documentation and the DFA research (`research/dfa/`). The TrueAlpha1 Lab web analyzer (FastAPI backend and Astro frontend) is a private repository; its backend imports `research/dfa/` from this one.
