# TrueAlpha1 — Garmin Connect IQ Upload Guide

Ready-to-upload package for [Garmin Connect IQ Developer Portal](https://apps.garmin.com/en-US/developer/upload).

> **Listing texts live in one folder per version** (`store/1.0.0/`, `store/1.1.0/`, ...), each with the description and what's new in English and Spanish plus a `PASTE_IN_PORTAL.txt` that gathers them for pasting. Images are shared and stay in `store/`. For the 1.1.0 (Edge) upload steps, see [1.1.0/UPLOAD_GUIDE.md](1.1.0/UPLOAD_GUIDE.md) (Spanish).
>
> **Adding a version:** copy the previous folder to `store/<version>/`, edit the four texts, run `python3 scripts/make_portal_paste.py <version>`; `tests/verify_project.py` checks that the manifest version has a folder, that the texts stay within the portal limits and that the paste file is current.
>
> The portal rejects the characters `<` and `>` in text fields. The texts in this folder no longer contain them (`tests/verify_project.py` checks it); if you pasted an older version of the public description with "< 3%" or "> 3 s" it was edited, so re-paste it only if you update that listing.

---

## Step 1 — App Package (`.iq`)

Upload the compiled multi-device release package:
- **File:** [bin/TrueAlpha1.iq](file:///Users/jon/sandbox/apps/true-alpha1/bin/TrueAlpha1.iq) (`5.2 MB`, 93 supported Garmin watches, EN + ES)

> **Wording note:**
> Per [README.md](../README.md), the engine is verified in the Connect IQ simulator and on synthetic data, there is one real run on a fenix 7 Pro Solar and one on an Edge 540, and nothing has been compared against ECG or Kubios.
> - Use only the store wording the outcome table of [docs/REAL_WORLD_VALIDATION.md](../docs/REAL_WORLD_VALIDATION.md) allows. Until the reference experiment (g) of that document is done, the listing must not say that the output is validated, laboratory- or research-grade, equal to Kubios, or better than other fields.

---

## Step 2 — Store Details & Metadata

| Portal Field | Value |
|---|---|
| **App Name (English)** | `TrueAlpha1 — Live DFA α1 & Thresholds` |
| **App Name (Spanish)** | `TrueAlpha1 — DFA α1 y Umbrales en Vivo` |
| **App Type** | Data Field (auto-detected from `.iq` manifest) |
| **Category** | `Health & Fitness` / `Running` |
| **Pricing** | `Free` |
| **Supported Languages** | `English`, `Spanish` |
| **Version** | the one in `manifest.xml` (currently `1.1.0`) |

### Descriptions & Release Notes (Plain Text — No Markdown)
Garmin Connect IQ strips/ignores Markdown and enforces a **4,000-character limit** per field. The descriptions keep the *Data Recording = Every Second* (Smart Recording) and pause `GAP` notes. Paste from the folder of the version you upload (`tests/verify_project.py` checks the limit), either the four files or the single `PASTE_IN_PORTAL.txt`:
- **English Description:** `store/<version>/description_en.txt`
- **Spanish Description:** `store/<version>/description_es.txt`
- **English What's New:** `store/<version>/whats_new_en.txt`
- **Spanish What's New:** `store/<version>/whats_new_es.txt`
- **All of them in portal order:** `store/<version>/PASTE_IN_PORTAL.txt`

`store/1.0.0/` is what the public listing says today; it is kept as it is for the record.

---

## Step 3 — Store Images (All Sized & Compressed Within Garmin Limits)

Every image is opaque `RGB` (no alpha channel) and sized strictly below Garmin's portal caps (`300 KB` Cover, `2 MB` Hero, `150 KB` Screen Images):

| Portal Slot | File | Dimensions | Garmin Limit |
|---|---|---|---|
| **Cover Image** | [store/cover_500x500.png](file:///Users/jon/sandbox/apps/true-alpha1/store/cover_500x500.png) | `500 × 500 px` (PNG) | `300 KB` |
| **Hero Image (English)** | [store/hero_en_1440x720.png](file:///Users/jon/sandbox/apps/true-alpha1/store/hero_en_1440x720.png) | `1440 × 720 px` (PNG) | `2 MB` |
| **Hero Image (Spanish)** | [store/hero_es_1440x720.png](file:///Users/jon/sandbox/apps/true-alpha1/store/hero_es_1440x720.png) | `1440 × 720 px` (PNG) | `2 MB` |
| **Screen Image 1** (Aerobic + Sparkline) | [store/screen_1_aerobic_live.jpg](file:///Users/jon/sandbox/apps/true-alpha1/store/screen_1_aerobic_live.jpg) | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 2** (VT1 / VT2 Step Tests) | [store/screen_2_thresholds_step_test.jpg](file:///Users/jon/sandbox/apps/true-alpha1/store/screen_2_thresholds_step_test.jpg) | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 3** (Artifact Gate & `~`) | [store/screen_3_honest_quality_gate.jpg](file:///Users/jon/sandbox/apps/true-alpha1/store/screen_3_honest_quality_gate.jpg) | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 4** (3 Adaptive Layouts) | [store/screen_4_adaptive_layouts.jpg](file:///Users/jon/sandbox/apps/true-alpha1/store/screen_4_adaptive_layouts.jpg) | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 5** (FIT Audit & Dual Radio) | [store/screen_5_fit_audit_dual_radio.jpg](file:///Users/jon/sandbox/apps/true-alpha1/store/screen_5_fit_audit_dual_radio.jpg) | `720 × 720 px` (JPG) | `150 KB` |

### Edge (bike) screen images — from version 1.1.0

Real Connect IQ simulator captures of the Edge 540 (replayed test data, not a ride), composed to 720 × 720 JPG by `scripts/render_edge_store_assets.py` from the raw captures in `store/edge/`. They show the bike set (power, lap power, lap α1, α1 over the last 3 min). Upload them as Screen Images 6 to 9 only together with the build that contains the bike set; the footnote on each image says it is a simulator capture. They are not real-device photos: replace them with captures from the Edge 540 when you have them.

| Portal Slot | File | Dimensions | Garmin Limit |
|---|---|---|---|
| **Screen Image 6** (Edge, aerobic) | `store/screen_6_edge_bike_aerobic.jpg` | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 7** (Edge, ANA zone) | `store/screen_7_edge_bike_threshold.jpg` | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 8** (Edge, artifact gate) | `store/screen_8_edge_bike_quality_gate.jpg` | `720 × 720 px` (JPG) | `150 KB` |
| **Screen Image 9** (Edge, two fields) | `store/screen_9_edge_bike_two_fields.jpg` | `720 × 720 px` (JPG) | `150 KB` |

To redo the raw captures (needs an unlocked desktop):
```bash
RAW_OUT=store/edge LAYOUT="1 Field" scripts/screenshots.sh edge540 rect bike bike-ana bike-artifacts
RAW_OUT=store/edge LAYOUT="2 Fields" scripts/screenshots.sh edge540 rect bike
python3 scripts/render_edge_store_assets.py
```

To regenerate all visual assets cleanly at any time:
```bash
python3 scripts/render_store_assets.py
```

> **Images were re-rendered with the corrected wording.** The text printed on them lives in `scripts/render_store_assets.py` (hero: "Live DFA α1 for Running" / "DFA α1 en Vivo para Correr"; screen 3: "Hides α1 When Data Is Doubtful", "A gap over 6 s restarts the window" (the mock next to it shows the `-- Gap` state; shorter gaps keep the window and flag it `~`, which is described in the text, not drawn); screen 5: "float32 Port Checked in Simulator", with no test count that could go stale). If you change that script or any claim, re-run it and look at every image once before uploading.

### Claims checklist before pressing "Submit"

- [ ] No "research-grade", "laboratory-grade", "rigorous" or "better than ..." in text or images.
- [ ] No "Kubios-style" or "matching Kubios"; at most "equivalence with Kubios not verified".
- [ ] "Bit-exact" is always tied to the float32 reference port (a code check), never to physiology.
- [ ] No sentence promising the field "never" shows a wrong value (ectopics of 10-15 % are not detected; see `research/dfa/REPORT.md`).
- [ ] No comparison with other fields or apps.
- [ ] "Not yet validated against ECG or Kubios" stays visible until [docs/REAL_WORLD_VALIDATION.md](../docs/REAL_WORLD_VALIDATION.md) has been completed and its outcome table allows stronger wording.
