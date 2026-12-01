# TrueAlpha1 — Garmin Connect IQ Store Listing (EN / ES)

Ready-to-paste copy for the Garmin Connect IQ Developer Portal, designed to explain clearly why **TrueAlpha1** sets a higher technical and practical bar than any existing Connect IQ DFA α1 data field.

---

## 1. English Listing (Primary Store Page)

### App Name
`TrueAlpha1 — Live DFA α1 & Thresholds`

### Short Description / Subtitle (≤ 120 chars)
`Research-grade live DFA α1 for running: Smoothness Priors, clean Lap α1, trend arrow, haptic VT1/VT2 alerts & raw RR FIT.`

### Full Store Description (Copy-Paste)

**TrueAlpha1** brings laboratory-grade **DFA α1** (Detrended Fluctuation Analysis short-term fractal scaling exponent, scales 4–16 over a 120 s window) directly to your Garmin watch while running — with strict artifact discipline, zero-contamination lap metrics, transition-safe threshold alerts, and full raw-RR audit logging in the FIT file.

#### Why TrueAlpha1 Is Different (and Better)

1. **Full Smoothness Priors Detrending (`λ = 500`) on Your Watch**
   Instead of cutting corners with simple linear detrending, TrueAlpha1 runs an exact banded LDL' Smoothness Priors solver (`λ = 500`, matching Kubios-style preprocessing) split cleanly across 10 lightweight phases so it never trips the watch's `compute()` watchdog — even on 128 KB watches. Verified bit-exact against an independent IEEE `float32` reference across 18 test vectors and a 10-minute stream.

2. **Causal Sum-Matching Artifact Correction + Strict Quality Gate (`< 3%`)**
   Most live α1 fields either pass noisy beats through (causing sudden drops to ~0.4) or interpolate blindly across signal dropouts. TrueAlpha1's causal median/MAD classifier reconstructs missed beats, extra beats, and ectopic pairs while preserving the exact time axis. If corrected beats reach **3 %**, a burst exceeds 9 beats, or a signal gap (`> 3 s`) occurs, TrueAlpha1 **refuses to show a fake number** — it displays `--` with the exact cause (`Warm-up`, `Gap`, `No signal`, `Artifacts`, `Low HR`, `Flat RR`).

3. **Sharp HR-Transition Marker (`~`)**
   A sudden sprint, hill surge, or interval jump artificially inflates DFA α1 for ~2 minutes. TrueAlpha1 detects rapid heart-rate shifts inside the rolling window and marks the zone with `~` (and logs `transitional = 1` in FIT) so you never mistake a transient spike for easy aerobic Zone 2.

4. **Uncontaminated Lap α1 (`lap_alpha1_avg` & `lap_alpha1_end`) — Built for Step Tests & Intervals**
   A naive lap average mixes the first 120 seconds of a new lap with heartbeats from the previous lap! TrueAlpha1 automatically **discards the first 120 s of every lap** before computing `lap_alpha1_avg`, and separately logs **`lap_alpha1_end`** (the mean of the last ~60 s of non-transitional evaluations). Ideal for 4–6 minute incremental VT1/VT2 step tests and threshold blocks.

5. **Live Trend Arrow (`↑` `→` `↓`) + Smart Vibration Alerts**
   See whether your α1 is rising, steady, or drifting down across the last ~40 s before you cross VT1. Enable optional **vibration alerts** (*Off / Below VT1 / Below VT1 and VT2*): alerts fire only after **3 consecutive non-transitional evaluations** (~30 s) with hysteresis and a 60 s cooldown — no buzzing spam on short hills.

6. **Dual-Radio Auto Arbitration (ANT+ & BLE)**
   Reads raw RR intervals directly from your chest strap over **ANT+** (with Page 4 missed-beat recovery) or **BLE** (Heart Rate Service with automatic GATT recovery/rescan). Set *Sensor* to `Auto` and whichever delivers RR first locks automatically.

7. **Complete Beat-by-Beat FIT Audit Trail**
   Records 11 developer fields in your `.fit` file: per-second `alpha1`, `artifact_pct`, `transitional`, raw `rr_ms[6]` + per-beat `rr_flag[6]` verdicts (`OK`, `MISSED`, `EXTRA`, `ECTOPIC`, `OUTLIER`, `DROPPED`, `GAP`), session summary (`alpha1_avg`, `time_below_vt1_s`, `time_below_vt2_s`, `valid_pct`), and clean lap metrics (`lap_alpha1_avg`, `lap_alpha1_end`). Invalid seconds write `-1.0` so stale readings never repeat.

8. **Self-Sufficient 3-Tier Layout (93 Watches Supported)**
   Adapts automatically to any field slot (round or rectangular, dark or light theme):
   - **Small:** Coloured α1 + zone (`AER` / `TRN` / `ANA` + `~` + trend arrow) or status reason.
   - **Medium:** α1 + Heart Rate + Pace / Speed / **Lap Avg Pace**.
   - **Large:** Everything above + Artifact %, live Lap α1 (or Strap Battery on connect / ≤ 20 %), and a **10-minute α1 sparkline** with VT1 & VT2 reference lines.

#### TrueAlpha1 vs Typical Connect IQ DFA α1 Fields

| Capability | Typical Connect IQ α1 Fields | TrueAlpha1 |
|---|---|---|
| Detrending on watch | Linear or simplified | **Full Smoothness Priors (`λ = 500`, LDL')** |
| Signal gap handling | Often bridges or lags silently | **Never bridges gaps; instant invalidation (`Gap`)** |
| Artifact transparency | Basic % or none | **Causal sum-matching + `< 3%` gate + `rr_flag[6]` in FIT** |
| HR surge bias warning | None | **Live `~` marker + FIT `transitional` flag** |
| Lap α1 in step tests | Contaminated by previous lap's 120 s | **Discards `t_lap < 120 s` + steady-state `lap_alpha1_end`** |
| Threshold guidance | Static colour/number | **Trend arrow (`↑`/`→`/`↓`) + hysteresis vibration alerts** |
| Raw RR in FIT | Usually omitted | **Optional `rr_ms[6]` + `rr_flag[6]` per second** |
| Verification | Closed / undocumented | **30 simulator unit tests, bit-exact `float32` port, public docs** |

#### Requirements & Honest Notes
* **Requires a chest strap that transmits RR intervals** (e.g., Polar H10 / H9, Garmin HRM-Pro). Optical wrist HR cannot be used for DFA α1.
* **BLE tip:** Most straps allow one BLE connection at a time. If your watch already pairs the strap over BLE, forget/disable the watch's BLE sensor pairing or use ANT+. *(ANT+ coexistence while the watch runs its own native HRM channel is pending real-device verification across watch firmwares.)*
* **Warm-up:** Allow ~2 minutes of running for the initial 120 s window to fill.
* **Running scope:** Tuned and validated for running heart rates (100–195 bpm); below ~100 bpm (resting/walking with high respiratory sinus arrhythmia) the gate may show `--`.
* **FIT compatibility:** Uses TrueAlpha1's own documented developer field names and `-1.0` sentinel for invalid seconds (read fields by name when reprocessing; Strava strips Connect IQ developer fields).

---

## 2. Descripción en Español (Ficha Connect IQ Store)

### Nombre
`TrueAlpha1 — DFA α1 y Umbrales en Vivo`

### Descripción corta (≤ 120 caracteres)
`DFA α1 de rigor en carrera: Smoothness Priors, α1 de vuelta limpio, tendencia, alertas hápticas VT1/VT2 y RR crudos en FIT.`

### Descripción completa (Copiar y pegar)

**TrueAlpha1** lleva el cálculo riguroso de **DFA α1** (exponente fractal a corto plazo en escalas 4–16 sobre ventana de 120 s) directamente a tu reloj Garmin mientras corres: con corrección causal de artefactos, métricas de vuelta sin contaminación de la vuelta anterior, alertas por vibración inmunes a cambios bruscos de pulso y auditoría latido a latido en el archivo `.fit`.

#### Por qué TrueAlpha1 supera a los campos DFA α1 existentes

1. ***Smoothness Priors* real (`λ = 500`) en el reloj**
   En lugar de atajos lineales, ejecuta una factorización LDL' en banda de *Smoothness Priors* (`λ = 500`), repartida en 10 fases ligeras para no disparar el *watchdog* del reloj ni siquiera en modelos de 128 KB. Verificado bit a bit frente a una referencia `float32` independiente en 18 vectores y una serie de 10 minutos.

2. **Corrector causal por reconstrucción de sumas + puerta estricta (`< 3 %`)**
   Reconstruye latidos omitidos, extra y pares ectópicos respetando exactamente el eje temporal. Si los artefactos alcanzan el **3 %**, hay una ráfaga > 9 latidos o un corte de señal (`> 3 s`), **nunca inventa ni interpola un número**: muestra `--` y el motivo exacto (`Calentando`, `Corte`, `Sin señal`, `Artefactos`, `FC baja`, `RR plano`).

3. **Aviso de transición brusca de FC (`~`)**
   Un *sprint*, una cuesta fuerte o el inicio de una serie inflan artificialmente el α1 durante ~2 minutos. TrueAlpha1 detecta saltos bruscos de pulso en la ventana y añade `~` junto a la zona (y `transitional = 1` en el FIT) para que no confundas ese pico con Zona 2 real.

4. **α1 por vuelta sin contaminación (`lap_alpha1_avg` y `lap_alpha1_end`)**
   Una media ingenua mezcla los primeros 120 s de cada vuelta con latidos de la vuelta anterior. TrueAlpha1 **descarta automáticamente los primeros 120 s de cada *lap*** y además calcula **`lap_alpha1_end`** (media de los últimos ~60 s estables no transitorios): perfecto para tests escalonados de 4–6 min y bloques a umbral.

5. **Flecha de tendencia (`↑` `→` `↓`) + alertas hápticas con histéresis**
   Anticipa si tu α1 sube, se mantiene o cae antes de pasarte de VT1. Activa alertas opcionales por vibración (*Desactivadas / Bajo VT1 / Bajo VT1 y VT2*): solo vibran tras **3 evaluaciones consecutivas no transitorias** (~30 s), con histéresis y pausa mínima de 60 s.

6. **Doble radio automática (ANT+ y BLE)**
   Se conecta directamente a la banda pectoral por **ANT+** (recuperando latidos perdidos vía Page 4) o **BLE** (con reconexión automática ante fallos GATT). En modo `Auto`, la primera radio que entrega un intervalo RR gana y apaga la otra.

7. **Auditoría completa latido a latido en el FIT**
   Graba 11 campos de desarrollador: `alpha1`, `artifact_pct`, `transitional`, los RR crudos `rr_ms[6]` y el veredicto de cada latido `rr_flag[6]` por segundo (`-1.0` cuando no es válido para no repetir valores caducados), resumen de sesión y métricas limpias de cada vuelta (`lap_alpha1_avg`, `lap_alpha1_end`).

8. **Diseño adaptativo en 3 tamaños para 93 relojes**
   - **Pequeño:** α1 en grande con color + zona (`AER`/`TRN`/`ANA`, `~` y flecha de tendencia) o motivo.
   - **Medio:** α1 + Pulso + Ritmo / Velocidad / **Ritmo medio vuelta**.
   - **Grande:** todo lo anterior + % artefactos, **α1 de vuelta** (o batería al conectar / ≤ 20 %) y **gráfica de 10 minutos** con líneas VT1 y VT2.

#### Requisitos y notas honestas
* **Requiere banda pectoral con intervalos RR** (p. ej. Polar H10/H9, Garmin HRM-Pro). El sensor óptico de muñeca no sirve para DFA α1.
* **Consejo BLE:** casi todas las bandas admiten una única conexión BLE. Si el reloj ya tiene la banda emparejada por BLE, olvida/desactiva ese emparejamiento BLE en el reloj o usa ANT+. *(La coexistencia ANT+ con el canal nativo del reloj está pendiente de verificación en hardware real.)*
* **Rango de uso:** validado en simulador para carrera (100–195 lpm); por debajo de ~100 lpm puede mostrar `--`.
