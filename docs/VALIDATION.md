# Validación de TrueAlpha1 (v0.1.0)

Este documento resume qué se ha comprobado en `TrueAlpha1` v0.1.0, con qué métodos y qué queda pendiente de probar en hardware real (reloj + banda pectoral en carrera). La descripción línea a línea del motor frente a `research/dfa/SPEC.md` está en `docs/METHODS.md` y los estudios numéricos previos en `research/dfa/REPORT.md`.

> **Alcance honesto de la evidencia.** Toda la ejecución de `Alpha1Engine` y del campo de datos hasta la fecha procede de pruebas unitarias y de simulador en Connect IQ SDK 9.3.0 con datos sintéticos y los 18 vectores de `research/dfa/vectors/`. **No** se ha ejecutado todavía en un reloj Garmin físico con una banda pectoral real en carrera, ni se ha contrastado contra ECG o Kubios HRV.

## 1. Resumen: qué está verificado y qué no

| Área | Estado | Evidencia |
|---|---|---|
| Canal de investigación (`dfa_ref.py` / `dfa_f32.py`) | Verificado offline | `python3 research/dfa/tests/test_dfa.py`: 26 comprobaciones en verde (`float64`, `float32`, 18 vectores). |
| Puerto Monkey C (`Alpha1Engine.mc`) | Verificado en simulador | `scripts/run_tests.sh`: 30 pruebas en verde en `fenix7pro`, `fr955`, `fenix6pro` y `fenix8solar47mm`; 18 vectores + serie de 10 min bit a bit con `dfa_f32.py`. |
| Aritmética `float32` y `Math.ln` | Medido en simulador | Sin FMA (`t_float_semantics`); `Math.ln` coincide bit a bit en 720/722 puntos y difiere 1 ulp en 2 puntos próximos a `1.0`. |
| Memoria y cero reservas en ruta caliente | Medido en simulador | Motor: 13 632 bytes; segunda pasada completa sin reservas (`0` bytes de delta); ~36-37 KB en uso (256 KB) / ~45 KB (128 KB). |
| *Watchdog* de `compute()` | Ajustado en simulador | Evaluación repartida en 10 fases (`P0`..`P9`); margen de 4x a 12x en el simulador frente a < 2x con 5 fases. |
| Compilación, estática y empaquetado | Verificado | `tests/verify_project.py --build`: 93 productos en `manifest.xml` (139 compilaciones `.iq`), 0 símbolos de depuración o test en `.prg` *release*. |
| Radios ANT+/BLE en *data field* y reloj real | **Pendiente de prueba real** | Adaptados de `TrueHRV` (probados allí como *watch app*, no como *data field* ni con sensores nativos activos a la vez). |
| *Watchdog* en CPU física, FIT real y Garmin Connect | **Pendiente de prueba real** | La velocidad y el límite del *watchdog* del simulador no representan el hardware del reloj; formato real de `rr_ms[6]` y `-1.0` en Garmin Connect sin comprobar. |

## 2. Validación offline de la especificación (`research/dfa/`)

`python3 research/dfa/tests/test_dfa.py` valida el algoritmo de referencia (`dfa_ref.py`), el puerto independiente en precisión simple (`dfa_f32.py`) y los 18 vectores JSON:
- DFA vectorizado frente a ingenuo: diferencia máxima `3.7e-15`.
- Caso analítico alternante `±1`: `F²(4) = 0.2` y `F²(5) = 0.24` exactos.
- *Smoothness priors* por bandas y LDL' frente a matriz densa: `1.1e-08` y `6.6e-09`.
- `dfa_f32.py` frente a `dfa_ref.py` en 25 ventanas: diferencia máxima `6.7e-04 ≤ 0.005`.
- Autovalidación bit a bit de los 18 vectores (`01_window_not_full` .. `18_steady_not_transitional`).

## 3. Pruebas unitarias en el simulador Connect IQ (`scripts/run_tests.sh`)

Compiladas con `monkeyc -t` (`test.jungle`) y ejecutadas con `monkeydo -t` en Connect IQ 9.3.0 sobre cuatro dispositivos representativos (`fenix7pro`, `fr955`, `fenix6pro` y `fenix8solar47mm`), 30 pruebas por dispositivo (`PASSED (passed=30, failed=0, errors=0)`):

1. **Constantes y tabla de pesos (`t_spec_constants`):** 42 comprobaciones frente a los valores literales y hexadecimales IEEE-754 de `research/dfa/SPEC.md`.
2. **18 vectores (`t_vec_01_*` .. `t_vec_18_*`) vía `runVector` [Harness.mc:48-71]:** comprueba cada veredicto por latido en bruto, cada RR corregido (bit a bit), el % de artefactos, el tamaño de ventana `n`, el motivo de puerta, el marcador `transitional` y todos los `alpha1` calculados. Resultado medido: `maxAlphaDiff = 0.000e+00`, `alphaBitExact = alpha` en los 18 vectores.
3. **Serie continua de 10 minutos (`t_stream_10min`) vía `runStream` [Harness.mc:77-120]:** 1 644 latidos, 61 evaluaciones (30 con valor válido) pasando por `Alpha1Engine.tick()` [Alpha1Engine.mc:424-432] con llegada de latidos entre fases y comprobando el tick exacto de finalización. Resultado medido: 5 927 comprobaciones, 30/30 `alpha1` bit a bit (`maxAlphaDiff = 0.000e+00`).
4. **Semántica `Float` y `Math.ln`:** `t_float_semantics` [Tests.mc:12-29] confirma IEEE binary32 sin multiplicación-suma fusionada (`FMA`) y truncamiento en `toNumber()`. `t_ln_matches_port` [Tests.mc:34-60] contrasta 722 valores entre `1e-6` y `1e7`: 720 coinciden bit a bit con `dfa_f32.py` y 2 puntos muy cercanos a `1.0` (`0x3f7ffffe`, `0x3f800006`) difieren en 1 ulp (diferencia `< 1e-6`, cien veces por debajo de `ALPHA_TOL = 1.0e-4`).
5. **Huecos, robustez y casos límite:** `t_gap_semantics` [Tests.mc:65-94] (vaciado de pendientes como `DROPPED`, marca `GAP`, reinicio en `reset()`), `t_gap_aborts_evaluation` [Tests.mc:99-124] (un hueco aborta una evaluación en curso y una fase suelta no publica nada), `t_degenerate_constant_rr` [Tests.mc:344-359] (serie constante termina en `DEGENERATE` sin valor), `t_fuzz_robustness` [Tests.mc:256-295] (6 000 latidos con valores extremos y huecos, 200 evaluaciones, sin excepciones ni desbordamientos) y `t_fuzz_light_dirty_data` [Tests.mc:300-339] (4 000 latidos, 861 ticks válidos, todos finitos).

## 4. Memoria y cero reservas en ruta caliente

- **Motor (`t_engine_memory` [Tests.mc:178-191]):** `13 632` bytes reservados una sola vez en `initialize()`.
- **Ruta caliente (`t_no_allocation_in_hot_path` [Tests.mc:130-173]):** tras un primer paso de calentamiento, alimentar 1 004 latidos, 200 `tick()` y 40 evaluaciones completas produce una variación de memoria usada de `0` bytes en los cuatro dispositivos.
- **Aplicación completa (simulador):** el campo en ejecución mantiene libre constante el *heap* (~36–37 KB en uso en dispositivos de 256 KB; ~45 KB en `fenix6pro` de 128 KB).

## 5. Watchdog y reparto en 10 fases

`research/dfa/SPEC.md` (sección 8) propone repartir cada evaluación en 5 fases (`P0..P4`) cada 5 s. En la ejecución normal del simulador (donde sí actúa el *watchdog*, a diferencia de `monkeydo -t`), esa fase más pesada (`P4`, cinco escalas en la ventana máxima) disparaba el *watchdog* al ejecutarse 2 veces en una misma llamada, y `P2`/`P3` lo disparaban a la tercera repetición: un margen inferior a `2x` que no es prudente asumir en un reloj físico cuyo límite exacto se desconoce. Además, alimentar ~90 latidos en una única llamada también disparaba el *watchdog*, por lo que `ReplaySource` limita la precarga por llamada (`PREROLL_PER_CALL = 24`).

Para garantizar holgura suficiente sin cambiar la aritmética, la evaluación en `Alpha1Engine.mc` se dividió en **10 fases** (`Limits.ENGINE_PERIOD = 10`, una por `compute()`, refresco cada 10 s):
- `P0`: instantánea de ventana, marcador transitorio, puerta y centrado (`startEvaluation`).
- `P1`: factorización LDL' y sustitución hacia delante (`factorize`, `forwardSolve`).
- `P2`: sustitución hacia atrás y perfil (`backwardSolve`, `profile`).
- `P3`..`P9`: las 13 escalas (4..16), de dos en dos (`scales`, `P9` con la escala 16 y el cálculo final).

Con la misma sonda de repeticiones en el simulador, cada fase soporta ahora entre **4x y 12x** su trabajo antes de disparar el *watchdog*. En `t_phase_timing_worst_case` [Tests.mc:197-250] (vector 13 a 238 lpm, `window = 475` latidos, 30 repeticiones en simulador): `P0..P9` tardan entre `0.9` y `2.6` ms de media (máximo `3` ms en simulador), y el peor `addBeat()` `1` ms.

## 6. Comprobaciones estáticas y empaquetado *release*

`python3 tests/verify_project.py --build` comprueba:
- `manifest.xml` (`datafield`, `minApiLevel="3.2.0"`, 93 productos sincronizados con `scripts/gen_products.py --check`, permisos `Ant`, `BluetoothLowEnergy`, `FitContributor`).
- Consistencia de cadenas EN/ES, 10 propiedades y ajustes, y los 11 campos FIT (`0..10`, incluidos `lap_alpha1_avg` y `lap_alpha1_end`) con centinela `Limits.FIT_NONE = -1.0f`.
- Invariantes de código: contenedores fijos dimensionados por `Limits`, sin APIs prohibidas (`Toybox.Sensor`, `Toybox.Timer`, `Array.add`), `Toybox.Attention` protegido con `Attention has :vibrate`, `compute()`/`onUpdate()`/`onTimerLap()`/`onTimerStop()` protegidos, sin reservas, cadenas ni recursión en las 44 funciones de `Alpha1Engine`.
- Exclusión de `ReplaySource` (`(:debug)`) y de `tests-mc/` en la compilación *release*: el `.prg` compilado con `-r` no contiene ninguno de los símbolos de depuración o test, y `scripts/build.sh --export` genera `bin/TrueAlpha1.iq` para los 93 productos (139 compilaciones de dispositivo).

## 7. Lista de verificación pendiente en reloj real

1. **Coexistencia ANT+:** comprobar si el *data field* abre un canal ANT+ libre mientras el reloj mantiene emparejada de forma nativa la misma banda pectoral.
2. **Rendimiento y *watchdog* en CPU real:** confirmar cero saltos o errores en carrera real (y valorar si en v0.1.x se puede bajar `ENGINE_PERIOD` de 10 s a 5 s).
3. **Ciclo de `compute()` en segundo plano:** verificar si el firmware sigue llamando a `compute()` cuando el corredor cambia a otra pantalla de datos.
4. **Salida FIT en hardware y Garmin Connect:** inspeccionar el `.fit` de una carrera real (tamaño con `rr_ms[6]`/`rr_flag[6]`, cierre exacto en `Alpha1Field.onTimerStop()` [Alpha1Field.mc:156-161], parciales en `Alpha1Field.onTimerLap()` [Alpha1Field.mc:141-154], y representación del centinela `-1.0` en la gráfica de Garmin Connect).
