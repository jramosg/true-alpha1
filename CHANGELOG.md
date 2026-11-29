# Changelog

TrueAlpha1 is a personal beta: only its author runs it. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.1.0] - unreleased

First version, personal beta. The project skeleton works end to end in the
simulator; the alpha1 calculation is still a stub.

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
- `Alpha1Engine` interface with a deterministic STUB (a function of the mean
  RR). The validated algorithm replaces its body later.
- FIT developer fields: `alpha1`, `artifact_pct`, raw `rr_ms[6]` and `rr_flag[6]`
  per second, and `alpha1_avg`, `time_below_vt1_s`, `time_below_vt2_s`,
  `valid_pct` for the session (see `docs/FIT_FIELDS.md`).
- Settings: sensor mode (auto/ANT+/BLE), ANT+ strap (any/last/fixed id), BLE
  strap (closest/last), VT1 (0.75) and VT2 (0.50), pace or speed, HR source,
  write raw RR to the FIT. English and Spanish.
- Debug-only `ReplaySource` (synthetic RR: HR ramp 120 to 170 bpm, respiration,
  artifacts, a signal gap) so the field runs in the simulator without a strap.
  It is not compiled into release builds.
- `scripts/build.sh` (debug, `--release`, `--sim`, `--export`),
  `scripts/gen_products.py` (device list from the SDK device files),
  `tests/verify_project.py` (static checks).

### Known limitations
- Alpha1 values are not meaningful yet (stub engine).
- BLE and ANT+ reception inside a data field, the `compute()` watchdog on real
  hardware, ANT+ coexistence with the watch's own sensors and the FIT output
  on a real watch have not been tested.
