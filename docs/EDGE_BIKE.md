# TrueAlpha1 on Garmin Edge

Status: **version 1.1.1 (based on 1.1.0 tested on an Edge 540 plus first Edge
tester feedback).** The field builds for 16 Edge products, passes simulator
unit tests (including `BufferedBitmap` font-fit checks across Edge 530, 540,
1040, 1050, Explore 2, and MTB), and v1.1.0 was run on a real **Edge 540**
(firmware 31.76, Favero power meter, 50 min indoor `3 x 10'` SST, 6 903 beats).
ANT+ coexistence with native Edge HR pairing and ECG/Kubios agreement are still
unverified in our own logs (first community tester reported stable ANT+ fixed-ID
operation alongside native BLE Edge pairing).

## What it shows

![Edge 840 1-Field bike cockpit](img/edge840-L-bike.png)

With *Next to alpha1* on `Auto`, a cycling or e-bike activity profile replaces
running pace with the cycling cockpit:

1. **8 equal-size cells (4 rows x 2 columns, 78% of height in 1-Field mode)**:
   compact single-line labels (20% of cell height, floored at `FONT_XTINY`) and
   large `FONT_NUMBER_*` digits in every cell, ordered by column:
   - **Row 0**: live `A1 AER` (zone color, trend arrow, or countdown reason like
     `Warm-up 75s`) | **Power** (`W 3s`, configurable 1 / 3 / 5 / 10 / 30 s) —
     or **HR** when no power meter has been seen (`!hasPower`)
   - **Row 1**: **Heart rate** (`HR`, directly under `alpha1`) | **Lap power**
     (`Lap W`, directly under `W 3s`) — or **Speed** (`km/h`/`mph`) | **Lap
     speed** (`Lap km/h`/`Lap mph`) when riding without a power meter
   - **Row 2**: **Lap alpha1** (`Lap A1`, discarding the first 120 s with a
     live settle countdown like `45s`) | **Rolling alpha1** (`A1 3m`, last 1 to
     10 min, default 3; needs 3 evaluations)
   - **Row 3**: **Artifacts** (`Art %`, amber >= 1.5%, red >= 3%) |
     **Cadence** (`RPM`, yielding to `Batt %` on connect or in red when `<= 20%`)
2. **Dynamic 10-minute sparkline (22% of height in 1-Field mode)**: auto-expands
   its upper bound up to `1.85` when `alpha1` exceeds `1.25` (so aerobic rides
   at ~1.5 never clip), renders `VT1` / `VT2` lines with padding, and marks the
   current sample with a colored live dot.

In **2-Fields** (`h < 75%` of screen height on Edge 530/540/840/1040/1050), the
field renders a clean **3 x 2 grid of 6 equal cards** (Rows 0–2: `alpha1` |
`W 3s`, `HR` | `Lap W`, `Lap A1` | `A1 Nm`) without squashing the sparkline.
In **3/4-Field** rows, `M` shows `alpha1` beside a 2x2 (`W 3s` | `HR`, `Lap W`
| `Lap A1`) or 1x2 (`W 3s` | `HR`) card set; on **round watches** `L` keeps the
top hero band + middle 2x2 cards (`HR`, `Lap W`, `Lap A1`, `A1 Nm`) +
sparkline; in **5+ field** grids, half-width slots center `alpha1` + zone.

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
since 1.1.0:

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
    so `alpha1 ~ 1.57` stays inside the plot). The redesigned cockpit was then
    tested on the Edge 540.
- **Still open**:
  - Native Edge `heart_rate` was absent in this file (`hr=0`), so ANT+
    coexistence while the Edge itself holds the strap still needs an explicit
    test; a 19 s mid-ride field outage (`t=865..883 s`) occurred once (prompting
    the reload `GAP` fix and stack-depth reduction).
  - No ECG or Kubios reference was recorded.

## Releasing

The Edge work is merged into `main` (this repo and the analyzer). `main`'s
`manifest.xml` carries the `id` of the released listing, so exporting a `.iq`
from `main` publishes 1.1.0 as a normal update of 1.0.0, signed with the same
key as the earlier versions.

The listing texts are in `store/1.1.0/` and the Spanish upload walkthrough is
`store/1.1.0/UPLOAD_GUIDE.md`. When users report a problem on an Edge, ask for a
TrueAlpha1 FIT file of the ride (chest strap and power meter), the Edge model
and firmware, whether the field shows the bike set on the cycling profile, and
the memory / error lines if any.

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
