# Campos FIT de desarrollador

TrueAlpha1 escribe ocho campos de desarrollador (FitContributor) en el FIT de
la actividad. Los ids y los nombres están definidos en
`source/FitFields.mc` y deben coincidir con
`resources/fitcontributions/fitcontributions.xml` (lo comprueba
`tests/verify_project.py`).

Los ids (0 a 7) y los nombres **no están pensados para ser compatibles con
Intervals.icu** ni con ninguna otra plataforma: no hay un acuerdo publicado
sobre ellos y esta versión no se ha probado con ninguna. Quien quiera
reprocesar una actividad debe leer los campos de desarrollador por nombre
(`field_name` en el mensaje `field_description`).

## RECORD (una vez por segundo mientras corre el cronómetro de la actividad)

| id | nombre         | tipo        | unidad | contenido |
|----|----------------|-------------|--------|-----------|
| 0  | `alpha1`       | FLOAT       | -      | DFA alfa1. Solo se escribe cuando es válido. |
| 1  | `artifact_pct` | FLOAT       | %      | Porcentaje de latidos de la ventana actual rechazados o corregidos. Se escribe en cuanto ha llegado algún latido. |
| 2  | `rr_ms`        | UINT16[6]   | ms     | RR en bruto (tal como llegaron de la banda) de los latidos procesados ese segundo. Hueco libre = 0. |
| 3  | `rr_flag`      | UINT8[6]    | -      | Veredicto de cada latido de `rr_ms`: 0 usado tal cual, 1 corregido por el motor (`rr_ms` conserva el valor en bruto), 2 rechazado, 3 corte de señal (`rr_ms` = 0, no es un latido). |

`rr_ms` y `rr_flag` se pueden desactivar en los ajustes (`writeFitRr`); los
campos no se crean entonces y el reloj escribe menos datos.

## SESSION (una vez al final de la sesión; el valor se refresca cada 5 s)

| id | nombre             | tipo   | unidad | contenido |
|----|--------------------|--------|--------|-----------|
| 4  | `alpha1_avg`       | FLOAT  | -      | Media de los alfa1 válidos (segundos con el cronómetro en marcha). |
| 5  | `time_below_vt1_s` | UINT32 | s      | Segundos válidos con alfa1 por debajo de VT1 (por defecto 0,75). |
| 6  | `time_below_vt2_s` | UINT32 | s      | Segundos válidos con alfa1 por debajo de VT2 (por defecto 0,50). |
| 7  | `valid_pct`        | FLOAT  | %      | Segundos con alfa1 válido sobre los segundos con el cronómetro en marcha. |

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
firmware estos arrays, si `alpha1` se repite en los segundos en que no se
actualiza (la especificación pide escribirlo solo cuando es válido; si el
firmware repite el último valor, los segundos inválidos mostrarían el último
válido), y el tamaño del FIT de una actividad de dos horas.

## Qué puede escribir un campo de datos

Un campo de datos solo puede añadir campos de desarrollador a los mensajes
RECORD, LAP y SESSION de la actividad que registra el propio reloj
(`MESG_TYPE_*`); no crea sesiones ni controla la actividad. Los datos se
escriben mientras el cronómetro corre. TrueAlpha1 no usa LAP.
