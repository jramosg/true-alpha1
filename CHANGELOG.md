# Changelog

TrueAlpha1 is available on the [Connect IQ Store](https://apps.garmin.com/apps/f45763c7-44c3-4c9d-b8f7-904053d25e66). The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.2.0] - 2026-12-11

Live submaximal Warm-up Readiness Index (ARI) on watches and Edge bike computers,
sharing the exact HR-adjusted DFA alpha1 residual curve (`zToScore`) with
TrueAlpha1 Lab. Builds for 109 products, passes `tests/verify_project.py --build`,
and passes 64/64 Connect IQ simulator unit tests (`t_warmup_readiness_parity`
with 50 checks on `fenix7pro`).

### Added
- **Warm-up Readiness tracker (`source/WarmupReadiness.mc`)**: evaluates clean
  non-transitional DFA alpha1 windows (`artifactPct < 3%`, `HR in [100, hrCap]`)
  between minutes 3 and 12 of the session, locking after 6 valid evaluations and
  refining until minute 12. Persists separate on-device EWMA baselines for
  running and cycling in 2 atomic `Application.Storage` keys (`rdBike`/`rdRun`
  and `rdMeta`).
- **Native Garmin popup (`source/ReadinessAlert.mc`)**: triggers a native
  `WatchUi.DataFieldAlert` on lock (plus a 60 s badge on the field) showing the
  readiness score (5–96), tier (`PRIME`, `READY`, `CAP`, `RECOVER`, or `CAL`),
  and warm-up alpha1/HR summary.
- **Physiological guards**:
  - **6-hour split-session protection**: evaluated lazily at minute 3 so a saved
    warm-up followed by a separate interval workout or brick does not pollute
    the baseline or re-trigger a false alert.
  - **On-foot steep-grade filter (> 6%)**: cumulative-distance slope gate skips
    steep climbs/descents during running warm-ups (cycling uses power/HR and is
    immune).
  - **Acute hypoxic altitude & camp acclimation**: flags acute altitude
    (`>= 1600 m` and `>= +600 m` above home baseline) as `[ALT]` without
    polluting the home baseline, automatically acclimating after 12 altitude
    sessions and ignoring indoor trainer/treadmill virtual altitude (`dist == 0`).
- **FIT session field & settings**: added FIT session developer field
  `warmup_readiness` (id 13, 27-byte `RECORD` payload unchanged) and Connect IQ
  settings for `readinessMode` (Auto / Lab / Off), `warmupBaseA1`, `warmupBaseHr`,
  `warmupBaseSd`, and `hrVt1Cap`.
- **Unit tests (`tests-mc/source/Tests.mc`)**: added `t_warmup_readiness_parity`
  covering `zToScore` parity, LAB custom SD, split-session cooldown, slow steep
  climb rejection + flat recovery, acute hypoxia, 12-session camp acclimation,
  indoor immunity, and `commitOnFinish` gating.

### Notes
- Connect IQ DataFields cannot distinguish Save from Discard on `onTimerReset()`;
  activities finished between 7 and 12 minutes commit their warm-up baseline
  (shorter `< 7 min` false starts are never committed).

## [1.1.1] - 2026-12-10

Edge bike cockpit usability refinement following first Edge tester feedback:
equal-sized 8-field 4x2 grid in 1-Field mode, intuitive column alignment, and
large numeric digits for artifacts and cadence.

### Changed
- **8 equal-size fields in Edge 1-Field mode** (`Layouts.drawBikeL`, `putCard`,
  `putAlphaCard`): replaced the asymmetric hero + 2x2 + cramped 8%-height footer
  strip with a uniform 4-row x 2-column grid (78% of height) above the dynamic
  10-minute sparkline (22% of height). Reduced label height from 28% to 20% of
  cell height (floored at `FONT_XTINY`) and moved `%` / `RPM` units into the
  labels (`Art %`, `RPM`, `Batt %`) so every cell's value uses `FONT_NUMBER_*`.
- **Intuitive column order** (`Alpha1Field.refreshBike`): placed `HR` directly
  below live `alpha1` and `Lap W` directly below `W 3s` (with power), or `km/h`
  and `Lap km/h` below `alpha1` and `HR` (without a power meter).
- **2-Fields Edge mode** (`h < 75%` of screen height): renders a clean 3x2 grid
  of 6 equal cells (`alpha1` | `W 3s`, `HR` | `Lap W`, `Lap A1` | `A1 Nm`)
  without squashing the sparkline. `putBikeMCards` uses the same ordered slots
  (`0..3`) without duplicating the hero cell lookup.
- **No-power speed cards and cadence retention**: without a power meter, the
  second row displays instantaneous `km/h` (`mph`) and `Lap km/h` (`Lap mph`)
  side by side; cadence cell retains `"0"` while coasting once a cadence sensor
  has been seen in the activity (`_everCadence`).

## [1.1.0] - 2026-12-10

Edge bike computers. Builds for 160 devices, passes 62 simulator unit tests (including
`BufferedBitmap` font-fit checks across Edge 530/540/1040/1050 and watches),
and was tested on a real Edge 540, including the redesigned cockpit (`3 x 10'`
SST indoor ride with Favero power meter, `6 903` beats; ANT+ coexistence with
native Edge HR pairing and ECG/Kubios agreement remain open — see
`docs/EDGE_BIKE.md`).

### Added
- 16 Edge bike computers as targets (530, 540, 550, 830, 840, 850, 1030,
  1030 Plus, 1030 Bontrager, 1040, 1050, 1060, Explore 2, Explore 3, Explore 3
  Plus, MTB), with launcher icons for their sizes.
- Redesigned Edge / cycling cockpit (`Layouts.drawBikeL`, `putBikeCards`,
  `drawBikeM`, `putBikeMCards`): hero `alpha1` + `power` (or `HR` if no power
  meter is active), a 2x2 center grid of two-line large-digit cards (`Lap W`,
  `HR`, `Lap A1` with 120 s settle countdown, `A1 Nm`), footer with `Art %`
  (amber/red severity tinting) and cadence / strap battery (red `<= 20 %`), and
  dynamic-range sparkline (`yMax` up to `1.85`, live endpoint dot).
- 2-Fields (`50%` height) Edge layout uses Hero + 2x2 large cards across all
  Edge resolutions (`h < 75%` of screen height); half-width small slots center
  `alpha1` + zone instead of squeezing two numbers side-by-side.
- Audible tone fallback (`Attention.playTone`) for VT1/VT2 alerts on Edge
  computers without vibration hardware.
- Warm-up / post-gap countdown (`Alpha1Engine.getWarmupRemainingSec()`),
  `BikeMetrics.everHadPower()`, mid-ride field-reload `GAP` marker on
  `timerTime > 2000`, and synthetic `ReplaySource.cadence()`.
- Unit tests for `BikeMetrics`, `getWarmupRemainingSec()`, and `LayoutTests.mc`
  (`t_layouts_render_and_fonts`) across 5 slot geometries.

### Fixed
- Eliminated a Monkey C VM `Stack Overflow Error` in `drawBikeM` / `drawBikeL`
  discovered by `t_layouts_render_and_fonts` by deduplicating `putBikeMCards`,
  splitting `drawBikeFooter` / `drawBikeLRound`, routing `draw()` directly to
  `drawBikeL()`, and inlining `colorFor()`.
- Fixed Run-mode `drawL()` row 2 so high-artifact tinting applies only to the
  artifact label and not to lap/battery text.
- *Heart rate source* says "Device (watch or bike computer)" and
  `scripts/gen_products.py` no longer excludes Edge devices.

## [1.0.0] - 2026-12-03

First public version. The data field works end to end in the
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
- Unit tests in the simulator (`monkeyc -t`, `scripts/run_tests.sh`): the 28
  research test vectors (the short signal gap of SPEC 4.6.1 included) and a 10
  minute stream compared with the float32 port
  (verdicts, corrected beats, artifact %, gate reason, transitional marker,
  alpha1), plus Float and `Math.ln` semantics, gap handling, heap use of the
  hot path, phase timing and fuzzing. `tests/verify_project.py` checks the
  engine constants and structure against the SPEC.
- FIT developer fields: `alpha1` and `artifact_pct` (both written every second,
  with the FIT invalid value `FF FF FF FF` when there is no value; the setting
  "FIT value when no alpha1" can write `-1.0` instead, "Audit": Garmin Connect
  drew `-1.0` as a negative area in the first real run, so the invalid value is
  the default; how Connect draws it is not yet observed), `transitional`, raw RR (`rr_ticks[6]`, see
  below; `rr_ms[6]` in the first builds) and `rr_flag[6]` per second (with the
  engine's verdict for each beat),
  `alpha1_avg`, `time_below_vt1_s`, `time_below_vt2_s`, `valid_pct` for the
  session, and clean `LAP` metrics (`lap_alpha1_avg`, `lap_alpha1_end`,
  discarding the first 120 s of each lap so previous-lap beats do not
  contaminate step tests or intervals) (see `docs/FIT_FIELDS.md`).
- FIT developer field `rr_ticks` (id 11, `UINT16[6]`, 1/1024 s, `RECORD`): the
  raw RR as the strap's exact ticks, replacing `rr_ms` (id 2), which is no
  longer created (the id stays reserved; `rr_flag` is unchanged and the
  `writeFitRr` setting controls both fields). `rr_ms` was rounded to whole
  milliseconds, so a replay of the file through the float32 port reproduced the
  watch's alpha1 only when the ticks could be guessed (43 % of the values of a
  47 minute run); `ticks * 1000 / 1024` is the float the engine received, so
  `rr_ticks` makes the replay exact. It replaces `rr_ms` instead of being
  added because both together made 39 bytes of RECORD developer data and the
  simulator crashed on loading (31 bytes passed; 27 is the size that ran on a
  fenix 7 Pro): the RECORD developer data is back to 27 bytes and
  `tests/verify_project.py` fails above 31. The conversion on the watch,
  `(rr * 1.024f + 0.5f).toNumber()`, round-trips every tick from 1 to 65 535
  (checked in numpy float32; unit tests `t_fit_rr_ticks_roundtrip` and
  `t_fit_rr_ticks_stage`). The analyzer (`fit_parser.py`) and
  `scripts/compare_reference.py` read `rr_ticks` when the file has it and
  `rr_ms` otherwise (recordings of earlier builds, such as the first real run).
- Settings: sensor mode (auto/ANT+/BLE), ANT+ strap (any/last/fixed id), BLE
  strap (closest/last), VT1 (0.75) and VT2 (0.50), pace / speed / lap average
  pace, HR source, haptic zone alerts (`Off` / `Below VT1` / `Below VT1 and
  VT2` with 3-eval non-transitional hysteresis), write raw RR to the FIT.
  English and Spanish.
- Compensated short-long pair rule (SPEC 4.4.1, `PAIR_ENABLED = true`): a beat
  below the normal band by more than the dip tolerance (`TAU_DIP = 0.08`, at
  least) followed by one above it whose mean keeps the period is one ectopic
  pair; both raw beats are flagged `ECTOPIC` and two corrected beats of the
  mean replace them. This catches ectopic beats with 10-15 % prematurity (83 %
  sensitivity on held-out synthetic series), which sit inside the 15 %
  tolerance floor. No new state and no extra sort: the MAD is computed once per
  beat and shared by the three tolerances. Reconstructed beats do not enter the
  reference (ectopic ones excepted, next entry) and count towards its reseed,
  so it cannot lock onto a harmonic of the RR. Tests: vectors 19 and 20,
  `t_pair_rule_mild_ectopic`.
- Reference reseed refinement (SPEC 4.5, "C2"): beats reconstructed as
  `ECTOPIC` (same number of beats, value inside the match band) go back into
  the reference, `k` times, before the reseed check (if that check fires the
  reference ends empty); `MISSED`, `EXTRA` and `OUTLIER` still do not, and six
  non-`OK` beats in a row still empty it. No new constants or state. Measured
  effect (`research/dfa/REPORT.md` 5.10): false flags on the real resting
  recordings 30 -> 18, the four harmonic-lock tests still pass. Honest status:
  the pre-registered criterion C (RMSE of the 2-3 % artifact interval on the
  held-out set <= 0.030) was NOT met (0.0391, against 0.0390 with the previous
  reseed); on a replica with new seeds even the logic from before the reseed
  change misses it (0.0344), so the criterion hardly discriminates. The rule
  was adopted on the user's explicit instruction to fix the reseed regression,
  not because the whole budget passed. Vectors 12 and 23 changed (23 now has 2
  `ECTOPIC` beats and `ok` at all 8 evaluations); the other 26 are bit-identical.
  Test: `t_ectopic_reenters_reference`.
- Opening of the tolerance floor at low heart rate (SPEC 4.4.2): implemented
  and unit-tested but **off** (`LOWHR_ENABLED = false`): it breaks the 53 bpm
  strong-RSA harmonic-lock test. The product behaves as with the rule absent;
  only the test build can switch it on (vectors 21 and 22 are recorded with it
  on, vector 23 is the same series with the default). Test:
  `t_lowhr_opening_switch`.
- Short signal gaps (SPEC 4.6.1, `SOFT_GAP_ENABLED = true`): a hole of up to
  6 s (`G_SOFT_MS`) no longer empties the window. The reference, the ring and
  the 120 s clock are kept, nothing is interpolated across it, the first
  corrected beat after it carries a junction mark (bit 7 of its flag byte), the
  DFA leaves out the boxes that straddle it (`gaps` is the reason when more
  than 3 junctions or less than 5/6 of the boxes remain) and every window that
  contains a junction, or ends just before one, is published with
  `transitional = true`: the `~` of the screen and the same FIT field, for
  about two minutes. A hole longer than 6 s, of unknown length (BLE
  reconnection, a queue overflow that lost beats) or with an empty window is
  the hard reset of before, so any text that says that every gap above 3 s
  restarts the window is out of date. The field hides the value after 3 s
  without beats and restarts the window only after 6 s; the new `BeatFeed`
  measures the length of a hole with the queue times of the beats around it;
  the FIT gets a `GAP` marker for every hole, short or long. An evaluation in
  progress goes on through a short gap and its result is marked too (a
  conservative addition to the SPEC that the vectors cannot see). Measured in
  the simulator (`fenix7pro`): all 28 research vectors and the 10-minute stream
  bit-exact (`maxAlphaDiff = 0`), engine heap 13,640 -> 13,720 bytes, phase
  times at the 1 ms resolution of the timer (means 1.1-2.9 ms, maximum 4 ms,
  against a maximum of 3 ms before). Synthetic data and unit tests only: no
  real strap dropout has been seen. Tests: vectors 24-28 (25 is the input of
  24 with a hole of unknown length: hard reset), `t_soft_gap_keeps_window`,
  `t_hard_gap_beyond_soft_limit`, `t_soft_gap_keeps_evaluation`,
  `t_beat_feed_holes`.
- Live vector trend arrow (`↑`/`→`/`↓`) next to the zone marker and live lap
  `alpha1` readout in the Large layout (with strap battery surfaced on connect
  and `<= 20 %`).
- Real-watch reliability hardening: automatic BLE recovery/re-scan on GATT or
  pairing failures (`dropDeviceAndRescan`, profile failure retry), queue/stage
  cleanup on `onTimerReset()`, final FIT session flush on `onTimerStop()`, and
  tiny-slot sparkline guard.
- Garmin Connect IQ Store listing in English and Spanish (`docs/STORE_LISTING.md`).
- Pauses in the FIT: while the activity timer is not running (manual pause,
  auto-pause, before the start) the watch writes no `RECORD`, so the raw beats
  whose verdict became final then would have been staged, cleared and never
  written, with nothing marking the hole. `VerdictFeed` now drains and discards
  those verdicts (the engine keeps running, the live alpha1 is unchanged) and
  stages a `GAP` marker (RR 0, `rr_flag` 6) as the first slot of the first
  recorded second afterwards, also when the engine's queue overflowed. The
  decision is unit-tested (`t_fit_*`); behaviour on a real watch is not yet
  checked.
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

### Analyzer (`analyzer/`, TrueAlpha1 Lab)
- Per-visitor isolation: every activity belongs to an anonymous owner (cookie
  `ta1_owner`) and every route and the trends summary are scoped to it; another
  visitor's id answers 404. Existing rows without an owner stay hidden unless
  `ADOPT_LEGACY_ACTIVITIES=true` (set by `dev.sh`, off in `docker-compose.yml`),
  which lets the first visitor adopt them.
- Abuse limits: `MAX_UPLOAD_MB` (25, enforced before the multipart body is
  spooled), `MAX_ACTIVITIES_PER_OWNER` (200), per-process rate limits on
  uploads and on recompute / window-inspect, bounded recompute requests,
  configurable `CORS_ORIGINS`.
- Docker image: root `.dockerignore` (host `node_modules` / `.venv` no longer
  shadow the image's), pinned pnpm and uv, frozen installs, non-root user,
  healthcheck, security headers and a body limit in Caddy.
- HRVT1 / HRVT2 are no longer estimated from sessions that cannot support them.
  A constant-pace session (P5-P95 heart-rate spread under 15 bpm, fewer than 6
  independent windows, or alpha1 explained by elapsed time rather than by
  heart rate) is refused with a reason shown in the UI instead of numbers; the
  bootstrap interval is widened to the classical interval with the effective
  number of independent windows. Stored HRVT columns are refreshed once at
  start (`THRESHOLDS_VERSION`, marker file in `DATA_DIR`).
- Lap table: "alpha1 cola" (mean of the evaluations in the last 60 s, each over
  a 120 s window) now carries an overlap-aware +/- and no hard zone label when
  the interval straddles VT1 / VT2; new "alpha1 4 min" (one DFA over the last
  240 s of laps of 300 s or more); the "drift" is a Theil-Sen trend that
  ignores the first 4 minutes of a lap; automatic stage detection as an
  alternative to the watch's laps.
- FIT parsing: a record-timestamp jump of more than 3 s with no matching beats
  (pause, auto-pause, Smart Recording) starts a new RR segment instead of
  stitching the time axis.
- The alpha / subscript glyphs of the UI no longer turn into capital Alpha or
  fall back to a system font.
- **TRUE LABS Web Platform & Multi-User Beta (`https://truealpha1.jonramos.dev`):**
  - Unified Obsidian telemetry UI (`Archivo` + `Instrument Serif` + `JetBrains Mono`) with `TrueHRV <-> TrueAlpha1` suite switcher and full bilingual **EN / ES** reactivity across the workbench, synchronized uPlot charts, Mathematical Window Inspector, HRVT1/HRVT2 inference, 3-zone Seiler / 5-zone `TrainingZonesCard`, longitudinal `/trends/` dashboard, and KaTeX `/methods/` whitepaper.
  - Multi-user PostgreSQL/SQLite authentication (`ta1_session` cookie, `scrypt` password hashing, `LoginFailure` rate limiting, GDPR JSON export & account deletion) with `REQUIRE_AUTH_FOR_PERSONAL_DATA` gating uploads, recomputes, exports, and trends behind Free Beta accounts while keeping shared precomputed demo sessions (`SHARED_DEMO_OWNER`) accessible for interactive preview (`ENFORCE_PRO_PLAN` + `GRANDFATHER_BETA_FOUNDERS` post-beta controls).
  - Dual-target `analyzer/Dockerfile` (`backend-runtime` for host-Nginx static serving + compressed `.npz` streams).

### Known limitations
- Raw RR in the FIT needs the watch's data recording set to *Every Second*. With
  *Smart* recording the `rr_ticks[6]` arrays of the seconds between records are
  lost, and the data field cannot detect the setting.
- Tuned and checked for running heart rates of 100 to 195 bpm; below about 100
  bpm the field often shows `--`. Ectopic beats with 10-15 % prematurity are
  detected (pair rule), those under about 8 % are not. A sharp heart-rate change inflates alpha1 for about two minutes
  (marked `~`, not corrected).
- Validated on synthetic RR and four resting recordings, not against an ECG.
- BLE and ANT+ reception inside a data field, the `compute()` watchdog and
  timing on real hardware (the simulator enforces a limit of its own, the unit
  test runner none), ANT+ coexistence with the watch's own sensors and the FIT
  output on a real watch have not been tested.
