# Campos FIT de desarrollador

TrueAlpha1 escribe trece campos de desarrollador (FitContributor) en el FIT de
la actividad. Los ids y los nombres están definidos en
`source/FitFields.mc` y deben coincidir con
`resources/fitcontributions/fitcontributions.xml` (lo comprueba
`tests/verify_project.py`).

Los ids (0 a 13, únicos; el 2 está reservado y no se usa) y los nombres **no están pensados para ser compatibles con
Intervals.icu** ni con ninguna otra plataforma: no hay un acuerdo publicado
sobre ellos y esta versión no se ha probado con ninguna. Quien quiera
reprocesar una actividad debe leer los campos de desarrollador por nombre
(`field_name` en el mensaje `field_description`).

## RECORD (una vez por segundo mientras corre el cronómetro de la actividad)

| id | nombre         | tipo        | unidad | contenido |
|----|----------------|-------------|--------|-----------|
| 0  | `alpha1`       | FLOAT       | -      | DFA alfa1 de la ventana de 120 s. **Sin valor cuando no es válido** (por defecto el valor inválido de FIT, `FF FF FF FF`; `-1.0` con `fitInvalid` = Auditoría; ver más abajo) (calentamiento, reinicio tras un hueco de más de 6 s, demasiados artefactos…); no hay segundos sin escribir. |
| 1  | `artifact_pct` | FLOAT       | %      | Porcentaje de latidos de la última ventana evaluada que el motor corrigió. Sin valor (igual que `alpha1`) mientras la ventana está vacía (inicio, tras un reinicio duro por un hueco de más de 6 s o de duración desconocida). |
| 2  | (`rr_ms`)     | UINT16[6]   | ms     | **Reservado, ya no se escribe.** Lo escribían las compilaciones anteriores a `rr_ticks` (el RR en bruto redondeado a ms enteros, los mismos latidos que `rr_ticks`). El id 2 no se reutiliza; el analizador sigue leyendo las grabaciones antiguas que lo llevan. |
| 3  | `rr_flag`      | UINT8[6]    | -      | Veredicto del motor para cada latido de `rr_ticks`: 0 normal, 1 omitido (`MISSED`: el intervalo se reparte en k ≥ 2 latidos), 2 extra (`EXTRA`: varios intervalos fusionados), 3 ectópico (`ECTOPIC`), 4 atípico (`OUTLIER`, sustituido por la mediana), 5 descartado (`DROPPED`: estaba pendiente cuando llegó un hueco), 6 corte de señal (marca, no es un latido; `rr_ticks` = 0; se escribe en **todo** hueco, corto o largo: el analizador debe abrir un segmento nuevo en cada uno). |
| 8  | `transitional` | UINT8       | -      | 1 si el `alpha1` de ese segundo es válido **y** hay un cambio brusco de FC **o un hueco corto** (hasta 6 s) dentro de la ventana, o termina justo antes de uno (el valor puede estar inflado o calculado sobre una ventana con una unión, `SPEC.md` 5.1 y 4.6.1; es el `~` de la pantalla); 0 en cualquier otro caso. |
| 11 | `rr_ticks`     | UINT16[6]   | 1/1024 s | RR en bruto (tal como llegaron de la banda) de los latidos cuyo veredicto quedó fijado ese segundo, en las unidades de la banda (ticks de 1/1024 s) y **sin redondear**. Hueco libre = 0; la marca `GAP` también lleva 0. Ver "`rr_ticks`" abajo. |

El veredicto de un latido necesita los cinco latidos siguientes (`LOOK = 5`),
así que `rr_ticks`/`rr_flag` llevan los latidos cuyo veredicto se fijó ese
segundo, unos 2 s después de recibirlos, en el orden en que llegaron. Al
terminar la actividad hasta cinco latidos quedan sin veredicto (el motor no
vacía los pendientes) y no se escriben. Los códigos 0 a 5 son los de
`research/dfa/SPEC.md` (sección 2); el 6 es del campo.

**Pausas y cronómetro parado.** Con el cronómetro de la actividad parado
(pausa manual, autopausa, antes de iniciar) el reloj no escribe ningún `RECORD`,
así que lo que se dejara en `rr_ticks`/`rr_flag` esos segundos no llegaría nunca
al archivo. El motor sigue funcionando (el alfa1 de la pantalla no cambia),
pero `VerdictFeed.feed()` [`source/FitFields.mc`] vacía y descarta los
veredictos que se fijan entonces, y el primer segundo grabado después empieza
con una marca `GAP` (`rr_ticks` = 0, `rr_flag` = 6) **en la primera posición,
antes de cualquier latido**; si no cabe (los arrays ya están llenos) no se
escribe ningún latido ese segundo y la marca sale en el siguiente. La marca
sale también tras `onTimerPause()`/`onTimerStop()` aunque la pausa sea más
corta que un veredicto, y cuando la cola del motor (24 veredictos,
`Limits.ENGINE_OUT`) llegó a desbordarse. `onTimerReset()` la borra. Un lector
debe empezar un segmento nuevo en cada `GAP`; la distancia entre los
`timestamp` del último registro grabado y del primero tras la pausa da la
duración de la pausa. Un `GAP` al principio de la actividad (latidos
recibidos antes de pulsar iniciar) no tiene latidos delante y se puede
ignorar. Los hasta cinco latidos aún pendientes al reanudar se escriben después
de la marca con el retraso habitual de `LOOK` latidos.

**Grabación "Cada segundo" necesaria.** `rr_ticks` y `rr_flag` llevan los latidos
de cada segundo en un `RECORD`. Con la grabación *Inteligente* (Smart
Recording) el reloj escribe `RECORD` espaciados, y la documentación del SDK
dice que si `setData()` se llama otra vez antes de que se escriba el valor
anterior, el anterior se pierde: los arrays de los segundos intermedios no
llegan al archivo y faltan latidos, sin marca (el campo no puede saber qué
modo de grabación tiene el reloj). Para registrar RR crudos hay que poner la
grabación de datos del reloj en *Cada segundo* (*Every Second*). El `alpha1`
de la pantalla no se ve afectado. Sin comprobar en un reloj real.

**Por qué un centinela y no omitir el campo.** `setData` se llama cada segundo para
`alpha1` y `artifact_pct`. El firmware repite el último valor de un campo que
nadie actualiza (visto en el simulador, ver abajo), así que un `alpha1`
obsoleto pasaría por uno actual. El centinela por defecto es el valor inválido
de FIT (`FF FF FF FF`); `-1.0` nunca es un alfa1 posible de mostrar (la pantalla
ignora los valores no válidos), así que en modo Auditoría `alpha1 < 0` es
inequívoco: al reprocesar una actividad hay que descartar los registros con
`alpha1 < 0` y los sin valor (el analizador ya lo hace).
`tests/verify_project.py` comprueba que el código escribe el centinela y no
omite el campo.

`rr_ticks` y `rr_flag` se pueden desactivar en los ajustes (`writeFitRr`); los
dos campos no se crean entonces y el reloj escribe menos datos.

**`rr_ticks` sustituye a `rr_ms`: el RR exacto de la banda.** El motor del
reloj recibe cada RR como `(ticks * 1000.0f) / 1024.0f` en `float32` (`ticks` =
unidades de 1/1024 s de la banda). Las compilaciones anteriores guardaban esos
valores en `rr_ms` (id 2) redondeados a ms enteros. Al reprocesar el archivo,
dos ticks distintos pueden caer en el mismo ms (hay 48 casillas de 1 ms con dos
ticks entre los 2048 ticks de 0 a 2000 ms), y el alfa1 recalculado no
reproduce el publicado bit a bit: en la primera carrera real (fenix 7 Pro
Solar, 47 min, 6082 latidos, grabada con `rr_ms`) solo el 43 % de las
publicaciones, y el resto con una diferencia de hasta 0,002. `rr_ticks` guarda
los ticks, que son una representación exacta y sin pérdida (el RR máximo,
2000 ms, son 2048 ticks; cabe de sobra en UINT16). Para reproducir el valor del
reloj basta `rr = ticks * 1000.0 / 1024.0` (en `float64` da el mismo número que
el `float32` del reloj).

`rr_ticks` (id 11) **ocupa el lugar de `rr_ms`**, no se escribe junto a él: los
dos a la vez dan 39 bytes de datos de desarrollador por `RECORD`, y el
simulador se cae (ver "Tamaño de los datos de desarrollador por mensaje"). Los
ids no se renumeran: el 2 queda reservado. Las grabaciones nuevas llevan
`rr_ticks[6]` y `rr_flag[6]`; las anteriores (por ejemplo la carrera real
mencionada) llevan `rr_ms[6]` y `rr_flag[6]`, y siguen siendo legibles. Un
lector debe aceptar los dos: preferir `rr_ticks` cuando existe (y, si el
archivo llevara también `rr_ms`, solo cuando tiene el mismo número de
posiciones) y usar `rr_ms` si falta. El analizador y
`scripts/compare_reference.py` lo hacen así.

*Conversión en el reloj* (`FitFields.ticksOf()`): `ticks = (rr * 1.024f +
0.5f).toNumber()`, con `rr` el `float32` que dieron los receptores, o una suma
de ticks enteros calculada igual (el intervalo fusionado de la ruta de caída
corta de ANT+). Un hueco (`GAP`) lleva 0. *Prueba de que es
exacta:* `rr` es exacto en `float32` (`ticks * 1000` cabe en 24 bits hasta
16 777 ticks y dividir entre 1024 no redondea); `1.024f` vale `1.0240000486...`
(error relativo de `4.7e-8`) y el producto redondea otro `2^-24` como mucho,
así que `rr * 1.024f` se queda a menos de `2 * 2^-24 * ticks` de `ticks` (menos
de 0,008 hasta 65 535 ticks) y la suma de `0.5f` redondea otro 0,004 como
mucho: el truncado no puede llegar al entero vecino (el margen es `0,5`).
Comprobado además por fuerza bruta en `numpy.float32`, para todo
`ticks` de 1 a 65 535: 0 fallos, el `float32` reconstruido
`(ticks * 1000.0f) / 1024.0f` es idéntico bit a bit, y la mayor desviación de
`rr * 1.024f + 0.5f` respecto de `ticks + 0.5` es `0,0039`. En el reloj lo
comprueba `t_fit_rr_ticks_roundtrip` [`tests-mc/source/Tests.mc`] para 1 a 3072
ticks (todo intervalo menor que `GAP_MS`), y `t_fit_rr_ticks_stage` la
correspondencia de posiciones, el `GAP` y los huecos libres.

## Tamaño de los datos de desarrollador por mensaje

Los campos de desarrollador de un mensaje suman bytes en cada `RECORD`
(tipo x `:count`: `FLOAT` 4, `UINT8` 1, `UINT16` 2, `UINT32` 4). El SDK no
documenta ningún límite, y hay tres medidas:

| `RECORD` | Campos | Bytes | Resultado |
|----------|--------|-------|-----------|
| compilación antigua (`rr_ms`) | `alpha1` 4 + `artifact_pct` 4 + `transitional` 1 + `rr_ms` 12 + `rr_flag` 6 | **27** | Funcionó en un fenix 7 Pro (carrera real de 47 min): es el único tamaño probado en un reloj. |
| `rr_ms` y `rr_ticks` a la vez, `rr_ticks` con `:count => 2` | los anteriores + `rr_ticks` 4 | **31** | El simulador carga el `.prg` de pruebas y pasan 56 de 56 pruebas. |
| `rr_ms` y `rr_ticks` a la vez, `:count => 6` | los de 27 + `rr_ticks` 12 | **39** | El simulador **se cae** (SIGSEGV, desreferencia nula) al cargar el `.prg` de pruebas. |

Se localizó por bisección: quitar la llamada `createField("rr_ticks", ...)`
arregla la caída (56 de 56); con `:count => 2` también pasa. No son la causa las
unidades, los metadatos de `fitcontributions.xml` ni las pruebas nuevas. Hay,
pues, un límite de tamaño entre 31 y 39 bytes en el simulador; **el de un reloj
real se desconoce**, y es posible que `createField` falle sin lanzar una
excepción visible (el campo no se crea, y `FitFields` sigue sin él), de modo
que se perdería en silencio cada campo creado después. Por eso `rr_ticks`
sustituye a `rr_ms` (se vuelve a los 27 bytes del reloj) en vez de añadirse.

`tests/verify_project.py` suma los bytes de las llamadas `createField` de
`RECORD` en `source/FitFields.mc` (resolviendo `Limits.RR_SLOTS`) y falla por
encima de 31, además de comprobar a sí mismo que cuenta un `rr_ms` añadido
(+12 bytes). Margen deliberado: 31 es lo máximo que se vio pasar. `SESSION`
(16 bytes) y `LAP` (8 bytes) no están afectados y no se han medido contra
ningún límite. Antes de añadir un campo a `RECORD`, hay que contar y, si pasa
de 27, probar en un reloj.

**Valor "sin dato": valor inválido de FIT (Compatible, por defecto) o `-1.0`
(Auditoría).** El ajuste `fitInvalid` elige qué se escribe en `alpha1`,
`artifact_pct`, `lap_alpha1_avg` y `lap_alpha1_end` cuando no hay valor. Se lee
al arrancar el campo (como `writeFitRr`).

| `fitInvalid` | Ajuste | Bytes en el FIT (float32, little-endian) | Gráfica / lectores |
|--------------|--------|------------------------------------------|--------------------|
| 1 (**defecto**) | Compatible: valor inválido de FIT (recomendado) | `FF FF FF FF` | Los decodificadores FIT lo leen como "sin dato" (comprobado con `fitdecode`). Cómo lo dibuja Connect: **sin observar** (se espera un hueco) |
| 0 | Auditoría: -1.0 | `00 00 80 BF` (`-1.0`) | **Observado en Garmin Connect:** se dibuja como área negativa (ver abajo) |

**Observación en un reloj real (fenix 7 Pro Solar, primera carrera).** La
gráfica "DFA alpha1" de Garmin Connect (eje de -2.00 a 2.00) dibujó los
segundos escritos como `-1.0` como **área negativa rellena**: los primeros
~2,5 min de calentamiento y un tramo de 109 s sin `alpha1` por el filtro de
artefactos (hacia los minutos 11 a 12,5), y estiró la escala. La captura es del
usuario y no está en el repositorio; el resumen está en
`docs/REAL_WORLD_VALIDATION.md`. Por eso el defecto pasó de Auditoría
(`-1.0`, el primer formato) a Compatible: el centinela `-1.0` distorsiona la
gráfica que ve el usuario. Auditoría sigue disponible: es el formato de la
primera carrera, byte a byte, y `alpha1 < 0` es inequívoco al reprocesar.

Quien reprocese una actividad debe tratar `-1.0` **y** el valor inválido
(`None` en `fitdecode`, "sin valor" en el SDK de FIT) como "sin dato". El
analizador ya lo hace (`app/parsers/fit_parser.py`: `alpha1 <= 0` y `None` dan
NaN; probado en `backend/tests/test_parser_alpha1_invalid.py` del repositorio privado del analizador). Si
esta máquina virtual no conservara los bytes `FF FF FF FF` (se comprueba al
arrancar), el campo sigue escribiendo `-1.0`: el peor caso es el formato de
la primera carrera.

*Qué dice el SDK* (Connect IQ 9.3.0, `doc/Toybox/FitContributor/Field.html`,
`doc/Toybox/FitContributor.html` y `doc/docs/Core_Topics/Activity_Recording.html`):

* "Best practice is to only call setData() when values have changed to
  accommodate Smart Recording. If setData() is called before the previous data
  is written out, the previous value will be lost and replaced by the current
  data."
* "If you are creating a Record (graph), you should update this value once a
  second."
* `displayInChart`: "Graph fields can only support numeric data."
* No dice nada de NaN ni de valores inválidos, ni qué se escribe si en un
  segundo no se llama a `setData()`.

*Qué se comprobó* (simulador de Connect IQ 9.3.0, `fenix7pro`, una aplicación
de prueba aparte, tipo `watch-app`, fuera del repositorio). Un campo de datos
no graba solo en el simulador (hay que arrancar el cronómetro a mano), así que
la prueba crea una sesión con `ActivityRecording.createSession()` y cuatro
campos `FLOAT` de `RECORD` con `session.createField()`, llama a `setData()` cada
segundo durante 12 s y hace `stop()` y `save()`. El simulador deja el `.fit` en
`$TMPDIR/com.garmin.connectiq/GARMIN/Activities/`; se leyó con `fitdecode` y se
analizaron los bytes de los campos de desarrollador de cada `RECORD`. En los
segundos 4 a 6 se escribió un valor sin dato:

| Lo que se pasó a `setData()`                    | Bytes escritos en el `RECORD` | `fitdecode` |
|-------------------------------------------------|-------------------------------|-------------|
| `Float` construido desde los bytes `FF FF FF FF` | `FF FF FF FF`                 | `None` (sin dato) |
| `Float` construido desde `7F C0 00 00` (NaN silencioso) | `00 00 C0 7F` (tal cual; **no** es el valor inválido de FIT) | `None` |
| `-1.0f`                                         | `00 00 80 BF`                 | `-1.0` |
| Nada (no se llamó a `setData()` en los segundos 5 a 7, el último valor era 4.0) | `00 00 80 40` (`4.0`) en esos 3 `RECORD` | `4.0` repetido |

* Un `Float` con los bits `FF FF FF FF` llega intacto al FIT: así se escribe el
  valor inválido de `float32` (`0xFFFFFFFF`). Hay que construirlo desde los
  bytes (`ByteArray.decodeNumber(NUMBER_FORMAT_FLOAT)`): `0.0f / 0.0f` lanza
  `Invalid Value` y aborta la aplicación, e `0x7FC00000` se escribe como un NaN
  normal, que no es el valor inválido. `setData()` no lanza con ninguno de los
  tres.
* **El simulador repite el último valor de un campo no actualizado** (el campo
  que se dejó de llamar siguió en `4.0` durante tres segundos). Es la premisa
  del centinela: omitir `setData()` dejaría un `alpha1` obsoleto pasando por
  actual, así que se sigue escribiendo cada segundo. Antes de la primera
  llamada a `setData()` el campo sale con `FF FF FF FF`.

*Qué no se sabe.* Es el simulador, no el firmware de un reloj: los bytes
`FF FF FF FF` en un `.fit` de un reloj real **no se han visto**. **No se ha
observado cómo dibuja Garmin Connect el valor inválido** (se espera un hueco
en la gráfica, no una línea rota ni un error; no se sabe si cambian la media, el
mínimo y el máximo de la actividad), ni cómo lo tratan Strava, Intervals.icu o
Runalyze, ni si alguno rechaza el archivo.

*Prueba mínima* (una carrera): grabar una actividad con el defecto
(*Compatible*), con el calentamiento sin `alpha1` (los primeros 2 min) y un
corte de señal en medio, y mirar la gráfica "DFA alpha1" en Garmin Connect:
¿hueco o dibujo? Para el archivo, bajar el `.fit` (Connect: *Exportar
original*) o copiarlo de `GARMIN/Activity`, leer con `fitdecode` o el SDK de
FIT los bytes crudos de `alpha1` en los segundos sin valor (deben ser
`FF FF FF FF` y no repetir el último valor) y, si interesa, subirlo a Strava,
Intervals.icu y Runalyze. Si Connect no dibuja el hueco o rechaza el archivo,
bajar a Auditoría con el ajuste y anotarlo aquí.

## SESSION (una vez al final de la sesión; el valor se refresca cada 5 s)

| id | nombre             | tipo   | unidad | contenido |
|----|--------------------|--------|--------|-----------|
| 4  | `alpha1_avg`       | FLOAT  | -      | Media de los alfa1 válidos (segundos con el cronómetro en marcha). |
| 5  | `time_below_vt1_s` | UINT32 | s      | Segundos válidos con alfa1 por debajo de VT1 (por defecto 0,75). |
| 6  | `time_below_vt2_s` | UINT32 | s      | Segundos válidos con alfa1 por debajo de VT2 (por defecto 0,50). |
| 7  | `valid_pct`        | FLOAT  | %      | Segundos con alfa1 válido sobre los segundos con el cronómetro en marcha. |
| 12 | `warmup_a1`        | FLOAT  | -      | DFA alfa1 medio limpio del calentamiento submáximo (`t ∈ [180, 720] s`, ≥ 6 evaluaciones `!transitional`, artefactos < 3 %; sin valor si no se fijó). |
| 13 | `warmup_readiness` | FLOAT  | pts    | Puntuación de preparación de calentamiento (0–100) frente a la línea base personal ajustada por FC (sin valor durante calibración o si no se fijó). |

## LAP (una vez por vuelta; descartados los primeros 120 s de cada vuelta)

| id | nombre           | tipo  | unidad | contenido |
|----|------------------|-------|--------|-----------|
| 9  | `lap_alpha1_avg` | FLOAT | -      | Media limpia de alfa1 con `t_lap >= 120 s` (sin valor, ver `fitInvalid`, si la vuelta dura menos o no tuvo evaluaciones válidas). |
| 10 | `lap_alpha1_end` | FLOAT | -      | Media de las últimas 6 evaluaciones válidas no transitorias (`!transitional`) con `t_lap >= 120 s` (requiere ≥ 3 muestras; sin valor, ver `fitInvalid`, si no hay suficientes). |

Descartar `t_lap < 120 s` evita que los latidos de la vuelta anterior contaminen
el valor de una vuelta nueva (ideal para tests escalonados o bloques a ritmo constante).
`onTimerLap()` reinicia los contadores y vuelve a escribir "sin valor" hasta que
transcurran 120 s de la nueva vuelta.

## Arrays: qué dice el SDK y qué se hace

La documentación del SDK 9.3.0 (`DataField.createField`) admite arrays con la
opción `:count` ("el número de elementos si el campo es un array") y el tipo
de mensaje por defecto es RECORD, que no admite STRING. Por eso `rr_ticks` y
`rr_flag` son arrays de `:count => 6` (`rr_ms` lo era en las compilaciones
anteriores).

* **Seis ranuras por segundo.** A 220 lpm hay unos 3,7 latidos por segundo; seis
  dejan margen para un segundo con más latidos de lo normal. `compute()` pasa
  como máximo seis latidos de la cola al motor y a estos arrays en cada
  llamada; si hay más esperan al segundo siguiente (la cola es de 128).
* **Siempre completos.** La documentación no dice qué pasa con un array más
  corto que `:count`, así que no se confía en ello: los dos arrays se escriben
  siempre con las seis posiciones y las libres a 0.
* **Siempre escritos.** Se llama a `setData` cada segundo aunque no haya latidos
  (todo ceros). El firmware repite el último valor de un campo que nadie
  actualiza (visto en el simulador), de otro modo los latidos se duplicarían en
  el FIT.
* **Un latido que no cabe** nunca se pierde en silencio: espera en la cola.
  Solo si la cola se llena (128 latidos sin que `compute()` corra) se descarta
  lo más antiguo, y entonces se marca un corte de señal (flag 6, `GAP`). Lo
  mismo vale para la cola de veredictos del motor (24): si se desborda, el
  siguiente segundo grabado empieza con un `GAP`.

Pendiente de probar en un reloj real (no en el simulador): cómo escribe el
firmware estos arrays, cómo se dibujan `-1.0` y `FF FF FF FF` en los gráficos de
Garmin Connect (el campo `alpha1` tiene `displayInChart`; prueba de tres pasos
arriba), y el tamaño del FIT de una actividad de dos horas.

## Qué puede escribir un campo de datos

Un campo de datos solo puede añadir campos de desarrollador a los mensajes
RECORD, LAP y SESSION de la actividad que registra el propio reloj
(`MESG_TYPE_*`); no crea sesiones ni controla la actividad. Los datos se
escriben mientras el cronómetro corre, y `onTimerStop()` actualiza por última
vez los campos SESSION al parar o guardar.
