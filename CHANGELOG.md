# Changelog

TrueAlpha1 is a personal beta: only its author runs it. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.1.0] - unreleased

First version, personal beta. The data field works end to end in the
simulator with the validated alpha1 pipeline; it has not run on a watch with
a strap.

### Added
- Connect IQ data field (`datafield`) showing alpha1, heart rate and pace/speed
  in three sizes (small, medium, large with a 10 minute sparkline and the
  VT1/VT2 lines), coloured by zone and with a text marker, `--` plus the reason
  when alpha1 is not valid. Round and rectangular screens, no per-device layout
  files.
- RR from the strap over ANT+ (device type 120) or BLE (Heart Rate Service),
  adapted from TrueHRV's receivers: 16-bit rollover, 1/1024 s timestamps,
  Page 4 missed-beat recovery, single-flight BLE writes, dual-radio
  arbitration with lock on the first RR, `dispose()` to break reference
  cycles. Strap HR and battery (ANT+ page 7, BLE Battery Service) are read.
- A bounded RR queue between the radio callbacks and `compute()`, drained at
  most six beats per second.
- `Alpha1Engine`: the validated DFA alpha1 pipeline of `research/dfa/SPEC.md`
  ported to Monkey C: causal median/MAD artifact corrector with sum matching,
  120 s window, smoothness-priors detrending, DFA-1 over scales 4 to 16, a
  gate (full window, at least 100 beats, under 3 % corrected, no run of more
  than 9), and the transitional marker for sharp heart-rate changes. One
  evaluation every 10 `compute()` calls, one phase per call (the simulator's
  watchdog leaves only a factor below 2 over the heaviest of the SPEC's five
  phases, so the same arithmetic runs in ten, each at least four times below
  the trip point), no allocation after construction. alpha1 is refreshed every
  10 s.
- The field shows `--` with the reason (`Warm-up`, `Gap`, `No signal`,
  `Artifacts`, `Low HR`, `Flat RR`) when alpha1 is not valid, and `~` after the
  zone when a sharp heart-rate change may have inflated it.
- Unit tests in the simulator (`monkeyc -t`, `scripts/run_tests.sh`): the 18
  test vectors and a 10 minute stream compared with the float32 port
  (verdicts, corrected beats, artifact %, gate reason, transitional marker,
  alpha1), plus Float and `Math.ln` semantics, gap handling, heap use of the
  hot path, phase timing and fuzzing. `tests/verify_project.py` checks the
  engine constants and structure against the SPEC.
- FIT developer fields: `alpha1` and `artifact_pct` (both `-1.0` when there is
  no value, written every second), `transitional`, raw `rr_ms[6]` and
  `rr_flag[6]` per second (with the engine's verdict for each beat),
  `alpha1_avg`, `time_below_vt1_s`, `time_below_vt2_s`, `valid_pct` for the
  session, and clean `LAP` metrics (`lap_alpha1_avg`, `lap_alpha1_end`,
  discarding the first 120 s of each lap so previous-lap beats do not
  contaminate step tests or intervals) (see `docs/FIT_FIELDS.md`).
- Settings: sensor mode (auto/ANT+/BLE), ANT+ strap (any/last/fixed id), BLE
  strap (closest/last), VT1 (0.75) and VT2 (0.50), pace / speed / lap average
  pace, HR source, haptic zone alerts (`Off` / `Below VT1` / `Below VT1 and
  VT2` with 3-eval non-transitional hysteresis), write raw RR to the FIT.
  English and Spanish.
- Live vector trend arrow (`↑`/`→`/`↓`) next to the zone marker and live lap
  `alpha1` readout in the Large layout (with strap battery surfaced on connect
  and `<= 20 %`).
- Real-watch reliability hardening: automatic BLE recovery/re-scan on GATT or
  pairing failures (`dropDeviceAndRescan`, profile failure retry), queue/stage
  cleanup on `onTimerReset()`, final FIT session flush on `onTimerStop()`, and
  tiny-slot sparkline guard.
- Garmin Connect IQ Store listing in English and Spanish (`docs/STORE_LISTING.md`).
- Debug-only `ReplaySource` (synthetic RR: AR(1) noise, HR ramp or steady,
  artifacts, a signal gap; six scenarios with a pre-roll into the engine, one
  per screen state) so the field runs in the simulator without a strap. It is
  not compiled into release builds.
- `scripts/build.sh` (debug, `--release`, `--sim`, `--export`),
  `scripts/gen_products.py` (device list from the SDK device files),
  `scripts/run_tests.sh` and `scripts/gen_test_data.py` (unit tests),
  `scripts/screenshots.sh` (simulator screenshots of the screen states),
  `tests/verify_project.py` (static checks), `docs/METHODS.md` (the engine
  against the SPEC) and `docs/VALIDATION.md` (what was and was not verified).

### Known limitations
- Tuned and checked for running heart rates of 100 to 195 bpm; below about 100
  bpm the field often shows `--`. Ectopic beats with 10-15 % prematurity are
  not detected. A sharp heart-rate change inflates alpha1 for about two minutes
  (marked `~`, not corrected).
- Validated on synthetic RR and four resting recordings, not against an ECG.
- BLE and ANT+ reception inside a data field, the `compute()` watchdog and
  timing on real hardware (the simulator enforces a limit of its own, the unit
  test runner none), ANT+ coexistence with the watch's own sensors and the FIT
  output on a real watch have not been tested.
