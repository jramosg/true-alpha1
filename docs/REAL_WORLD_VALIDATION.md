# Validación en el mundo real: reloj + banda

Todo lo que se ha comprobado de `TrueAlpha1` hasta ahora procede de series RR sintéticas, de 4 registros en reposo (n = 1) y del simulador de Connect IQ (`docs/VALIDATION.md`, `research/dfa/REPORT.md`). Este documento lista los experimentos que **solo** se pueden hacer con un reloj físico y una banda pectoral, y fija **antes de ver datos** los criterios de aceptación y las frases que la ficha de la tienda o el `README.md` podrán usar según el resultado. Cierra los puntos 1 a 5 de `docs/VALIDATION.md` (sección 7) y la comparación con una referencia que ahí no existe.

> **Regla.** Los criterios de las secciones 8 y 9 no se tocan después de mirar los datos. Si un criterio resulta mal planteado, se anota por qué, se cambia en un commit aparte con fecha y se repite con datos nuevos.

## Lo que ya se observó en una primera carrera real (2 de diciembre de 2026)

Una sola carrera, un solo reloj: `fenix 7 Pro Solar`, firmware 26.09, 47 min, 10 vueltas de 1 km, FIT en modo *Auditoría* (`-1.0`). La banda estaba conectada **por BLE al reloj y por ANT+ al campo a la vez**, y el corredor **cambió muchas veces de pantalla de datos**. Archivo analizado: 6 082 latidos, 2 833 registros de 1 s, 291 KiB. La gráfica de Garmin Connect la aportó el propio corredor.

| Experimento | Observado | Lo que **no** queda cerrado |
|---|---|---|
| (a) radios | El campo recibió los latidos por ANT+ mientras el reloj usaba la banda por BLE: 6 082 latidos, 2.15 por segundo, sin huecos | Reloj y campo **ambos por ANT+**; el campo por BLE; otra banda |
| (b) *watchdog* | El campo no fue detenido en 47 min; evaluación publicada cada 10 s (258 publicaciones, mediana 10 s) | No hay tiempos por fase en el reloj: el margen real sigue sin medirse |
| (c) `compute()` fuera de pantalla | Sí corre: la grabación fue continua (2 833 registros y 6 082 latidos) pese a los cambios de pantalla, y α1 fue válido el 90.7 % del tiempo | No se anotó cuántas veces ni cuánto tiempo estuvo el campo fuera de vista |
| (d) tamaño | 291 KiB en 47 min (~0.37 MiB por hora) | 2 h o más, que es lo que pide el experimento |
| (e) centinela, parte 1 | Connect **dibuja el `-1.0` como área negativa** en la gráfica DFA alpha1 (eje de −2 a 2): los 2.5 min iniciales y un tramo de ~110 s, y estira la escala. El defecto es real | Parte 2: cómo dibuja Connect el valor inválido de FIT. El valor por defecto pasó a *Compatible*; falta una carrera para verlo |
| (f) pausas | Hubo un `GAP` inicial (latidos recibidos antes de pulsar start), así que ese camino corre en hardware | No hubo ninguna pausa real ni autopausa; no se probó *Inteligente* |
| (g) referencia | No se hizo | Todo: ECG o segundo registrador |

Esto no cambia los criterios de las secciones 8 y 9, que se fijaron antes de estos datos.

## 0. Plan de una jornada

| Sesión | Duración | Qué se mide | Experimentos |
|---|---:|---|---|
| S1 | 20 min | mecánica con el reloj de uso diario, grabación *Cada segundo*, FIT en modo *Auditoría* | a, c, e (parte 1), f |
| S2 | 12 min | misma ruta, FIT en modo *Compatible* | e (parte 2) |
| S3 | 12 min | grabación *Inteligente* | f (parte 2) |
| S4 | 25 min | Z2 estable con referencia simultánea (R1) | g |
| S5 | 45 min | 4 x 4 min con 3 min de recuperación, con referencia (R2) | g |
| S6 | 40 min | escalones de 4 min cada +5 lpm, con referencia (R3) | g |
| S7 | 25 min | banda floja o seca a propósito, con referencia (R4) | g |
| S8 | 20 min | compilación *debug* (RR sintéticos, sin banda) con el cronómetro en marcha, andando o sobre la mesa | b |
| S9 | 2 h 15 min o más | Z2 largo con referencia | d, b (versión *release*), g |

S1 a S3 se pueden hacer andando o trotando (necesitan que el reloj grabe y que haya latidos, no una intensidad concreta). S4 a S7 y S9 necesitan carrera real. S9 puede ser la misma salida larga de un fin de semana.

### Material

- Reloj con la versión *release* instalada (`scripts/build.sh --release <modelo>`, `README.md`, apartado "Installing on a watch") y, para S8, la versión *debug* (`scripts/build.sh <modelo>`).
- Polar H10 (o una banda equivalente que envíe RR y admita ANT+ y BLE a la vez; Polar indica que la H10 admite BLE y ANT+ al mismo tiempo, comprueba en tu firmware cuántas conexiones BLE acepta).
- Teléfono con una app que guarde los RR de la banda y los exporte: Polar Sensor Logger, HRV Logger o Elite HRV. Para la referencia de ECG: Polar Sensor Logger (flujo de ECG de la H10) y Kubios HRV si lo tienes.
- Ordenador con este repositorio y Python con numpy, scipy y fitdecode (`pip install numpy scipy fitdecode`).
- Libreta o nota del móvil para la ficha de sesión (anexo A).

### Ajustes del reloj para todas las sesiones

- [ ] *Registro de datos / Data Recording* = **Cada segundo / Every Second** (`Ajustes > Sistema > Registro de datos`; el nombre varía por modelo). Sin esto faltan latidos en el FIT (`docs/FIT_FIELDS.md`).
- [ ] Campo TrueAlpha1 en una pantalla de datos de la actividad *Correr*.
- [ ] Ajuste del campo *Sensor* según cada experimento (Auto / ANT+ / BLE); anota cuál.
- [ ] Hora del reloj sincronizada (por GPS o con el móvil); lo mismo en el móvil de referencia.
- [ ] Banda con electrodos húmedos, salvo en S7.

## 1. Experimento (a): canal ANT+ y radios

**Pregunta.** ¿El campo consigue un canal ANT+ libre mientras el reloj tiene sensores propios emparejados? ¿Qué pasa con BLE si el reloj ya tiene la banda? (`docs/VALIDATION.md` 7.1; `README.md`, "Connecting the strap").

**Pasos (S1, 4 tramos de 3 a 5 min; reinicia la actividad entre tramos o cambia el ajuste *Sensor* entre salidas).**

| Tramo | Emparejado nativo del reloj | Ajuste *Sensor* | Esperado si todo va bien |
|---|---|---|---|
| A1 | banda H10 por ANT+ (*Sensores y accesorios*) | ANT+ solo | el campo engancha la banda sin quitar el emparejamiento nativo |
| A2 | banda H10 por ANT+ y un segundo sensor ANT+ (podómetro, sensor de cadencia o potenciómetro) | ANT+ solo | idem; si hay pocos canales, no engancha |
| A3 | banda H10 por BLE | BLE solo | solo engancha si la banda admite otra conexión BLE; si no, `Searching` |
| A4 | ninguno (olvidar el sensor) | Auto | gana la primera radio que entrega un RR; la otra se detiene |

**Qué mirar y anotar (una fila por tramo).**

- [ ] Tiempo hasta el primer RR (texto del campo pasa de `Searching` a un valor o a `Warm-up`): segundos.
- [ ] Estado final: `Searching`, `No RR data`, `No signal` o valor. En A1/A2 con fallo, anota si el campo de FC nativo del reloj sigue mostrando la banda (el reloj no ha perdido su sensor por culpa del campo).
- [ ] Batería de la banda al conectar (el campo la muestra en el tamaño grande).
- [ ] Corte provocado: separa la banda del pecho 5 s y vuelve a ponerla; debe pasar a `Gap` o `No signal` y recuperar el valor tras la ventana.
- [ ] Tras la sesión: en el FIT, `rr_ticks` presente (`rr_ms` en una compilación anterior) y latidos por minuto coherentes con la FC (anexo B, fragmento 1).

**Cierre.**

- ANT+ **cerrado** si A1 y A2 enganchan en menos de 60 s en dos intentos y el reloj conserva su sensor nativo. Si A2 falla, anota el número de sensores que había: es el límite real de canales.
- Si A1 falla: el campo no puede compartir la banda por ANT+ con el reloj; documenta que hay que desactivar el emparejamiento nativo y actualiza `README.md` y la ficha.
- BLE **cerrado** con el resultado de A3 (esperado: una banda, una conexión) y el de A4.

## 2. Experimento (b): *watchdog* y tiempo de `compute()` en el reloj

**Pregunta.** ¿Cuánto tarda cada fase de `compute()` en la CPU real, hay margen frente al *watchdog* con `ENGINE_PERIOD = 10`, y se puede volver a 5? (`docs/VALIDATION.md` sección 5 y 7.2.)

En el simulador, `P0..P9` tardan de 0.9 a 2.6 ms de media (máximo 3 ms) con el peor caso (vector 13: 238 lpm, 475 latidos) y cada fase soporta de 4x a 12x su trabajo antes de disparar el *watchdog*. Ese límite no representa el reloj.

### Método 1: registro de la compilación *debug* (sin cambiar código)

La compilación *debug* escribe cada 10 s una línea `A1DBG` con `System.println` (`source/Alpha1Field.mc`, `debugLog`):

```
A1DBG s=<seg> free=<heap libre> minfree=<mínimo> used=<usado> total=<total> maxms=<compute() más lento, ms>
      alpha=<texto> art=<%> win=<latidos en ventana> evals=<evaluaciones> phms=P0/P1/.../P9 hr=<FC> q=<cola> errors=<n> fit=<resumen> status=<estado>
```

- `maxms`: el `compute()` completo más lento desde el inicio, en ms.
- `phms=a/b/.../j`: el `tick()` más lento de cada fase `P0..P9`, en ms. Es la medida que se compara con las cifras del simulador.
- `minfree` y `total`: heap libre mínimo y total en el reloj real.
- `errors`: excepciones capturadas por el campo.

**Importante.** La compilación *debug* activa por defecto la **repetición sintética** de RR (`resources-debug/settings/properties.xml`: `debugReplay = true`, `debugScenario = 0`, rampa de 120 a 170 lpm en 7 min). Esto es válido para medir la CPU y el heap del motor (el motor real calcula alfa1 con esos latidos), **no** mide la banda ni las radios. Nunca instales la versión *debug* para una salida de verdad.

**Cómo leer el registro en un reloj (por verificar en tu modelo).** En los relojes Garmin la salida de `System.println` de una app instalada a mano se guarda, si existe el fichero, en `GARMIN/Apps/LOGS/<nombre del .prg>.TXT`; los errores y reinicios de la app (incluido el *watchdog*) quedan en `GARMIN/Apps/LOGS/CIQ_LOG.YML`. Pasos:

- [ ] Copia el `.prg` *debug* como `GARMIN/Apps/A1DEBUG.prg` (nombre corto).
- [ ] Crea un fichero vacío `GARMIN/Apps/LOGS/A1DEBUG.TXT` (y, si no existe, la carpeta `LOGS`).
- [ ] Desconecta, inicia una actividad *Correr* con el campo visible y déjala 20 min (el escenario 0 llega a 170 lpm a los 7 min; después sigue estable).
- [ ] Reconecta y copia `A1DEBUG.TXT` y `CIQ_LOG.YML`. Si `A1DEBUG.TXT` queda vacío, tu modelo no vuelca el `println`: usa el método 2.

**Qué anotar.** La última línea `A1DBG` (los máximos son acumulados), `phms` completa, `maxms`, `minfree`, y si `CIQ_LOG.YML` contiene un error de *watchdog* o de memoria.

**Peor caso a mayor FC.** El escenario 2 de la repetición (172 lpm, `debugScenario = 2`) llena más la ventana (unos 344 latidos). Para usarlo hay que compilar con ese valor en una copia local de `resources-debug/settings/properties.xml` (cambio de una línea, **no se commitea**; este documento no edita el código). El coste crece casi lineal con el número de latidos de la ventana (`REPORT.md`, sección 6: de 25 mil a 56 mil operaciones entre 200 y 440 latidos): extrapola a 475 latidos multiplicando por 475 / 344.

### Método 2: sin registro, con la versión *release* y el FIT

Para detectar un *watchdog* en una salida real sin código de depuración:

- [ ] `CIQ_LOG.YML` sin errores del campo después de S9 y de S4 a S7.
- [ ] En el FIT (anexo B, fragmento 1): ningún tramo largo en que `rr_ticks` esté vacío y `alpha1` siga en `-1.0` mientras la FC del reloj continúa (el campo se habría reiniciado o detenido).
- [ ] `valid_pct` de la sesión coherente con lo que viste en pantalla.

### Cuándo volver a `ENGINE_PERIOD = 5`

Se mantiene **10** salvo que se cumplan las tres cosas:

1. Cero errores de *watchdog* en `CIQ_LOG.YML` en S4 a S9 y en al menos 3 sesiones *debug* de 20 min con el escenario 2.
2. `maxms` de la sesión *debug* con el escenario 2 menor que el 25 % del tiempo entre `compute()` (1 s), es decir, menor que 250 ms.
3. Una sonda de repetición *debug* local (repetir la misma fase `k` veces en un `compute()` y subir `k` hasta el error) da en el reloj un margen de **8x o más** para la fase más pesada del esquema de 10 fases. Con 5 fases el trabajo por llamada se duplica, así que ese margen deja al menos 4x. En el simulador el esquema de 5 fases tenía menos de 2x y por eso se pasó a 10.

Sin la sonda del punto 3 no se baja de 10. La sonda es un cambio local, solo en el bloque `(:debug)`, que no se commitea.

## 3. Experimento (c): ¿corre `compute()` con el campo en otra pantalla?

**Pregunta.** Si el corredor cambia a otra pantalla de datos, ¿el firmware sigue llamando a `compute()`? (`docs/VALIDATION.md` 7.3.) Si no, el motor deja de recibir latidos, la cola se desborda y el alfa1 se reinicia con un `GAP`.

- [ ] Configura dos pantallas de datos: la 1 con TrueAlpha1 (y FC), la 2 sin el campo.
- [ ] En S1 corre 5 min en la pantalla 1, 5 min en la pantalla 2 (sin tocar nada), y 5 min en la 1. Anota las horas del reloj de cada cambio.
- [ ] Al volver a la pantalla 1, anota: ¿el campo muestra un valor enseguida, o `Warm-up` y 2 min de espera?
- [ ] Tras la sesión, FIT (anexo B, fragmento 1): ¿hay latidos y alfa1 durante los 5 min de la pantalla 2?

**Cierre.**

| Observación en el FIT | Conclusión |
|---|---|
| latidos por minuto normales y alfa1 válido durante la pantalla 2 | `compute()` corre fuera de pantalla: punto cerrado |
| sin latidos (cero) y alfa1 `-1.0` en esos minutos, con `Warm-up` al volver | no corre: la ficha y el `README.md` deben decir que el campo debe estar visible durante toda la actividad |
| latidos presentes, pero un `GAP` al volver | corre solo en parte (pierde latidos): anota la proporción |

## 4. Experimento (d): tamaño del FIT con 2 h o más

**Pregunta.** ¿Cuánto pesa una actividad larga con `rr_ticks[6]` y `rr_flag[6]`? ¿El reloj la guarda y Garmin Connect la acepta? (`docs/VALIDATION.md` 7.4.)

- [ ] S9: una actividad de **2 h o más** con *Cada segundo*, ajuste `writeFitRr` activado (por defecto).
- [ ] Al guardar: tamaño del `.fit` en `GARMIN/Activity` (`ls -l`), duración real y nombre.
- [ ] Una segunda actividad de la misma duración aproximada con `writeFitRr` **desactivado** (el campo no crea los arrays). Si no quieres otra salida larga, haz 30 min con cada ajuste y compara bytes por minuto.
- [ ] Sincronizar con Garmin Connect: ¿se sube, se abre la actividad y se ve la gráfica?

**Estimación para comparar (no es una medida).** Por segundo los campos añaden unos 27 bytes de datos (`rr_ticks` 12, `rr_flag` 6, `alpha1` 4, `artifact_pct` 4, `transitional` 1) más cabeceras: del orden de 0.2 MB en 7200 s.

| Medida | Valor |
|---|---|
| tamaño con `writeFitRr` | |
| tamaño sin `writeFitRr` (o bytes por minuto) | |
| diferencia por hora | |
| ¿el reloj guardó la actividad sin error de memoria? | |
| ¿Garmin Connect la aceptó? | |

**Cierre.** Cerrado si el reloj guarda la actividad, Garmin Connect la acepta y la diferencia por hora está dentro de ±30 % de la estimación. Si no, anota qué falló y los bytes reales.

## 5. Experimento (e): cómo dibuja Garmin Connect el centinela

**Pregunta.** `-1.0` (modo *Auditoría*) o el valor inválido de FIT (modo *Compatible*): ¿se ve como hueco o como una caída? (`docs/FIT_FIELDS.md`, "Valor sin dato"; `docs/VALIDATION.md` 7.4.)

- [ ] S1: ajuste *FIT value when no alpha1* = **Audit: -1.0**. S2: **Compatible: FIT invalid value**. En ambas, empieza la actividad y no hagas nada especial: los primeros 2 min no hay alfa1 (calentamiento) y haz un corte de 5 s separando la banda a mitad.
- [ ] Exporta los dos `.fit` (carpeta `GARMIN/Activity` o *Exportar original* en Garmin Connect web).
- [ ] Bytes crudos de `alpha1` en los segundos sin valor: deben ser `00 00 80 BF` (Auditoría) y `FF FF FF FF` (Compatible) y no repetir el último valor. Se lee con `fitdecode` (ver `docs/FIT_FIELDS.md`).
- [ ] Sube ambas a Garmin Connect (web y app) y haz capturas.

**Qué anotar (una fila por modo).**

| Qué | Auditoría `-1.0` | Compatible |
|---|---|---|
| gráfica de `alpha1` en Garmin Connect web: hueco / caída a -1 / línea rota / no aparece | | |
| gráfica de `artifact_pct` | | |
| valor mínimo, medio y máximo que muestra Connect para `alpha1` | | |
| eje vertical (¿baja a -1?) | | |
| Strava, Intervals.icu o Runalyze (si los usas): ¿importa? ¿hueco? | | |
| captura (guardar en `docs/img/` con nombre `connect-alpha1-<modo>.png`) | | |

**Cierre.** Si *Compatible* dibuja huecos y nada falla en ninguno de los servicios, se puede proponer que sea el valor por defecto en una versión posterior. Si *Auditoría* dibuja caídas a -1 y *Compatible* no importa en algún servicio, deja *Auditoría* por defecto y documenta el efecto.

## 6. Experimento (f): pausas, autopausa y grabación

**Pregunta.** ¿El reloj escribe los marcadores `GAP` (flag 6) en el primer registro tras cada pausa, y qué se pierde con la grabación *Inteligente*? (`docs/VALIDATION.md` 7.5; `docs/FIT_FIELDS.md`, "Pausas y cronómetro parado".)

**Parte 1: grabación *Cada segundo* (S1).** Activa *Autopausa*.

- [ ] Minuto 3: pausa manual de 30 s (anota hora de inicio y fin).
- [ ] Minuto 8: párate del todo hasta que salte la autopausa (anota la hora) durante unos 30 s y reanuda.
- [ ] Minuto 12: pulsa *Vuelta* una vez y sigue.
- [ ] Guarda y descarga el FIT. Con el anexo B, fragmento 2, comprueba:

| Qué | Esperado | Observado |
|---|---|---|
| primer registro tras la pausa manual: `rr_ticks[0]`, `rr_flag[0]` | `0` y `6` | |
| primer registro tras la autopausa | `0` y `6` | |
| salto de `timestamp` | igual a la duración de la pausa | |
| ¿se escribió algún `RECORD` durante la pausa? | no | |
| el analizador abre un segmento nuevo en cada pausa | sí | |
| el marcador sale **una vez** y **antes** de los latidos | sí | |

- [ ] Si el reloj marca `TIMER_STATE_ON` en cuanto se reanuda y se escribe un `RECORD` en el segundo de la pausa en que ya se llamó a `setData()`, anótalo (hay una incógnita en `docs/VALIDATION.md` 7.5): busca un `RECORD` con `timestamp` dentro del intervalo de pausa.

**Parte 2: grabación *Inteligente* (S3).** 10 min corriendo con *Smart Recording* y el mismo estrapado.

- [ ] Latidos del FIT por minuto frente a FC media x 1 min (anexo B, fragmento 1) y frente a la referencia del móvil, que sí los tiene todos. La diferencia es la pérdida de latidos del modo *Inteligente*.
- [ ] ¿Aparecen `GAP` o saltos de `timestamp` mayores de 3 s? El analizador los parte (`PAUSE_JUMP_S = 3`).

**Cierre.** La nota *Cada segundo* de la ficha y del `README.md` queda confirmada si en la parte 2 faltan latidos y en la parte 1 no. Si en la parte 2 no faltan, anota el modelo y quita la advertencia solo para él.

## 7. Experimento (g): referencia simultánea (el que más cuenta)

**Pregunta.** ¿El alfa1 que calcula el reloj coincide con el que se obtiene fuera del reloj, con la misma carrera, con un procesado offline independiente? Es la comprobación que falta en `docs/VALIDATION.md` y `research/dfa/REPORT.md` (sección 8, "Qué NO está verificado").

### Montaje

Elige una de estas opciones y anota cuál. Cada una responde a una pregunta distinta.

| Opción | Montaje | Qué comprueba | Qué **no** comprueba |
|---|---|---|---|
| **1. Misma banda** (empieza por aquí) | H10 -> reloj por ANT+ (campo en *ANT+ solo*) y H10 -> móvil por BLE (Polar Sensor Logger, HRV Logger o Elite HRV guardando RR) | el cálculo del reloj (puerto `float32`, motor, ventana, puerta) frente a un cálculo offline con **los mismos latidos** | la exactitud de los RR de la banda |
| **2. ECG** | H10 -> reloj por ANT+, y flujo de **ECG** de la H10 (130 Hz) al móvil con Polar Sensor Logger; detección de picos R offline (por ejemplo con Kubios, si lo tienes) y exportar la serie RR | todo lo anterior más la diferencia entre RR de la banda y RR del ECG | otra persona, otra banda, otro tipo de ejercicio |
| **3. ECG clínico** (opcional) | Holter o ECG de verdad, sin la banda | el techo de la comparación | la banda se queda fuera |

La opción 1 no puede demostrar que el alfa1 sea fisiológicamente correcto: solo que reloj y offline calculan lo mismo con los mismos latidos. Para decir algo sobre el ECG hace falta la 2 o la 3.

### Sincronización de relojes

Los dos registros tienen su propio reloj. El script estima el desfase solo, pero necesita estructura que reconocer. Para cada carrera:

- [ ] Pon ambas grabaciones en marcha con la hora del móvil a la vista (foto del reloj y del móvil juntos al empezar). Diferencia de inicio de menos de 10 s.
- [ ] **Marcador de inicio** (después de 2 min de calentamiento, parado o andando): **10 s de respiración profunda y rítmica** (5 s inspirar, 5 s soltar) y a continuación **un salto brusco de FC**: 15 s de zancadas fuertes o 20 sentadillas con salto. La respiración marca una oscilación de 0.1 Hz en los RR y el salto un escalón de FC, ambos reconocibles por la correlación cruzada.
- [ ] **Marcador final**: repite la respiración profunda de 10 s justo antes de parar (sin salto si ya estás cansado).
- [ ] Anota las horas del reloj de cada marcador (anexo A).

### Carreras

| Carrera | Qué hacer | Para qué sirve |
|---|---|---|
| **R1 Z2 estable** (S4) | 25 min a ritmo y FC constantes en zona 2 (alfa1 cerca de 0.75 a 1.0) | sesgo y límites de acuerdo sin cambios de FC; puerta |
| **R2 4 x 4** (S5) | 15 min de calentamiento, 4 x 4 min fuertes con 3 min suaves, 10 min de vuelta a la calma | ventanas `~` (transición), cruces de 0.75 |
| **R3 escalones** (S6) | cinta o llano: 4 min por escalón, +5 lpm cada vez, de unos 120 lpm a la FC en que alfa1 baje de 0.50 o hasta el agotamiento | cruces de 0.75 y 0.50, concordancia de la FC de cruce |
| **R4 banda floja** (S7) | 10 min con los electrodos secos y la banda algo floja, luego 15 min humedeciéndolos y apretando; un tramo con sudor intenso o cambio de postura | artefactos reales: veredictos `rr_flag`, puerta |
| **R5 larga** (S9) | 2 h o más en Z2, con la referencia grabando | tamaño del FIT (d), tiempo (b), deriva de relojes |

### Qué guardar de cada carrera (carpeta `validacion/<fecha>-<carrera>/`)

- [ ] `run.fit` original del reloj (sin recortar). Debe llevar `rr_ticks` (campo 11, ticks exactos de 1/1024 s, en lugar del antiguo `rr_ms`): con él el analizador y `compare_reference.py` reproducen el alfa1 del reloj bit a bit; los archivos de compilaciones anteriores llevan `rr_ms`, redondeado a ms, y solo coinciden hasta unas milésimas.
- [ ] La referencia cruda exportada (RR en ms o s, una por línea, o `tiempo,RR`), y la del ECG cruda si la hay.
- [ ] Ficha de sesión (anexo A): modelo y firmware del reloj, modelo y firmware de la banda, app y versión de la referencia, ajustes del campo (*Sensor*, VT1, VT2, *FIT value when no alpha1*), horas de los marcadores, temperatura, sudor, incidencias.
- [ ] Foto del reloj y el móvil al inicio.
- [ ] El informe `report.md` y `result.json` del script (se generan abajo).

### Ejecutar la comparación

```bash
python3 scripts/compare_reference.py \
    validacion/2026-12-05-R1/run.fit validacion/2026-12-05-R1/ref_rr.csv \
    --out validacion/2026-12-05-R1/report.md \
    --json validacion/2026-12-05-R1/result.json
```

- `--offset-s auto` (por defecto) estima el desfase por correlación cruzada de la FC instantánea y lo afina con la mediana del residuo entre latidos. `--offset-s 7.5` fuerza un valor: tiempo de la referencia = tiempo del reloj + desfase, en segundos (el desfase estimado sale en el informe).
- Si el informe dice `Quality: weak` o `C0` falla, comprueba primero los marcadores: introduce el desfase a mano con `--offset-s` según las horas que anotaste, y repite.
- El script acepta la referencia como un RR por línea (ms o s se detectan solos) o con columnas `tiempo,RR` y cabecera (por ejemplo `Time (s),RR (ms)`), separadas por coma, punto y coma o tabulador. Si tu app exporta otra cosa, conviértela con una línea de Python o `awk`.
- Si el FIT lleva `rr_ticks` (compilaciones nuevas) el script lo usa (`ticks * 1000 / 1024`, el RR exacto que vio el reloj); si no, lee `rr_ms` (grabaciones anteriores, redondeado a ms).
- Autocomprobación del script: `python3 -B tests/test_compare_reference.py` (19 pruebas con datos sintéticos; no valida fisiología).

### Qué calcula el script

1. **Alineación.** Desfase y calidad (`good` / `weak`: pico de correlación y porcentaje de latidos del reloj que caen a menos de 150 ms de un latido de la referencia).
2. **Alfa1.** Cada 5 s, el alfa1 del reloj (campo `alpha1` del FIT) frente al alfa1 de la referencia calculado offline en `float64` (`research/dfa/dfa_ref.py`, ventana de 120 s, *smoothness priors* con lambda 500): con una corrección **offline estilo Lipponen-Tarvainen** (reimplementación, **no es Kubios**; referencia principal) y con el corrector **causal** de `SPEC.md` (diagnóstico). Solo ventanas donde ambos son válidos y no transitorios: n, sesgo, DE de la diferencia, límites de acuerdo al 95 % (Bland-Altman), RMSE, Pearson y Spearman.
3. **Puerta.** Matriz de confusión reloj válido / referencia válida (puerta de la referencia LT: artefactos < 5 %, el límite usual offline; la del reloj y la causal: < 3 %).
4. **Veredictos por latido.** `rr_flag` del reloj frente al detector offline LT y frente al corrector causal en `float64`, sobre latidos emparejados uno a uno: TP, FP, FN, precisión y recall estrictos y con tolerancia de ±1 latido.
5. **Cruces de umbral.** Instantes en que alfa1 baja de 0.75 y de 0.50 (3 puntos consecutivos por debajo, tras estar 0.02 por encima), emparejados entre reloj y referencia: diferencia de tiempo y de FC en el cruce.
6. **Criterios de aceptación** (sección 8) con PASS / FAIL / N/A y la frase de que pasar no valida la fisiología.

## 7b. Experimento (h): Edge en bicicleta (versión 1.1.0)

Hay una salida real en un Edge 540 (firmware 31.76, potenciómetro Favero, 50
min en interior, 3 x 10' SST; resultados en `docs/EDGE_BIKE.md`). Es una sola
salida en un solo dispositivo: el simulador solo demuestra que compila, que los
cálculos son correctos y que las pantallas se dibujan, y quedan abiertos, por
ejemplo, la coexistencia ANT+ con el emparejamiento nativo del Edge y la
comparación con ECG o Kubios. Otra salida con un Edge y banda de pecho (o 540 +
840 si hay dos) cierra lo siguiente. Anota el modelo y el firmware del Edge.

1. **Perfil.** Con `Modo de métricas = Auto`, ¿muestra el campo el juego de
   bici en el perfil de ciclismo (y de e-bike) y el de carrera en el de correr?
   Si no, prueba `Bici` forzado y anota qué devuelve el Edge (el campo no puede
   leer `Activity.getProfileInfo()` en todos los modelos).
2. **Potencia.** Compara la potencia a 3 s del campo con la del propio Edge en
   un campo nativo de la misma pantalla durante un tramo estable y uno con
   arrancadas: deben coincidir salvo ±1 W. Con `Promedio de potencia = 1/3/5/10/30`.
3. **Vuelta.** Pulsa lap varias veces: la potencia de vuelta debe coincidir con
   la «Pot. vuelta» nativa (promedio con ceros), y el α1 de vuelta no debe
   mostrar valor en los primeros 120 s de cada vuelta.
4. **α1 de N minutos.** Con `Promedio de α1 = 2/3/4`, ¿sigue al α1 en vivo con
   retraso y sin saltos? Debe mostrar `--` hasta tener 3 evaluaciones.
5. **Radios.** ¿Coexiste la lectura de RR por ANT+ o BLE con el sensor de
   potencia y con el HR que el Edge ya usa? Anota si se pierden latidos o
   potencia cuando el campo está activo; mira los GAP del FIT.
6. **Memoria y tiempo.** Con el Edge ya cargado de campos nativos, ¿hay
   errores de memoria o aviso del *watchdog*? (Mismo método que el
   experimento (b).)
7. **Diseños.** Captura 1, 2, 3 y 6 campos por pantalla y compáralos con
   `docs/EDGE_BIKE.md`.
8. **FIT.** Sube el FIT al Lab: la potencia, la NP, las vueltas y los umbrales
   en vatios (con IC) deben coincidir con lo que muestra Garmin Connect.
9. **Referencia (g) en bici.** El mismo montaje que el experimento (g), pero en
   rodillo o carretera estable (el α1 es sensible a transiciones fuertes de
   esfuerzo, así que los tramos escalonados de 5 a 10 min son los útiles).
   Sin esta referencia (ECG o una banda validada), el α1 del campo en bici
   sigue sin estar validado y la ficha no debe decir lo contrario.

## 8. Criterios de aceptación (fijados antes de los datos)

Se evalúan por carrera sobre la referencia **offline** (LT), salvo C4. Las cifras son las constantes `CRITERIA` de `scripts/compare_reference.py`. Son propuestas razonadas, no derivadas de datos reales: parten de `research/dfa/REPORT.md` (DE de una ventana de 120 s ≈ 0.064, de modo que 1.96 x DE ≈ 0.125 para C2; sesgo del corrector causal frente a la serie limpia entre +0.001 y +0.015 con 0 a 8 % de artefactos sintéticos para C1; escalón de 5 lpm de la carrera R3 para C6). Se pueden endurecer, no relajar, tras ver los datos.

| Id | Criterio | Umbral | Nota |
|---|---|---|---|
| C0 | latidos del reloj emparejados con la referencia tras alinear (150 ms) | >= 90 % | condición previa; si falla, el resto no es interpretable |
| C1 | sesgo de alfa1 (reloj - referencia) en ventanas válidas y no transitorias | abs(sesgo) <= 0.05 | exige >= 30 ventanas emparejadas |
| C2 | semianchura de los límites de acuerdo (1.96 x DE de la diferencia) | <= 0.15 | exige >= 30 ventanas |
| C3 | Pearson r reloj - referencia | >= 0.70 | solo si la DE de la referencia es >= 0.10 (si no hay rango de alfa1, la correlación no dice nada) |
| C4 | concordancia de la puerta (reloj válido / referencia válida) | >= 80 % con LT y >= 95 % con el corrector causal | la tasa de "falsa aceptación" se informa, no se juzga: el detector LT marca algunos latidos limpios (`REPORT.md` 5.2) |
| C5 | recall de los latidos que LT marca y que se desvían más del 15 % de sus vecinos, por los veredictos del reloj (tolerancia ±1 latido) | >= 80 % | exige >= 20 latidos así; el 15 % es el suelo de tolerancia del reloj (`TAU_MIN`): lo que está por debajo, por diseño no se detecta |
| C6 | FC en el cruce de 0.75 y de 0.50: mediana de la diferencia reloj - referencia | <= 5 lpm (un escalón de la R3) | si no hay cruce en ninguno, N/A; si hay en uno solo, FAIL |

Una carrera **pasa** si ningún criterio evaluado da FAIL y C0, C1 y C2 se pudieron evaluar. N/A no es una prueba a favor.

### Criterios sobre el conjunto de carreras

- La opción de montaje, el modelo de reloj y banda y las condiciones deben figurar en cada informe.
- **Nivel B** (misma banda): R1, R2 y R3 pasan, y ninguna carrera tiene abs(sesgo) > 0.10.
- **Nivel C** (referencia de ECG): R1 a R4 con ECG, todas pasan; R4 con cobertura de artefactos reales (al menos 20 latidos marcados por LT con desviación > 15 % entre las carreras).
- **Nivel D** (comparación con Kubios): igual que C, con la serie RR de Kubios (HRV Scientific con ECG) como referencia, y como mínimo 3 personas distintas (no solo el autor).

## 9. Qué se puede decir según el resultado

| Resultado | Se puede decir (ficha de la tienda, `README.md`, `CHANGELOG.md`) | No se puede decir |
|---|---|---|
| Sin datos reales o C0 falla | El texto actual: bit a bit con la referencia `float32`, 30 pruebas en el simulador, datos sintéticos; sin validar con ECG ni Kubios | cualquier frase de concordancia |
| **Nivel B** | "En N carreras de un atleta, el alfa1 del reloj coincide con un cálculo offline en `float64` con los mismos latidos de la banda (sesgo X, límites de acuerdo +-Y)". Es una comprobación del cálculo con latidos reales | "validado", "exacto", "equivalente a Kubios", "validado con ECG" |
| **Nivel C** | "En N sesiones de un atleta, alfa1 coincide con una reimplementación offline estilo Lipponen-Tarvainen sobre RR de ECG (sesgo X, límites +-Y); los cruces de 0.75 y 0.50 coinciden con una diferencia de FC de Z lpm". Beta con una sola persona | "equivalente a Kubios", "validado fisiológicamente", "de grado de investigación", "valida VT1/VT2" |
| **Nivel D** | "Comparado con Kubios HRV (ECG) en N atletas: sesgo X, límites +-Y" | "estándar de oro", "diagnóstico" |
| Cualquier criterio da FAIL | Se documenta cuál y en qué carrera (`CHANGELOG.md`), se mantiene la redacción prudente de la ficha, y se corrige o se limita el rango de uso | nada que contradiga el FAIL |

**Nunca**, con ninguna de estas cargas de prueba:

- Que el umbral de 0.75 sea el VT1 de una persona concreta: eso necesita intercambio de gases o lactato como referencia, que este protocolo no incluye.
- Que el campo sea un dispositivo médico o sirva para diagnóstico.
- Comparaciones de superioridad con otras apps o campos (no se ha medido ninguna).
- "Nunca muestra un número falso": los ectópicos del 10 al 15 % no se detectan (`REPORT.md`, 5.4), y la puerta no atrapa lo que el detector no ve.

## 10. Límites del propio método

- **n = 1.** Una persona y un reloj. Las ventanas de 5 s se solapan al 96 %: los N pares del informe no son independientes; el informe estima cuántas ventanas de 120 s sin solape equivalen (`n_independent_windows_approx`).
- **La referencia LT es una reimplementación** de NeuroKit2, no Kubios; no se abrió el artículo original (`REPORT.md`). Que `mu = 500^2` sea lo que usa Kubios sigue **(verificar)**. Si pasas una serie RR ya corregida por Kubios, el script la corrige otra vez: marcará poco, y es lo esperado.
- **Latencia del reloj.** El alfa1 que escribe el campo llega con retraso por diseño (5 latidos de espera para los veredictos y una evaluación cada 10 s, unos 2 a 12 s). El script no lo compensa: se suma a la diferencia de tiempo de los cruces.
- **Con la misma banda** (opción 1) las dos series de latidos son iguales y el sesgo medio solo mide el cálculo.
- Con una referencia de ECG, un latido que difiere más de 150 ms entre banda y ECG no se empareja; si C0 baja, anota la causa.
- Pasar las pruebas del propio script (`tests/test_compare_reference.py`) solo demuestra que el código compara lo que dice comparar, con datos sintéticos.

## 11. Después de la jornada

- [ ] Rellenar las tablas de las secciones 1 a 6 y guardar `validacion/<fecha>-*/`.
- [ ] Actualizar `docs/VALIDATION.md` (sección 7) y `README.md` ("Not verified") con cada punto cerrado, y `CHANGELOG.md`.
- [ ] Revisar la ficha de la tienda (`store/<versión>/description_en.txt`, `store/<versión>/description_es.txt`, `docs/STORE_LISTING.md`) con la tabla de la sección 9 y regenerar las imágenes si cambia el texto.
- [ ] Si el resultado permite reforzar la redacción de la ficha (`store/UPLOAD_GUIDE.md`), hacerlo solo con la frase de la tabla que corresponda.

## Anexo A. Ficha de sesión

| Campo | Valor |
|---|---|
| fecha, carrera (R1..R5, S1..S9) | |
| reloj (modelo, firmware), versión del campo (release/debug) | |
| banda (modelo, firmware), batería | |
| opción de montaje (1, 2, 3) y app de referencia (versión) | |
| ajustes: *Sensor*, VT1, VT2, *FIT value when no alpha1*, *writeFitRr*, *Registro de datos* | |
| hora del reloj y del móvil al empezar (foto) | |
| horas de los marcadores (inicio: respiración + salto; fin: respiración) | |
| pausas, autopausas, vueltas (horas) | |
| temperatura, sudor, tipo de banda (humedecida, floja) | |
| incidencias | |

## Anexo B. Fragmentos de ayuda

**1. Latidos y alfa1 válidos por minuto** (detecta huecos, otra pantalla, pérdida con grabación *Inteligente*):

```bash
python3 - run.fit <<'EOF'
import sys
sys.path.insert(0, "scripts")
import numpy as np, compare_reference as C
w = C.read_watch_fit(sys.argv[1])
t = w.beat_t
for m in range(int(t[-1] // 60) + 1):
    n = int(((t >= 60 * m) & (t < 60 * m + 60)).sum())
    a = w.a1[(w.a1_t >= 60 * m) & (w.a1_t < 60 * m + 60)]
    print(f"min {m:3d}: latidos {n:3d}  alfa1 valido {int(np.isfinite(a).sum()):2d}/60")
EOF
```

(El eje de tiempo de los latidos es la suma acumulada de los RR; tras una pausa se vuelve a anclar a los `timestamp`. Con 150 lpm salen unos 150 latidos por minuto.)

**2. Marcadores `GAP` y saltos de `timestamp`** (pausas, autopausa):

```bash
python3 - run.fit <<'EOF'
import sys, fitdecode
prev = None
with fitdecode.FitReader(sys.argv[1]) as r:
    for fr in r:
        if fr.frame_type != fitdecode.FIT_FRAME_DATAMESG or fr.name != "record":
            continue
        d = {f.name: f.value for f in fr.fields}
        ts = d.get("timestamp")
        jump = (ts - prev).total_seconds() if prev else 0
        flags = list(d.get("rr_flag") or [])
        rr = d.get("rr_ticks") or d.get("rr_ms") or []   # rr_ms: compilaciones antiguas
        if 6 in flags or jump > 2:
            print(ts, f"salto={jump:.0f}s", "rr", list(rr), "rr_flag", flags)
        prev = ts
EOF
```

Cada pausa debe aparecer una vez con `rr[0] = 0` (`rr_ticks` o `rr_ms`) y `rr_flag[0] = 6` y un salto igual a su duración.
