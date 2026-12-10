# TrueAlpha1 — Garmin Connect IQ Upload Guide

Ready-to-upload package for [Garmin Connect IQ Developer Portal](https://apps.garmin.com/en-US/developer/upload).

> **Edge beta (1.1.0):** use [BETA_UPLOAD_GUIDE.md](BETA_UPLOAD_GUIDE.md) (Spanish) for the beta entry; this guide is for the public listing.
>
> The portal rejects the characters `<` and `>` in text fields. The texts in this folder no longer contain them (`tests/verify_project.py` checks it); if you pasted an older version of the public description with "< 3%" or "> 3 s" it was edited, so re-paste it only if you update that listing.

---

## Step 1 — App Package (`.iq`)

Upload the compiled multi-device release package:
- **File:** [bin/TrueAlpha1.iq](file:///Users/jon/sandbox/apps/true-alpha1/bin/TrueAlpha1.iq) (`5.2 MB`, 93 supported Garmin watches, EN + ES)

> **Beta vs. Public Launch Note:**
> Per [README.md](file:///Users/jon/sandbox/apps/true-alpha1/README.md), the engine and 30 unit tests are verified in the Connect IQ 9.3.0 simulator and on synthetic data, while real-watch ANT+/BLE reception and hardware timing have not yet been tested on a physical watch and chest strap, and nothing has been compared against ECG or Kubios.
> - **Upload as Beta App** (check **Beta App** in the Garmin Developer Portal) and install it via Garmin Connect / Connect IQ on your own watch. Keep it Beta until the real-watch experiments (a) to (f) in [docs/REAL_WORLD_VALIDATION.md](file:///Users/jon/sandbox/apps/true-alpha1/docs/REAL_WORLD_VALIDATION.md) are done.
> - **Before switching to public:** run the reference experiment (g) of that document and use only the store wording its outcome table allows. Until then the listing must not say that the output is validated, laboratory- or research-grade, equal to Kubios, or better than other fields.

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
| **Version** | `1.0.0` |

### Descriptions & Release Notes (Plain Text — No Markdown)
Garmin Connect IQ strips/ignores Markdown and enforces a **4,000-character limit** per field. Both descriptions are currently under the limit (check after any edit with `wc -m store/description_en.txt store/description_es.txt`) and keep the *Data Recording = Every Second* (Smart Recording) and pause `GAP` notes. Paste directly from these plain-text files:
- **English Description:** [store/description_en.txt](file:///Users/jon/sandbox/apps/true-alpha1/store/description_en.txt)
- **Spanish Description:** [store/description_es.txt](file:///Users/jon/sandbox/apps/true-alpha1/store/description_es.txt)
- **English What's New:** [store/whats_new_en.txt](file:///Users/jon/sandbox/apps/true-alpha1/store/whats_new_en.txt)
- **Spanish What's New:** [store/whats_new_es.txt](file:///Users/jon/sandbox/apps/true-alpha1/store/whats_new_es.txt)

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

### Edge beta listing texts

For the separate beta entry (version 1.1.0) paste `store/beta_edge/description_en.txt`, `description_es.txt`, `whats_new_en.txt` and `whats_new_es.txt` instead of the public ones; they are under the 4,000-character limit and keep the beta / not-validated wording. The public 1.0.0 listing stays untouched.

### Edge (bike) screen images — only for the Edge beta release

Real Connect IQ simulator captures of the Edge 540 (replayed test data, not a ride), composed to 720 × 720 JPG by `scripts/render_edge_store_assets.py` from the raw captures in `store/edge/`. They show the bike set (power, lap power, lap α1, α1 over the last 3 min). Upload them as Screen Images 6 to 9 only together with the build that contains the bike set; the footnote on each image says it is a simulator capture. They are not real-device photos: replace them with captures from a real Edge once one has been tested.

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
- [ ] Beta status and "not yet validated against ECG or Kubios" stay visible until [docs/REAL_WORLD_VALIDATION.md](file:///Users/jon/sandbox/apps/true-alpha1/docs/REAL_WORLD_VALIDATION.md) has been completed and its outcome table allows stronger wording.
