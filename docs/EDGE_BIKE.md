# TrueAlpha1 on Garmin Edge (beta)

Status: **beta.** The field builds for 16 Edge products and runs in the
Connect IQ simulator. It has **not** been run on a bike computer, with a power
meter, or on the road. Nothing below about real Edge behaviour is verified.

## What it shows

With *Next to alpha1* on `Auto`, a cycling or e-bike activity profile
replaces heart rate + pace with the bike set. Cells, in the order they are
filled (two per row, one per row in a narrow slot):

1. power, averaged over the last 1 / 3 / 5 / 10 / 30 s (default 3 s)
2. lap power: mean over the seconds of the lap with the timer running, zeros
   (coasting) included, nulls (no sample) skipped
3. heart rate (strap, else the device)
4. lap alpha1: mean of the clean evaluations of the lap, first 120 s of each
   lap discarded, so the previous lap does not leak into a step
5. rolling alpha1: mean of the valid, non-transitional evaluations of the last
   N minutes (1 to 10, default 3)
6. artifacts % (or strap battery on connect / at 20 % or less)

The alpha1 cells are coloured by the VT1 / VT2 zone. A tall slot shows all
six cells and the 10-minute sparkline; a half-height Edge field shows four or
two; a wide, short one shows alpha1 beside the power.

The rolling alpha1 is a smoothing of an estimate that already looks back
120 s, so it is steadier, not more accurate; it needs three evaluations (30 s)
before it shows.

## Setup

1. `scripts/build.sh --release edge840` (or your model), copy the `.prg` to
   `GARMIN/Apps/` on the Edge over USB. Never install a debug build.
2. Add the field to a data screen of a cycling profile.
3. Strap: ANT+ is received alongside the Edge's own pairing (ANT+ HR is a
   broadcast). Most BLE straps accept one connection: if the Edge holds the
   strap over BLE, the field cannot take it (use ANT+, or a strap with two BLE
   connections). Neither was tried on an Edge.
4. Data Recording must be *Every Second* for the raw RR in the FIT file.

## FIT and the analyzer

No FIT field was added: the Edge already records power, and the analyzer
reads it. TrueAlpha1 FIT files from an Edge load in the TrueAlpha1 Lab like
watch files; on the analyzer's `beta/edge-bike` branch HRVT1 / HRVT2 are also
given in watts (power averaged over the same 120 s window as alpha1).

## Not verified

* Any run on an Edge. In particular: heap use and the `compute()` watchdog
  (the Edge VM is the same API level family as the watches, 128 KB data field
  heap, but timing is unmeasured), whether the activity profile is readable from
  a data field on each Edge (`Activity.getProfileInfo()`; if not, set the
  setting to `Bike`), how the cells look on each screen (only
  `edge840`-sized slots were rendered in the simulator).
* ANT+ and BLE strap behaviour next to the Edge's own sensor handling.
* Power from a real meter (dropouts, 0 versus null).

## Getting it to testers

Keep the released 1.0.0 listing as it is and ship the Edge build separately:

1. Work happens on the `beta/edge-bike` branch (this repo and the analyzer).
   This branch carries the manifest `id` of the earlier **beta** app in the
   portal (`14b10cb1-e3df-4541-b428-ea0ec54d87ff`), so the build replaces that
   beta entry; the public listing uses `c8b8a0ad-347c-4cb0-8b65-25784a80362d`
   on `main`. When merging to `main`, keep the public id.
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
