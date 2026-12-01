# Campos FIT de desarrollador

TrueAlpha1 escribe once campos de desarrollador (FitContributor) en el FIT de
la actividad. Los ids y los nombres están definidos en
`source/FitFields.mc` y deben coincidir con
`resources/fitcontributions/fitcontributions.xml` (lo comprueba
`tests/verify_project.py`).

Los ids (0 a 10, únicos) y los nombres **no están pensados para ser compatibles con
Intervals.icu** ni con ninguna otra plataforma: no hay un acuerdo publicado
sobre ellos y esta versión no se ha probado con ninguna. Quien quiera
reprocesar una actividad debe leer los campos de desarrollador por nombre
(`field_name` en el mensaje `field_description`).

## RECORD (una vez por segundo mientras corre el cronómetro de la actividad)

| id | nombre         | tipo        | unidad | contenido |
|----|----------------|-------------|--------|-----------|
| 0  | `alpha1`       | FLOAT       | -      | DFA alfa1 de la ventana de 120 s. **`-1.0` cuando no es válido** (calentamiento, huecos, demasiados artefactos…); no hay segundos sin escribir. |
| 1  | `artifact_pct` | FLOAT       | %      | Porcentaje de latidos de la última ventana evaluada que el motor corrigió. `-1.0` mientras la ventana está vacía (inicio, tras un hueco). |
| 2  | `rr_ms`        | UINT16[6]   | ms     | RR en bruto (tal como llegaron de la banda) de los latidos cuyo veredicto quedó fijado ese segundo. Hueco libre = 0. |
| 3  | `rr_flag`      | UINT8[6]    | -      | Veredicto del motor para cada latido de `rr_ms`: 0 normal, 1 omitido (`MISSED`: el intervalo se reparte en k ≥ 2 latidos), 2 extra (`EXTRA`: varios intervalos fusionados), 3 ectópico (`ECTOPIC`), 4 atípico (`OUTLIER`, sustituido por la mediana), 5 descartado (`DROPPED`: estaba pendiente cuando llegó un hueco), 6 corte de señal (marca, no es un latido; `rr_ms` = 0). |
| 8  | `transitional` | UINT8       | -      | 1 si el `alpha1` de ese segundo es válido **y** hay un cambio brusco de FC dentro de la ventana (el valor puede estar inflado, `SPEC.md` 5.1); 0 en cualquier otro caso. |

El veredicto de un latido necesita los cinco latidos siguientes (`LOOK = 5`),
así que `rr_ms`/`rr_flag` llevan los latidos cuyo veredicto se fijó ese
segundo, unos 2 s después de recibirlos, en el orden en que llegaron. Al
terminar la actividad hasta cinco latidos quedan sin veredicto (el motor no
vacía los pendientes) y no se escriben. Los códigos 0 a 5 son los de
`research/dfa/SPEC.md` (sección 2); el 6 es del campo.

**Por qué `-1.0` y no omitir el campo.** `setData` se llama cada segundo para
`alpha1` y `artifact_pct`. Si el firmware repitiera el último valor de un campo
que nadie actualiza, un `alpha1` obsoleto pasaría por uno actual. `-1.0` nunca
es un alfa1 posible de mostrar (la pantalla ignora los valores no válidos): al
reprocesar una actividad hay que descartar los registros con `alpha1 < 0`.
`tests/verify_project.py` comprueba que el código escribe el centinela y no
omite el campo.

`rr_ms` y `rr_flag` se pueden desactivar en los ajustes (`writeFitRr`); los
campos no se crean entonces y el reloj escribe menos datos.

## SESSION (una vez al final de la sesión; el valor se refresca cada 5 s)

| id | nombre             | tipo   | unidad | contenido |
|----|--------------------|--------|--------|-----------|
| 4  | `alpha1_avg`       | FLOAT  | -      | Media de los alfa1 válidos (segundos con el cronómetro en marcha). |
| 5  | `time_below_vt1_s` | UINT32 | s      | Segundos válidos con alfa1 por debajo de VT1 (por defecto 0,75). |
| 6  | `time_below_vt2_s` | UINT32 | s      | Segundos válidos con alfa1 por debajo de VT2 (por defecto 0,50). |
| 7  | `valid_pct`        | FLOAT  | %      | Segundos con alfa1 válido sobre los segundos con el cronómetro en marcha. |

## LAP (una vez por vuelta; descartados los primeros 120 s de cada vuelta)

| id | nombre           | tipo  | unidad | contenido |
|----|------------------|-------|--------|-----------|
| 9  | `lap_alpha1_avg` | FLOAT | -      | Media limpia de alfa1 con `t_lap >= 120 s` (`-1.0` si la vuelta dura menos o no tuvo evaluaciones válidas). |
| 10 | `lap_alpha1_end` | FLOAT | -      | Media de las últimas 6 evaluaciones válidas no transitorias (`!transitional`) con `t_lap >= 120 s` (requiere ≥ 3 muestras; `-1.0` si no hay suficientes). |

Descartar `t_lap < 120 s` evita que los latidos de la vuelta anterior contaminen
el valor de una vuelta nueva (ideal para tests escalonados o bloques a ritmo constante).
`onTimerLap()` reinicia los contadores y vuelve a escribir `-1.0` hasta que
transcurran 120 s de la nueva vuelta.

## Arrays: qué dice el SDK y qué se hace

La documentación del SDK 9.3.0 (`DataField.createField`) admite arrays con la
opción `:count` ("el número de elementos si el campo es un array") y el tipo
de mensaje por defecto es RECORD, que no admite STRING. Por eso `rr_ms` y
`rr_flag` son arrays de `:count => 6`.

* **Seis ranuras por segundo.** A 220 lpm hay unos 3,7 latidos por segundo; seis
  dejan margen para un segundo con más latidos de lo normal. `compute()` pasa
  como máximo seis latidos de la cola al motor y a estos arrays en cada
  llamada; si hay más esperan al segundo siguiente (la cola es de 128).
* **Siempre completos.** La documentación no dice qué pasa con un array más
  corto que `:count`, así que no se confía en ello: los dos arrays se escriben
  siempre con las seis posiciones y las libres a 0.
* **Siempre escritos.** Se llama a `setData` cada segundo aunque no haya latidos
  (todo ceros). Si el firmware repitiera el último valor de un campo que nadie
  actualiza, de otro modo los latidos se duplicarían en el FIT.
* **Un latido que no cabe** nunca se pierde en silencio: espera en la cola.
  Solo si la cola se llena (128 latidos sin que `compute()` corra) se descarta
  lo más antiguo, y entonces se marca un corte de señal (flag 3).

Pendiente de probar en un reloj real (no en el simulador): cómo escribe el
firmware estos arrays, cómo se dibuja el centinela `-1.0` en los gráficos de
Garmin Connect (el campo `alpha1` tiene `displayInChart`), y el tamaño del FIT
de una actividad de dos horas.

## Qué puede escribir un campo de datos

Un campo de datos solo puede añadir campos de desarrollador a los mensajes
RECORD, LAP y SESSION de la actividad que registra el propio reloj
(`MESG_TYPE_*`); no crea sesiones ni controla la actividad. Los datos se
escriben mientras el cronómetro corre, y `onTimerStop()` actualiza por última
vez los campos SESSION al parar o guardar.
