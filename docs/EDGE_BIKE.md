# TrueAlpha1 on Garmin Edge (beta)

Status: **beta.** The field builds for 16 Edge products, passes 62 simulator
unit tests (including `BufferedBitmap` font-fit checks across Edge 530, 540,
1040 and 1050), and has **one** indoor ride recorded on a real **Edge 540**
(firmware 31.76, Favero power meter, 50 min `3 x 10'` SST, 6 903 beats).
ANT+ coexistence with native Edge HR pairing and ECG/Kubios agreement are
still unverified.

## What it shows

With *Next to alpha1* on `Auto`, a cycling or e-bike activity profile replaces
running pace with the cycling cockpit:

1. **Hero band (top)**: live `alpha1` with zone color, trend arrow and
   `AER`/`TRN`/`ANA` marker (or countdown reason like `Warm-up 75s`) beside
   **power** averaged over 1 / 3 / 5 / 10 / 30 s (default 3 s). When no power
   meter has been seen yet (`!hasPower`), the right hero slot automatically
   shows **heart rate** (`bpm`).
2. **Center 2x2 large metric cards** (two-line cards with muted label above and
   large `FONT_NUMBER_*` digits below):
   - **Lap power** (timer-on seconds, coasting counts, nulls skipped) — or
     **Speed** when riding without a power meter
   - **Heart rate** (strap, else device) — or **Artifacts %** when HR is in
     the hero slot
   - **Lap alpha1**: mean of clean evaluations of the lap, discarding the first
     120 s (shows a live settling countdown like `45s` until ready)
   - **Rolling alpha1**: mean of valid, non-transitional evaluations of the last
     N minutes (1 to 10, default 3; needs 3 evaluations)
3. **Footer strip (1-Field)**: `Art %` on the left (amber >= 1.5 %, red >= 3 %)
   and **cadence** (`rpm`) on the right (yielding to strap battery on connect
   or in red when `<= 20 %`).
4. **Dynamic 10-minute sparkline (1-Field)**: auto-expands its upper bound up to
   `1.85` when `alpha1` exceeds `1.25` (so aerobic rides at ~1.5 never clip),
   renders `VT1` / `VT2` lines with padding, and marks the current sample with
   a colored live dot.

In **2-Fields** (`50%` height on Edge 530/540/840/1040/1050), the field switches
to a clean **Hero + 2x2 large cards** view without squashing the sparkline,
keeping every center number readable at a glance. In **3/4-Field** rows, `M`
shows `alpha1` beside a 2x2 or 1x2 card set; in **5+ field** grids, half-width
slots center `alpha1` + zone cleanly instead of cramming two numbers.

Zone alerts (`Below VT1` / `Below VT1 and VT2`) use **audible tones**
(`Attention.playTone`) on Edge computers that lack a vibration motor.

## Setup

1. `scripts/build.sh --release edge840` (or your model), copy the `.prg` to
   `GARMIN/Apps/` on the Edge over USB. Never install a debug build.
2. Add the field to a data screen of a cycling profile.
3. Strap: ANT+ is received alongside the Edge's own pairing (ANT+ HR is a
   broadcast). Most BLE straps accept one connection: if the Edge holds the
   strap over BLE, the field cannot take it (use ANT+, or a strap with two BLE
   connections).
4. Data Recording must be *Every Second* for the raw RR in the FIT file.

## FIT and the analyzer

No FIT field was added: the Edge already records power, and the analyzer reads
it. TrueAlpha1 FIT files from an Edge load in TrueAlpha1 Lab like watch files;
on `beta/edge-bike`:

- When the Edge FIT carries `rr_ticks` without native `heart_rate` (e.g., strap
  paired only to the data field), `fit_parser.py` synthesizes 1 Hz HR from the
  gap-free RR segments and backfills lap `avg_hr` / `max_hr`.
- Silent mid-ride RR-stream outages > 6 s without a `flag=6` marker (such as a
  CIQ field reload) are split and re-anchored to record timestamps.
- HRVT1 / HRVT2 are reported in both bpm and watts (`120 s` power window), with
  session fatigue drift (`Δα1 / 10 min`) and fresh-state watt estimates.

## First real Edge 540 ride (2026-12-10, 3 x 10' SST)

- **Device**: Garmin Edge 540 (firmware 31.76) + Favero Assioma power meter
  (FTP 251 W), 50 min indoor (`3001` records, `6 903` beats, `0.23 %`
  artifacts).
- **Verified**:
  - Live `alpha1` on segment 2 matched `research/dfa/dfa_f32.py` bit-for-bit
    at the expected pipeline lag across `121/199` transitions (remaining diffs
    only from 1 Hz vs beat-synchronous alignment).
  - Clean lap `alpha1` dropped across the three 220 W SST blocks (`0.82 ->
    0.74 -> 0.69`), and the analyzer recovered `HRVT1 = 151.8 bpm / 220.1 W`
    (`237.8 W` fresh), `HRVT2 = 159.1 bpm / 234.0 W` (`263.0 W` fresh),
    fatigue drift `-0.097 / 10 min`, and all 7 session stages.
  - Real-device photo feedback (`IMG_6321`): center text in the original grid
    was too small for cockpit readability, prompting the 2x2 large-card
    redesign (`42 px` `FONT_NUMBER_MEDIUM` digits on Edge 540, `48 px` on
    1040, `82 px` on 1050) and dynamic sparkline scaling (`yMax` up to `1.85`
    so `alpha1 ~ 1.57` stays inside the plot).
- **Still open**:
  - Native Edge `heart_rate` was absent in this file (`hr=0`), so ANT+
    coexistence while the Edge itself holds the strap still needs an explicit
    test; a 19 s mid-ride field outage (`t=865..883 s`) occurred once (prompting
    the reload `GAP` fix and stack-depth reduction).
  - No ECG or Kubios reference was recorded.

Keep the released 1.0.0 listing as it is and ship the Edge build separately:

1. Work happens on the `beta/edge-bike` branch (this repo and the analyzer).
   In the public repo, `manifest.xml` carries a neutral placeholder `id` (which
   is sufficient for simulator runs and USB `.prg` sideload testing). Set your
   Connect IQ Developer Portal app `id` only locally when exporting a `.iq`
   package, and do not commit it.
2. Bump `manifest.xml` and the changelog only when a build is uploaded.
3. Upload that build to the Connect IQ developer portal as a **beta app**
   (a separate, unlisted entry) and invite testers with an Edge 540 / 840 or
   similar; check the portal for its current limits on beta apps.
4. Ask testers for: a TrueAlpha1 FIT file of a ride with a chest strap and a
   power meter, the Edge model and firmware, whether the field shows the bike
   set on the cycling profile, and the memory / error lines if any.
5. Merge to `main` and publish as a normal update after a ride has been
   analysed end to end (field -> FIT -> TrueAlpha1 Lab).

## One real Edge 540 file from another alpha1 app

A tester shared one indoor session recorded on an Edge 540 with another
alpha1 data field: 46 min, 10 min easy then 3 x 10 min at about 215 to 225 W
with 2 min recoveries, power meter and chest strap. It is a single ride, with
no ECG or Kubios reference, so it says nothing about which app's alpha1 is
more accurate. It is kept outside the repositories; the analyzer has an
opt-in regression test for it (`TA1_REAL_RIDE_FIT`, skipped otherwise).

What the file does show, with this analyzer:

- The numbers the head unit wrote are reproduced: average power 191.6 W,
  normalized power 200.6 W, max 292 W, FTP 257 W, 7 laps.
- That app records only a per-second alpha1, an artifact figure and a
  respiration rate; there is no raw RR in the file, so its alpha1 cannot be
  recomputed or audited. TrueAlpha1 writes the raw RR ticks and a verdict per
  beat to the FIT.
- The mean of alpha1 over a whole lap is pulled up by the first 120 s of the
  lap, which are still the previous lap's beats: 0.97, 0.96 and 0.86 over the
  three 10 min blocks, against 0.84, 0.82 and 0.73 once those 120 s are left
  out. That gap of 0.12 to 0.14 is what the lap alpha1 of this field avoids by
  design.
- At the same 215 to 225 W, alpha1 fell 0.087 per 10 min (fatigue or cardiac
  drift). The analyzer reports it and gives the thresholds for a fresh state
  next to the session average: 243 W instead of 218 W for HRVT1, 274 W instead
  of 233 W for HRVT2 (95% CIs in the Lab). The fresh-state value is an
  extrapolation to the start of the session, not a measurement.
- The session splits into its 7 blocks, with the 2 min recoveries as stages
  of their own, from power alone.
