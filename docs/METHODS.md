# Métodos: el motor DFA alpha1 de TrueAlpha1

Este documento describe lo que hace `source/Alpha1Engine.mc` tal como está implementado en la versión 0.1.0 (beta personal, sin publicar) y cómo se corresponde con la especificación mecánica `research/dfa/SPEC.md`. El motivo de cada constante y las cifras de rendimiento del algoritmo están en `research/dfa/REPORT.md`, que no se repite aquí. Lo que se afirma aquí sobre el código lleva una etiqueta `` `nombre` [Archivo.mc:líneas] `` con la línea donde está; `tests/verify_project.py` comprueba que cada etiqueta apunta a una línea que contiene ese nombre.

> **Alcance de la evidencia.** La corrección del puerto se ha comprobado frente a un puerto independiente en `float32` (`research/dfa/dfa_f32.py`) con 18 vectores y una serie sintética de 10 minutos, en el simulador de Connect IQ (`docs/VALIDATION.md`). Ni el algoritmo ni el puerto se han probado con una banda real, ni en un reloj, ni contra una referencia fisiológica (ECG, Kubios). El simulador no es el reloj: no impone el *watchdog* ni la velocidad de la CPU.

## 1. Entrada y llamadas

| Llamada | Quién la hace | Qué hace |
|---|---|---|
| `addBeat(rrMs)` [Alpha1Engine.mc:196-204] | `Alpha1Field.drainBeats()` [Alpha1Field.mc:242-263], como mucho 6 por `compute()` | añade un RR (ms, `Float`) a la lista de pendientes y, cuando hay `LOOK + 1 = 6`, da veredicto al más antiguo |
| `addGap()` [Alpha1Engine.mc:208-216] | `Alpha1Field.gap()` [Alpha1Field.mc:265-270]: cola llena, marca de hueco de un receptor o más de `GAP_MS = 3000` ms sin latidos | SPEC 4.6: los pendientes pasan a `DROPPED`, la ventana se vacía, una evaluación en curso se descarta |
| `tick()` [Alpha1Engine.mc:424-432] | `Alpha1Field.engineTick()` [Alpha1Field.mc:598-606], una vez por `compute()` | ejecuta **una** fase: P0 si toca, si no la siguiente de una evaluación en curso |
| `reset()` [Alpha1Engine.mc:179-191] | `Alpha1Field.onTimerReset()` | actividad nueva: todo a cero, contador de latidos incluido |

El RR llega ya como `(ticks * 1000.0f) / 1024.0f` desde los receptores ANT+ y BLE (`AntHrmReceiver.mc`, `BleHrmReceiver.mc`), exacto en `Float`. Los RR nulos o negativos nunca llegan al motor: la cola los usa como marca de hueco.

## 2. Estado y memoria

Todo se reserva en el constructor (`initialize()` [Alpha1Engine.mc:158-176]) con tamaños de `source/Limits.mc`: anillo de 480 latidos corregidos (`Array<Float>` y `ByteArray` de marcas), cuatro `Array<Float>` de 480 para la ventana (`_x`), la factorización (`_d`, `_l1`) y la solución directa (`_u`), la referencia de 11 latidos, 6 pendientes y una cola de 24 pares (RR en bruto, veredicto) para los campos FIT. Ningún método reserva memoria después: lo comprueba una prueba que mide la memoria usada antes y después de volver a pasar los latidos y las evaluaciones (`t_no_allocation_in_hot_path`, diferencia 0 bytes) y una comprobación estática de `tests/verify_project.py` (sin `new`, literales de `Array`/`Dictionary`, `String` ni recursión en las funciones del motor).

El motor completo ocupa 13 632 bytes de *heap* en el simulador (`t_engine_memory`: 5 bytes por elemento de `Array`, 1 por elemento de `ByteArray`, más cabeceras). La SPEC (sección 9) preveía 10,2 KB de datos IEEE; la diferencia es la sobrecarga de los `Array` de Monkey C, que la SPEC no había medido.

## 3. Corrector causal (SPEC 4)

| SPEC | Código |
|---|---|
| 4.1 mediana por inserción | `medianOf()` [Alpha1Engine.mc:243-260]: ordena `src[0..cnt-1]` (o `abs(src[i] - m)` con `dev`) en `_sort` con comparación `>` estricta |
| 4.2 tolerancia | en `classify()` [Alpha1Engine.mc:269-338]: `tb = (MAD_K * mad) / m` y `clampTol()` [Alpha1Engine.mc:263-266]; con `_refN < K` ambas tolerancias son `TAU_SEED`, sin suelo |
| 4.4 siembra (`_refN < SEED_N`) | primer bloque de `classify()` |
| 4.4 latido normal y vía de tendencia | `lo`, `hi`, `TAU_PREV`, `TAU_WIDE` en `classify()`; el RR debe estar además en `RR_MIN..RR_MAX` |
| 4.4 reconstrucción por sumas | bucle `for (var j ...)` de `classify()`: `k = ((acc / m) + 0.5f).toNumber()`, `v = acc / k.toFloat()`, aceptación si `v` cae en `mlo..mhi` |
| 4.5 `accept` / `outlier` | `accept()` [Alpha1Engine.mc:341-349], `outlier()` [Alpha1Engine.mc:351-361]; el reinicio de la referencia con `RESEED_N = 6` atípicos seguidos está en `outlier()` |
| anillo y tiempo cubierto | `appendOut()` [Alpha1Engine.mc:387-405]: `full` pasa a `true` cuando la suma de los RR corregidos alcanza `W_MS` |
| veredicto de cada latido en bruto | `consume()` [Alpha1Engine.mc:364-374] lo mete en la cola de salida (`clsPush()` [Alpha1Engine.mc:409-419]) |

Cada llamada a `addBeat()` hace como mucho un `classify()`: la lista de pendientes tiene como máximo `LOOK + 1` elementos y cada veredicto consume al menos uno. Por eso el trabajo por latido está acotado.

Diferencias de forma con la SPEC que no cambian ningún valor (todas comprobadas por los vectores):

- `tol(m, floor)` se evalúa dos veces en la SPEC (`TAU_MIN` y `TAU_MATCH_MIN`) con el mismo MAD; el código calcula el MAD una vez y aplica los dos suelos. `tm` solo se calcula si se llega a la reconstrucción por sumas.
- `abs(a - b)` es `(a - b).abs()`, la resta se redondea primero a `Float`, como pide la SPEC.

## 4. Ventana, puerta y marcador de transición (SPEC 5 y 5.1)

`startEvaluation()` [Alpha1Engine.mc:446-558] es la fase P0:

1. Recorre el anillo del más nuevo al más viejo sumando RR mientras la suma no supere `W_MS` (`n` latidos). No usa el operador `%` con números que puedan ser negativos (en Monkey C el resto lleva el signo del dividendo, a diferencia de Python): los índices se envuelven con comparaciones.
2. Copia la ventana, del más viejo al más nuevo, en `_x` y calcula en el mismo recorrido el número de latidos corregidos, la racha más larga y el marcador de transición: bloques de 10 s (`TRANS_BLOCK_MS`), el último parcial si dura 5 s o más, y `transitional = (hi - lo) >= TRANS_REL * mean`.
3. Aplica la puerta en el orden de la SPEC: ventana no llena (`WARMUP`), `n < N_MIN` (`FEW_BEATS`), `artPct >= ART_MAX_PCT` (`ARTIFACTS`), racha `> RUN_MAX` (`BURST`). Si falla alguna, la evaluación termina ahí y se publica con `publish()` [Alpha1Engine.mc:585-595].
4. Si pasa, centra la ventana (E1) y deja la evaluación lista para la fase P1.

El marcador `transitional` se calcula siempre y no afecta a `show`, `reason` ni `alpha1`.

## 5. Evaluación DFA (SPEC 6)

| Paso | Código | Fase |
|---|---|---|
| E1 centrado | final de `startEvaluation()` | P0 |
| E2 *smoothness priors*, factorización | `factorize()` [Alpha1Engine.mc:603-632]: LDL' de la matriz pentadiagonal `I + MU * D2'D2` (`A_END`, `A_NEAR`, `A_MID`, `B_END`, `B_MID`) | P1 |
| E2, sustitución hacia delante | `forwardSolve()` [Alpha1Engine.mc:634-655] | P1 |
| E2, sustitución hacia atrás y `x - t` | `backwardSolve()` [Alpha1Engine.mc:657-674] | P2 |
| E3 perfil | `profile()` [Alpha1Engine.mc:677-690] | P2 |
| E4 fluctuación por escala | `scales()` [Alpha1Engine.mc:695-738]: cajas no solapadas, residuo lineal de forma cerrada, `accAlpha += W[n] * ln(F²)` | P3 a P9, dos escalas por fase (4-5, 6-7, …, 14-15, 16) |
| E5 | `0.5f * _acc` en `stepEvaluation()` [Alpha1Engine.mc:561-583] | P9 |

Reescrituras que dan los mismos bits (comprobado con los 18 vectores y la serie de 10 minutos, que coinciden en todos los alpha1 calculados):

- En `factorize()`, `forwardSolve()` y `backwardSolve()` las variables de arrastre (`dm1`, `dm2`, `qm1`, `qm2`, `lm1`, `um1`, `um2`, `t1`, `t2`) empiezan en `0.0f`. Así las dos primeras filas no necesitan los `if (i >= 1)` de la SPEC: `x - (0 * y)` es `x` exactamente. `MU / d[i]` se calcula una vez por fila y se reutiliza.
- La resta final `x - t` va dentro del bucle hacia atrás, porque `t[i]` solo se lee dos filas después y se guarda en `t1` y `t2`; la SPEC la hace en un bucle aparte con `u` reescrito.
- En `scales()`, `xc = j.toFloat() - HALF[n_s]` se calcula acumulando `+ 1.0f` desde `-half`: todos los valores son múltiplos de 0,5 y exactos. `SXX` y `HALF` se calculan con las fórmulas `(sc * (sc * sc - 1)).toFloat() / 12.0f` y `(sc - 1).toFloat() * 0.5f`, exactas para `sc = 4..16` (la tabla de la SPEC y estas fórmulas coinciden, lo comprueba `verify_project.py`). La tabla `W` está en `W` [Alpha1Engine.mc:89] con nueve cifras significativas, que redondean exactamente a los hexadecimales de la SPEC.

## 6. Reparto en fases (SPEC 8, con una desviación)

La SPEC reparte la evaluación en 5 fases (P0 a P4) y la repite cada 5 s. En el simulador la fase más pesada de ese reparto (P4, cinco escalas con la ventana más grande) deja un margen menor que 2 frente al *watchdog*: ejecutada dos veces en una misma llamada lo dispara; P2 y P3 lo disparan a la tercera repetición (`docs/VALIDATION.md`, sección 5). Como el límite de un reloj real es desconocido, la evaluación se ha dividido en **10 fases**, una por llamada, con el mismo cálculo: P0 instantánea, puerta y centrado; P1 factorización LDL' y sustitución hacia delante; P2 sustitución hacia atrás y perfil; P3 a P9 las 13 escalas, de dos en dos. Con la misma sonda, cada fase necesita ahora entre 4 y 12 veces su trabajo para disparar el *watchdog* del simulador. El precio es que alpha1 se refresca cada 10 s en lugar de cada 5 s (`Limits.ENGINE_PERIOD`).

`tick()` [Alpha1Engine.mc:424-432] avanza un contador módulo `ENGINE_PERIOD = 10`. Con el contador en 0 ejecuta `startEvaluation()`; en las demás llamadas, si hay una evaluación en curso (`_phase != 0`), ejecuta `stepEvaluation()` [Alpha1Engine.mc:561-583], que hace una fase. `compute()` ejecuta fases del motor solo a través de `engineTick()`. Una evaluación que no pasa la puerta termina en P0; una que sí la pasa publica su resultado al final de P9, nueve llamadas después. Mientras tanto siguen llegando latidos: solo tocan el anillo y la lista de pendientes, nunca `_x`, `_d`, `_l1` ni `_u`, así que el valor publicado es el de la ventana de P0 (la serie de 10 minutos lo comprueba con latidos que llegan entre fases y comprueba también el tick exacto en que cada resultado pasa a ser visible).

Todo el estado de la evaluación en curso está en miembros (`_phase`, `_en`, `_eArt`, `_eTrans`, `_scale`, `_acc`): `scales()` reanuda en `_scale` y cada fase de escalas avanza `SCALES_PER_PHASE`. Si la evaluación queda degenerada (`F²(n) <= MS_MIN` en alguna escala) se publica `DEGENERATE` y se abandona. Un hueco (`addGap()`) pone `_phase = 0` y publica «sin valor, `WARMUP`», así que el resultado de una evaluación interrumpida nunca llega a la pantalla.

Lo que se muestra es siempre la última evaluación completada (`publish()`): `isValid()`, `getAlpha1()`, `getReason()`, `getArtifactPct()`, `getWindowBeats()`, `isTransitional()`.

## 7. Aritmética `float32` en Monkey C

Medido en el simulador 9.3.0 (`tests-mc/source/Tests.mc`, `t_float_semantics` y `t_ln_matches_port`):

- `Float` es binario32 y las operaciones se redondean una a una. Una prueba con `(1 + 2^-12)² - (1 + 2^-11)` da 0 y no `2^-24`: el compilador no fusiona multiplicación y suma (con `-O3p` tampoco).
- Los literales (`0.15f`, `0.04f`, `1.0e-6f`, la tabla `W`, …) dan los patrones de bits de la SPEC: el test `t_spec_constants` compara cada constante del motor con el texto de `SPEC.md`.
- `Math.ln` devuelve `Float` para un argumento `Float` o `Number` (y `Double` solo para un `Double`). En 722 puntos, entre `1e-6` y `1e7`, coincide bit a bit con el logaritmo correctamente redondeado a `float32` que usa `dfa_f32.py` en 720; en los dos restantes, ambos a menos de `1e-6` de 1 (donde `ln` vale unos `1e-7`), difiere un ulp. Los `F²` reales están lejos de ese entorno y los 18 vectores y los 59 alpha1 de la serie de 10 minutos coinciden bit a bit.
- `Float.toNumber()` trunca hacia cero, como pide la SPEC para argumentos positivos.

En un reloj real la rutina de `Math.ln` puede ser otra: la tolerancia de la SPEC (`1e-4`, 100 veces más que el efecto de un ulp) cubre ese caso, pero no se ha medido.

## 8. Integración con la aplicación

- **Pantalla.** `Alpha1Field.refresh()` [Alpha1Field.mc:414-453] muestra el valor solo si `isValid()` y la señal no está parada; si no, `--` y el motivo (`statusText()` [Alpha1Field.mc:456-476]): `Warm-up` (ventana no llena), `Gap` (ventana que se rellena después de un hueco), `Low HR` (`FEW_BEATS`), `Artifacts` (`ARTIFACTS` y `BURST`), `Flat RR` (`DEGENERATE`), `No signal` (sin latidos desde hace más de 3 s). Un valor válido con `transitional` lleva `~` detrás de la zona (`zoneText()` [Layouts.mc:171-178]) y una flecha vectorial de tendencia (`drawTrend()` [Layouts.mc:217-236]); el valor se sigue mostrando. El asterisco provisional del 5 % de artefactos se ha quitado: con la puerta, un valor mostrado ya tiene menos del 3 %.
- **FIT.** `Alpha1Field.writeFit()` [Alpha1Field.mc:513-542] llama a `FitFields.writeRecord()` [FitFields.mc:135-160] cada segundo, con `Limits.FIT_NONE = -1.0` cuando no hay `alpha1` o ventana, y el campo `transitional` (UINT8). `rr_ms` y `rr_flag` llevan los latidos cuyo veredicto quedó fijado ese segundo (cola del motor); `stageVerdicts()` [Alpha1Field.mc:274-280] los pasa a los arrays de 6 posiciones. Al completar cada evaluación con `t_lap >= 120 s` se actualizan `lap_alpha1_avg` y `lap_alpha1_end` (`FitFields.writeLap()` [FitFields.mc:181-194]). Detalle en `docs/FIT_FIELDS.md`.
- **Repetición en depuración.** `ReplaySource` (solo compilado en las versiones de depuración) genera un RR sintético con ruido AR(1) y artefactos y, en los escenarios con precarga, mete 130 s de latidos directamente en el motor al empezar para no esperar dos minutos. No es un modelo fisiológico: solo sirve para ver los estados de la pantalla.

## 9. Desviaciones respecto a la SPEC y límites

1. `addBeat(rrMs)` no recibe ya la marca de tiempo del latido que tenía el motor provisional: el motor no la necesita (la ventana se mide en ms de RR corregido). Se ha eliminado el «reloj de latidos» de `Alpha1Field`.
2. `GAP_S = 3 s` de la SPEC es `Limits.GAP_MS` (3000); el campo del esqueleto usaba 5 s. La evaluación se reparte en 10 fases cada 10 s, no en 5 cada 5 s (sección 6).
3. Un hueco invalida la pantalla de inmediato (`showNothing()` [Alpha1Engine.mc:232-239]), no al terminar la siguiente evaluación.
4. Los veredictos en bruto se entregan con retraso de `LOOK` latidos (la SPEC lo implica) y los hasta cinco latidos pendientes al terminar la actividad no se escriben en el FIT.
5. Rango de uso: lo evaluado es FC de carrera de 100 a 195 lpm. Por debajo de unos 100 lpm el detector corrige de más y el campo puede quedarse en `--`. Los ectópicos con prematuridad del 10-15 % no se detectan. Un cambio brusco de FC infla alpha1 durante unos dos minutos: se marca con `~`, no se corrige. Detalle y cifras: `research/dfa/REPORT.md`.
6. Cada ventana nueva exige 120 s de RR corregido: tras un hueco el campo muestra `--` (`Gap`) hasta dos minutos.
