# SPEC: canal DFA alpha1 de TrueAlpha1 (versión 0.1.0 del algoritmo)

Especificación mecánica para portar a Monkey C línea a línea. La referencia ejecutable es `dfa_f32.py` (puerto
`float32` independiente, objetivo bit a bit para Monkey C) y `dfa_ref.py` (referencia `float64`). Las cifras que
justifican cada constante están en `REPORT.md`; este documento solo dice **qué** calcular y **en qué orden**.

## 0. Convenciones

- `Float` = IEEE-754 binary32 (el `Float` de Monkey C). Cada operación aritmética redondea a `Float` (no hay FMA en el
  puerto de referencia; si el compilador de Monkey C fusionara multiplicación y suma, el resultado dejaría de ser bit a
  bit: verificar con los vectores). `Number` = entero de 32 bits.
- Las expresiones se evalúan **exactamente** en el orden y agrupación escritos: `(a * b) / c` no es `a * (b / c)`.
  Las sumas acumuladas son secuenciales, índice creciente, salvo donde se indica lo contrario.
- Literales: `1.0f`, `0.5f`, etc. Todas las constantes de la sección 2 son exactamente representables en `Float` salvo
  las marcadas con su valor hexadecimal.
- Unidades: RR en milisegundos (`Float`), porcentajes en %, tiempos de ventana en ms de RR corregido.
- `floor(x)` sobre `Float` positivo: `x.toNumber()` trunca hacia cero y es equivalente (todos los argumentos son > 0).

## 1. Interfaz

| Llamada | Cuándo | Efecto |
|---|---|---|
| `addBeat(rrMs as Float)` | por cada RR recibido de la banda, en orden | sección 4 |
| `markGap(gapMs)` | `gapMs` = duración medida del hueco en ms, o `-1` si se desconoce. (a) el receptor ANT+ notifica hueco (`onAntBeatGap`): su duración medida; (b) no llega ningún latido durante más de `GAP_S = 3 s` de reloj: `gapMs` al volver el latido si `gapMs <= G_SOFT_MS`, o `-1` en cuanto pasen `G_SOFT_MS` sin latidos; (c) cambio o reconexión de sensor y (d) inicio de actividad: `-1`. `markGap()` sin argumento es `markGap(-1)` | secciones 4.6 y 4.6.1 |
| `startEvaluation()` | cada `EVAL_PERIOD_S = 5 s` (contador de llamadas a `compute()`) | toma la instantánea (sección 6, fase P0) |
| `stepEvaluation()` | una vez por `compute()` mientras haya evaluación en curso | ejecuta la siguiente fase P1..P4 (sección 8) |

Entrada desde los receptores de TrueHRV: `rrMs = (ticks.toFloat() * 1000.0f) / 1024.0f` (exacto en `Float` para
`ticks < 16777`). Los vectores dan `rr_ticks` y `rr_ms`; ambos deben coincidir.

Salida de cada evaluación: `(show, alpha1, reason, n, artPct, transitional)`. `reason` en `{ok, warmup, few_beats,
artifacts, burst, degenerate, gaps}` (`gaps`: la ventana contiene uniones de huecos cortos que no se pueden evaluar, 4.6.1). Si `show == false` la pantalla muestra `--`. El valor mostrado es el de la última
evaluación completada. `transitional` (sección 5.1) **no oculta** el valor: lo califica (marcador en pantalla) y se
escribe como booleano por registro en el FIT; solo tiene significado cuando `show == true`.

**Rango de uso evaluado.** El detector (sección 4) y la puerta (sección 5) se ajustaron y evaluaron solo con FC media de
carrera: 110–185 lpm en desarrollo, 100–195 lpm en *held-out* y 100–190 lpm en el estudio de cambios de FC
(`REPORT.md`, sección 5). Por debajo de ~100 lpm (calentamiento, caminar, pausas) no está validado: en los registros
reales en reposo (FC media 46–50 lpm, RSA con DE ≈ 8 % del RR) el detector marcó en falso hasta 18 de 86 latidos limpios.
Esas ventanas superan el 3 % de artefactos y el campo muestra `--`, lo cual es aceptable pero significa que **el campo
puede quedarse en `--` por debajo de ese rango**. Los latidos ectópicos con prematuridad del 10–15 %, que quedan dentro de
`TAU_MIN = 0.15`, se detectan desde esta versión con la regla del par compensado (sección 4.4.1; sensibilidad 83 % en
*held-out*, `results/ectopic.txt`); por debajo de ~8 % de prematuridad siguen sin detectarse. Con FC < ~100 lpm y RSA fuerte
(amplitud > ~8 % del RR) el detector sigue sobrecorrigiendo: la apertura del suelo a FC baja (sección 4.4.2) está
implementada pero **desactivada** (`REPORT.md`, secciones 5.8 y 5.10: pasa la prueba de bloqueo armónico con la lógica actual de 4.5, pero falta repetir su *held-out*).

## 2. Constantes

| Nombre | Valor | Uso |
|---|---:|---|
| `K` | `11` | latidos de referencia (mediana / MAD) |
| `TAU_MIN` | `0.15f` (`0x3e19999a`) | suelo de tolerancia relativa para latido normal |
| `TAU_MATCH_MIN` | `0.04f` (`0x3d23d70a`) | suelo de tolerancia para reconstrucción por sumas |
| `TAU_MAX` | `0.30f` (`0x3e99999a`) | techo de ambas tolerancias |
| `PAIR_ENABLED` | `true` | activa la regla del par compensado corto-largo (4.4.1) |
| `TAU_DIP` | `0.08f` (`0x3da3d70a`) | suelo de la tolerancia de «caída» de esa regla (mismo valor que `TAU_PREV`) |
| `LOWHR_ENABLED` | **`false`** | apertura del suelo `TAU_MIN` a FC baja (4.4.2): implementada y validada fuera de muestra, **desactivada por defecto** |
| `SOFT_GAP_ENABLED` | **`true`** | hueco corto (4.6.1): un hueco de hasta `G_SOFT_MS` conserva la ventana; la ventana que contiene la unión se publica con `transitional = true`. Con `false`, todo hueco es el reinicio duro de 4.6 |
| `G_SOFT_MS` | `6000` | ms: un hueco de esta duración o menos se conserva como unión |
| `JMAX` | `3` | uniones máximas en una ventana; con más, `reason = gaps` |
| `VALID_NUM`, `VALID_DEN` | `5`, `6` | por escala deben quedar al menos `VALID_NUM/VALID_DEN` de las cajas de la rejilla, si no `reason = gaps` |
| `JUNC` | `0x80` | bit 7 del byte de bandera por latido corregido: «este latido sigue a un hueco»; `0x7F` extrae el código de la marca |
| `M_LOW` | `600.0f` | ms: el suelo empieza a abrirse cuando la mediana `m` supera este valor (FC < 100 lpm) |
| `M_SPAN` | `300.0f` | ms: el suelo está del todo abierto cuando `m >= M_LOW + M_SPAN` (FC <= 67 lpm) |
| `TAU_OPEN` | `0.10f` (`0x3dcccccd`) | incremento máximo del suelo (`TAU_MIN + TAU_OPEN = 0.25`) |
| `MAD_K` | `3.0f` | tolerancia = `MAD_K * MAD / mediana` |
| `TAU_SEED` | `0.25f` | tolerancia mientras la referencia tiene `< K` valores |
| `TAU_PREV` | `0.08f` (`0x3da3d70a`) | vía de tendencia: distancia máxima al último latido normal |
| `TAU_WIDE` | `0.30f` (`0x3e99999a`) | vía de tendencia: distancia máxima a la mediana |
| `RR_MIN`, `RR_MAX` | `240.0f`, `2000.0f` | límites fisiológicos duros (ms) |
| `KMAX` | `5` | máximo de latidos reconstruidos de un tramo |
| `LOOK` | `5` | latidos de anticipación (latencia de salida = 5 latidos) |
| `SEED_N` | `3` | latidos de referencia mínimos para usar la mediana |
| `RESEED_N` | `6` | atípicos seguidos que vacían la referencia |
| `W_MS` | `120000.0f` | ventana de análisis (ms de RR corregido) |
| `CAP` | `480` | capacidad del anillo de latidos corregidos (240 lpm × 120 s) |
| `N_MIN` | `100` | latidos mínimos en la ventana |
| `ART_MAX_PCT` | `3.0f` | se muestra solo si `artPct < 3.0` |
| `RUN_MAX` | `9` | se muestra solo si la racha máxima de latidos marcados `<= 9` |
| `TRANS_BLOCK_MS` | `10000.0f` | marcador de transición: bloques de 10 s de RR corregido |
| `TRANS_HALF_MS` | `5000.0f` | el último bloque parcial cuenta si dura `>= 5 s` |
| `TRANS_REL` | `0.10f` (`0x3dcccccd`) | transición si `max - min` de la FC por bloque `>= 0.10 *` FC media |
| `MU` | `250000.0f` | `lambda^2`, `lambda = 500` (smoothness priors) |
| `MS_MIN` | `1.0e-6f` (`0x358637bd`) | `F^2(n)` mínimo; por debajo, ventana degenerada |
| `A_END`, `A_NEAR`, `A_MID` | `250001.0f`, `1250001.0f`, `1500001.0f` | diagonal de `I + MU*D2'D2` |
| `B_END`, `B_MID` | `-500000.0f`, `-1000000.0f` | primera subdiagonal |
| `SCALES` | `4, 5, ..., 16` | 13 escalas de caja |

Tabla `W[n]` (pesos de la pendiente por mínimos cuadrados, `W[n] = (ln n - media) / sum (ln n - media)^2`, calculados en
`float64` y redondeados una vez a `Float`; usar los hexadecimales), `SXX[n] = n(n^2-1)/12` y `HALF[n] = (n-1)/2` (exactos):

| n | `W[n]` | hex | `SXX[n]` | `HALF[n]` |
|---:|---:|---|---:|---:|
| 4 | -0.36419812 | `0xbeba782d` | 5.0 | 1.5 |
| 5 | -0.26689997 | `0xbe88a71d` | 10.0 | 2.0 |
| 6 | -0.18740159 | `0xbe3fe634` | 17.5 | 2.5 |
| 7 | -0.12018666 | `0xbdf6246d` | 28.0 | 3.0 |
| 8 | -0.06196245 | `0xbd7dcc57` | 42.0 | 3.5 |
| 9 | -0.01060505 | `0xbc2dc0d1` | 60.0 | 4.0 |
| 10 | 0.03533570 | `0x3d10bc2c` | 82.5 | 4.5 |
| 11 | 0.07689417 | `0x3d9d7ab1` | 110.0 | 5.0 |
| 12 | 0.11483409 | `0x3deb2e22` | 143.0 | 5.5 |
| 13 | 0.14973542 | `0x3e19543e` | 182.0 | 6.0 |
| 14 | 0.18204901 | `0x3e3a6b0e` | 227.5 | 6.5 |
| 15 | 0.21213225 | `0x3e593932` | 280.0 | 7.0 |
| 16 | 0.24027322 | `0x3e760a2f` | 340.0 | 7.5 |

Códigos de marca por latido (bruto y corregido): `OK = 0`, `MISSED = 1` (un intervalo dividido en `k >= 2`), `EXTRA = 2`
(varios intervalos fusionados), `ECTOPIC = 3` (mismo número de latidos, redistribuidos), `OUTLIER = 4` (sustituido por la
mediana o conservado sin referencia), `DROPPED = 5` (latido bruto pendiente descartado por `markGap()`; solo bruto).

## 3. Estado (todo preasignado; ninguna asignación por latido ni por evaluación)

| Variable | Tipo | Tamaño |
|---|---|---:|
| `ref[K]`, `refN`, `refHead` | `Float[]`, `Number` | 11 |
| `sortBuf[K]` | `Float[]` | 11 |
| `pend[LOOK+1]`, `pendN` | `Float[]`, `Number` | 6 |
| `prev` | `Float` o `null` | 1 |
| `outRun` | `Number` | 1 |
| `ring[CAP]`, `ringFlag[CAP]`, `ringHead`, `ringN` | `Float[]`, `ByteArray` | 480 + 480 |
| `elapsed`, `full` | `Float`, `Boolean` | 1 |
| `x[CAP]` (instantánea / perfil), `d[CAP]`, `l1[CAP]`, `u[CAP]` | `Float[]` | 4 × 480 |
| fase de evaluación, `n`, `nf`, `run`, acumulador `accAlpha` | `Number`, `Float` | |
| marcador (solo durante P0): `bt`, `tt`, `hi`, `lo` (`Float`); `bc`, `tc` (`Number`); `transitional` (`Boolean`) | | 7 |

Las reglas 4.4.1 y 4.4.2 **no añaden estado persistente** (solo locales de `classify()`: `td`, `r1`, `v`, `u`, `floor`).
El hueco corto de 4.6.1 añade `juncPending` (`Boolean`), `junc[JMAX]` (`Number[3]`, solo durante una evaluación), `jn`
(`Number`) y `jover` (`Boolean`), y usa el bit 7 de `ringFlag` (el `ByteArray` existente, sin array nuevo): 3 enteros, 2
booleanos y un bit por latido; sin asignación.

## 4. Proceso por latido

### 4.1 `median(buf, cnt)` (usada con `ref` y con desviaciones)

Ordenación por inserción ascendente de `buf[0..cnt-1]` en `sortBuf` (comparación `>` estricta para desplazar). Si `cnt`
es impar, `sortBuf[cnt/2]`; si es par, `(sortBuf[cnt/2-1] + sortBuf[cnt/2]) * 0.5f`.

### 4.2 `tol(m, floor)`

```
if (refN < K) { return TAU_SEED; }
for i in 0..refN-1: dev[i] = abs(ref[i] - m)
mad = median(dev, refN)
t = (MAD_K * mad) / m
if (t < floor) { t = floor; }
if (t > TAU_MAX) { t = TAU_MAX; }
return t
```

`tol` se llama tres veces por latido (`TAU_MIN`/suelo abierto, `TAU_MATCH_MIN`, `TAU_DIP`) con el mismo `ref` y la misma
`m`; la MAD (`mad`) es idéntica en las tres, así que una implementación puede calcularla una sola vez por `classify()`
sin cambiar ningún bit del resultado.

### 4.3 `addBeat(r)`

```
pend[pendN] = r; pendN += 1
while (pendN >= LOOK + 1) { classify(); }
```

### 4.4 `classify()` (procesa la cabeza `r0 = pend[0]`)

```
r0 = pend[0]
if (refN < SEED_N) {                                   // siembra
    g = min(pendN, SEED_N)
    gm = median(pend, g)
    ok = true
    for j in 0..g-1:
        v = pend[j]
        if (v < RR_MIN or v > RR_MAX) { ok = false; }
        if (abs(v - gm) > TAU_SEED * gm) { ok = false; }
    if (ok) { prev = r0; accept(1, r0, 1, OK); } else { outlier(null); }
    return
}
m  = median(ref, refN)
floor = TAU_MIN
if (LOWHR_ENABLED and m > M_LOW) {                      // apertura a FC baja (4.4.2)
    u = (m - M_LOW) / M_SPAN;  if (u > 1.0f) { u = 1.0f; }
    floor = TAU_MIN + (TAU_OPEN * u)
}
t  = tol(m, floor);           tm = tol(m, TAU_MATCH_MIN)
lo = (1.0f - t) * m;          hi = (1.0f + t) * m
mlo = (1.0f - tm) * m;        mhi = (1.0f + tm) * m
if (PAIR_ENABLED and pendN >= 2) {                      // par compensado (4.4.1)
    td = tol(m, TAU_DIP);     r1 = pend[1]
    if (r0 < (1.0f - td) * m and r1 > (1.0f + td) * m) {
        v = (r0 + r1) / 2.0f
        if (v >= mlo and v <= mhi) { accept(2, v, 2, ECTOPIC); return }
    }
}
ok = (r0 >= lo and r0 <= hi)
if (!ok and prev != null) {
    ok = (abs(r0 - prev) <= TAU_PREV * prev) and (abs(r0 - m) <= TAU_WIDE * m)
}
if (ok and r0 >= RR_MIN and r0 <= RR_MAX) { prev = r0; accept(1, r0, 1, OK); return; }
acc = 0.0f                                              // reconstrucción por sumas
for j in 0..min(pendN, LOOK+1)-1:
    acc = acc + pend[j]
    k = floor((acc / m) + 0.5f)
    if (k < 1 or k > KMAX or (j == 0 and k < 2)) { continue; }
    v = acc / k.toFloat()
    if (v >= mlo and v <= mhi) {
        flag = (j == 0) ? MISSED : (k < j+1) ? EXTRA : (k == j+1) ? ECTOPIC : MISSED
        accept(j + 1, v, k, flag); return
    }
outlier(m)
```

`abs(a - b)` calcula primero la resta en `Float`. Las comparaciones `TAU_PREV * prev` y `TAU_SEED * gm` calculan el
producto en `Float` y comparan.

### 4.4.1 Par compensado corto-largo (ectópicos leves)

Resuelve el punto ciego de los ectópicos con prematuridad del 10-15 %, que caen dentro de `TAU_MIN` y pasaban como
latidos normales. Se evalúa **antes** del test normal, con la misma `m`, `mlo` y `mhi` de `classify()` y sin tocar
`TAU_MIN`:

- `td = tol(m, TAU_DIP)`: misma tolerancia basada en MAD que el test normal (la MAD crece con la variabilidad, así que la
  regla se desactiva sola en series ruidosas) con suelo `TAU_DIP = 0.08`. Mientras `refN < K`, `tol` devuelve `TAU_SEED`
  (0.25): no hay regla efectiva durante la siembra.
- Se dispara si `r0 < (1.0f - td) * m` **y** `r1 > (1.0f + td) * m` (comparaciones estrictas; `r1 = pend[1]`; requiere
  `pendN >= 2`, siempre cierto con `addBeat` porque `classify()` solo corre con `pendN >= LOOK + 1`) **y**
  `v = (r0 + r1) / 2.0f` cumple `v >= mlo and v <= mhi` (la pareja conserva el periodo: `|r0 + r1 - 2m| <= tm * 2m`).
- Efecto: `accept(2, v, 2, ECTOPIC)`: los dos latidos brutos quedan `ECTOPIC`, se emiten dos latidos corregidos de valor `v`
  (suma conservada), entran en `ref` (dos `refPush(v)`, sección 4.5) y cuentan para `outRun` como cualquier latido no
  `OK`. `prev` no cambia.
- Los ectópicos grandes (> `t`) producen exactamente la misma salida que la reconstrucción por sumas con `j = 1`, `k = 2`
  (misma `v`, misma marca); la regla solo cambia el resultado cuando el par está dentro de la tolerancia normal o cuando la
  vía de tendencia habría aceptado el latido corto.
- No hay estado nuevo: `td`, `r1` y `v` son locales; el coste es una `tol` adicional (una MAD más: la MAD se puede calcular
  una sola vez por llamada a `classify()` y reutilizar para `t`, `tm` y `td`; el resultado es idéntico bit a bit).
- Las series limpias en las que la regla no se dispara producen una salida idéntica bit a bit a la versión sin regla.

### 4.4.2 Apertura del suelo a FC baja (implementada, **desactivada**: `LOWHR_ENABLED = false`)

Con `LOWHR_ENABLED = true` el suelo de la tolerancia normal pasa de `TAU_MIN` a
`TAU_MIN + TAU_OPEN * u`, con `u = min((m - M_LOW) / M_SPAN, 1.0f)` y solo cuando `m > M_LOW` (en caso contrario el suelo
es `TAU_MIN` y el resultado es idéntico bit a bit al de la regla desactivada). `u` y `floor` son locales. `tm` (suelo
`TAU_MATCH_MIN`) y `td` (suelo `TAU_DIP`) no cambian. No hay estado nuevo. Orden de operaciones, en `Float`:
`d = m - M_LOW; u = d / M_SPAN; if (u > 1.0f) { u = 1.0f; } floor = TAU_MIN + (TAU_OPEN * u)`; `floor <= 0.25 < TAU_MAX`.

**Por qué está desactivada.** En el *held-out* B (semillas nuevas, 55-110 lpm) la regla sube el porcentaje de ventanas
mostradas y baja las falsas alarmas sin perder sensibilidad (`results/lowhr.txt`), pero rompe la prueba existente de
bloqueo armónico `tests/test_dfa.py` («strong 53 bpm RSA», amplitud RSA 22 % a 6 s de periodo): el detector entra en un
régimen estable con ~45 % de latidos marcados y la puerta muestra `--` (el estado sin la regla se recupera a los ~150
latidos). Esto era así con los reconstruidos fuera de `ref`; con la lógica actual de `accept()` (sección 4.5: los
reconstruidos `ECTOPIC` entran en `ref`) la prueba **pasa también con la apertura activa** en `float64` y en `float32`
(`tests/test_dfa.py`, `REPORT.md` 5.10), pero su evaluación *held-out* (sección 5.8 del informe) no se ha repetido con esa
lógica. Por eso el puerto Monkey C **no debe activarla** todavía (trabajo futuro). Se incluye para que un puerto o un
cambio posterior pueda activarla; los vectores 21 y 22 se grabaron con la regla activa (`config.LOWHR_ENABLED = true` en
el JSON) y el 23 es la misma serie con la configuración por defecto.

### 4.5 `accept(c, v, k, flag)` y `outlier(m)`

```
accept(c, v, k, flag):
    marcar los c latidos brutos pend[0..c-1] con flag; quitar c elementos de la cabeza de pend
    repetir k veces: appendOut(v, flag)
    si (flag == OK): refPush(v); outRun = 0
    si no:
        si (flag == ECTOPIC): repetir k veces: refPush(v)      // antes del posible reinicio
        outRun += 1; si (outRun >= RESEED_N) { refN = 0; refHead = 0; outRun = 0; }
outlier(m):
    outRun += 1
    if (outRun >= RESEED_N) { refN = 0; refHead = 0; outRun = 0; }
    value = (m == null) ? pend[0] : m
    marcar pend[0] como OUTLIER; quitar 1 elemento de pend
    appendOut(value, OUTLIER)                 // sin refPush
refPush(v): ref[refHead] = v; refHead = (refHead + 1) % K; if (refN < K) { refN += 1; }
appendOut(v, flag):
    ring[ringHead] = v; ringFlag[ringHead] = flag; ringHead = (ringHead + 1) % CAP
    if (ringN < CAP) { ringN += 1; }
    if (!full) { elapsed = elapsed + v; if (elapsed >= W_MS) { full = true; } }
```

`prev` solo cambia en la aceptación como `OK` (y en `markGap`). Todos los latidos no `OK` (reconstruidos y `outlier`) cuentan hacia `outRun` (un `OK` lo pone a 0): `RESEED_N` seguidos vacían `ref`. Solo entran en `ref` los `OK` y las reconstrucciones `ECTOPIC` (mismo número de latidos; el valor `v` cae dentro de la banda de sumas `[mlo, mhi]`, a menos de `tm <= t` de la mediana, la misma banda de un latido normal, de modo que no pueden arrastrar `ref` a un armónico); las reconstrucciones `MISSED` y `EXTRA` (que cambian el número de latidos) y los `OUTLIER` **no** entran en `ref`, para que la referencia no pueda quedar enganchada en un armónico (`2x` o `1/2x` RR: `tests/test_dfa.py`, «no harmonic lock»). Si el reinicio se dispara con un `ECTOPIC`, los `refPush` van primero y `ref` queda vacío. No hay estado ni constantes nuevos. La reconstrucción conserva la suma de los RR consumidos (eje temporal intacto) salvo `outlier(m)`, que sustituye un valor por la mediana.

### 4.6 `markGap(gapMs)`

Marca los `pendN` latidos pendientes como `DROPPED` (en cualquier caso). Si `SOFT_GAP_ENABLED`, `0 <= gapMs <= G_SOFT_MS` y
`ringN > 0`, es un hueco corto (4.6.1). En cualquier otro caso (`gapMs < 0`, `gapMs > G_SOFT_MS`, anillo vacío o modo
desactivado) es el **reinicio duro**: `refN = refHead = pendN = outRun = 0`, `prev = null`, `ringN = ringHead = 0`,
`elapsed = 0.0f`, `full = false`, `juncPending = false`. Si hay una evaluación en curso, se aborta (su resultado se descarta y
la pantalla pasa a `--` con `reason = warmup`). Nunca se interpola a través de un hueco.

Al final de una actividad no se vacía `pend` (los vectores tampoco lo hacen).

### 4.6.1 Hueco corto (adoptado: `SOFT_GAP_ENABLED = true`)

Un hueco de señal de `gapMs <= G_SOFT_MS` **no vacía la ventana**. Los latidos limpios a ambos lados se conservan, no se
interpola nada a través del hueco, el primer latido corregido tras él lleva la marca `JUNC`, el DFA descarta, por escala, solo
las cajas que cruzan la unión y **toda ventana que contiene una unión se publica con `transitional = true`** (el marcador `~`
de 5.1: no hay campo FIT nuevo). Efecto: alpha1 vuelve unos segundos después del hueco en lugar de a los 120 s, y nunca se
presenta como limpio un valor calculado con un hueco dentro (`REPORT.md`, sección 5.9).

**Medida del hueco (fuera del motor).** `gapMs` es el tiempo de reloj entre el último latido recibido y el primero tras el
hueco, en ms enteros. Lo mide quien detecta el hueco: el receptor ANT+ (`onAntBeatGap`) conoce `rxElapsed`; el temporizador de
3 s (`checkStale`) solo sabe que ya se superó `GAP_S`. Orden: (i) si vuelven latidos con `gapMs <= G_SOFT_MS`, `markGap(gapMs)`
**antes** de añadir el primer latido posterior; (ii) si pasan más de `G_SOFT_MS` sin latidos, `markGap(-1)` en ese momento, sin
esperar al siguiente latido; (iii) cambio o reconexión de sensor e inicio de actividad: `markGap(-1)`. Mientras no lleguen
latidos durante más de `GAP_S` el campo muestra `--` (pantalla, como hoy) sin llamar al motor.

```
markGap(gapMs):
    marcar los pendN latidos pendientes como DROPPED                         // 4.6
    if (SOFT_GAP_ENABLED and gapMs >= 0 and gapMs <= G_SOFT_MS and ringN > 0) {
        pendN = 0; prev = null; outRun = 0        // ref, refN, refHead, ring, elapsed y full SE CONSERVAN
        juncPending = true
        el último resultado publicado, si existe, pasa a transitional = true   // su valor se mantiene, con `~`
        return                                    // no se aborta la evaluación en curso (su instantánea es independiente)
    }
    reinicio duro de 4.6 (incluye juncPending = false)
```

Estado del corrector tras un hueco corto (decisión del estudio de desarrollo, `REPORT.md` 5.9): **se conserva `ref`** (si se
vacía, con artefactos el cociente de SD frente al diseño sube de ~1.0 a 1.4-1.6 en desarrollo; mecanismo probable, no aislado:
mientras `refN < K` la tolerancia es `TAU_SEED = 0.25` y la regla del par (4.4.1) no actúa), **se olvida `prev`** (es de hace
>= 3 s), se descartan los latidos pendientes (`DROPPED`, como siempre: el hueco efectivo crece en <= 5 latidos) y `outRun`
vuelve a 0. Un salto brusco de FC dentro del hueco deja más latidos marcados no `OK` (la puerta oculta la ventana: falla hacia
`--`, no hacia un valor erróneo).

`appendOut(v, flag)` escribe `ringFlag[ringHead] = flag | (juncPending ? JUNC : 0)` y después `juncPending = false`: el primer
latido corregido emitido tras `markGap(gapMs)` lleva la marca. El tiempo del hueco **no** entra en `elapsed` ni en la suma de la
ventana (la ventana son siempre 120 s de RR corregido real; con una unión abarca `120 s + hueco`).

**Instantánea (P0).** Antes del bucle de la sección 5: `jn = 0; jover = false`. En el bucle (más viejo a más nuevo, índice `j`
dentro de la ventana), con `fl = ringFlag[idx]`:

```
if ((fl & JUNC) != 0 and j > 0) { if (jn < JMAX) { junc[jn] = j; jn += 1; } else { jover = true; } }
if ((fl & 0x7F) != OK) { nf += 1; run += 1; best = max(best, run); } else { run = 0; }   // la marca JUNC no cuenta como artefacto
```

`junc[]` queda en orden creciente. Una marca en `j = 0` no separa nada y se ignora. El % de artefactos solo cuenta latidos
reales (no hay latidos sintéticos en el hueco). Al final de P0, tras el marcador de 5.1:

```
if (jn > 0 or jover or juncPending) { transitional = true; }      // la ventana tiene un hueco dentro o termina antes de uno
```

`juncPending` cubre las evaluaciones entre `markGap` y la clasificación del primer latido posterior (<= `LOOK` latidos): la
ventana aún no contiene la unión, pero termina antes del hueco. Resultado: **ninguna ventana mostrada sin `~` contiene un hueco**
(comprobado en `tests/test_dfa.py` y en *held-out*: 0 de 2 051 y 0 de 1 461 ventanas sin marcar). `transitional` se calcula
aunque la ventana no se muestre.

**Puerta.** Entre las reglas 4 y 5 de la sección 5: «4b. `jover` → `gaps`». Además, `gaps` si en E4 alguna escala no conserva
suficientes cajas (abajo).

**E1-E3 sin cambios** (opción (b) de las evaluadas: *smoothness priors* sobre toda la ventana, como si los latidos de la
unión fueran contiguos; la opción (c), detrendar cada lado por separado, fue peor, `REPORT.md` 5.9). **E4**, por escala `n_s`:

```
nb = n / n_s; nbv = 0; tot = 0.0f
for b in 0..nb-1:
    base = b * n_s
    skip = false
    for q in 0..jn-1: if (junc[q] > base and junc[q] < base + n_s) { skip = true; }   // la caja cruza la unión
    if (skip) { continue }
    nbv += 1
    (cuerpo de la caja de la sección 6, sin cambios)
if (nbv * VALID_DEN < nb * VALID_NUM) { gaps }          // quedan menos de 5/6 de las cajas de la rejilla
ms[n_s] = tot / (nbv * n_s).toFloat()                   // F^2(n_s) con las cajas válidas
(resto de E4 y E5 sin cambios)
```

Una unión en `j` cruza la caja `b` solo si `b * n_s < j < (b + 1) * n_s`: si `j` es múltiplo de `n_s` no se descarta ninguna
caja en esa escala. Con `jn = 0`, `nbv = nb` y el resultado es el de la sección 6. Las escalas se evalúan en orden creciente y
la primera que falla termina la evaluación con `gaps`. `reason = gaps` muestra `--` (el motor puede reutilizar el texto de `Gap`).

**Coste por fase (`n = 440`).** P0 (sección 5): +`n` pruebas de bit enteras, <= 3 escrituras y una condición booleana (sobre ~1 800
operaciones `Float`). P1 (E2) y P2 (E3, perfil): **nada**. Fases de escalas (SPEC P2-P4, motor P3-P9): por caja hasta `jn <= 3`
pares de comparaciones enteras y, por escala, una multiplicación-comparación entera; la escala 4 de `n = 440` tiene 110 cajas
(<= 330 pares, ~0.3 k operaciones enteras frente a ~3 k `Float` de la escala), y el trabajo `Float` baja un poco porque se saltan
<= `jn` cajas por escala. Ningún bucle nuevo es no acotado. **Memoria:** sin arrays nuevos (bit 7 del `ByteArray` de banderas
existente, `junc[3]`, `jn`, `jover`, `juncPending`).

**Qué debe portar el motor** (lista mínima): (1) `markGap(gapMs)` y la medida del hueco en `Alpha1Field` y los receptores (hoy
`gap()` actúa a los 3 s; con 4.6.1, `markGap(gapMs)` al volver el latido o `markGap(-1)` a los `G_SOFT_MS`; entre los 3 s y la
vuelta, el campo solo oculta el valor); (2) `juncPending` y el bit 7 en `appendOut`, y la máscara `0x7F` donde se lea `ringFlag`;
(3) en P0, la lista `junc[]`, `jn`, `jover` y `transitional = true` si `jn > 0 or jover or juncPending`; (4) la regla 4b, la omisión
de cajas y la regla de cajas válidas en E4 y el valor `gaps` en las razones; (5) un hueco corto **no** llama a `showNothing()`, ni
pone `_afterGap`, ni aborta la evaluación en curso, y pone `transitional = true` en el último resultado publicado; (6) el
marcador `GAP` del FIT se sigue escribiendo; (7) el arnés de vectores lee `input.mark_gap_ms` (opcional; ausente = `-1` para
todos los huecos) y llama a `markGap(ms)`.

## 5. Ventana y regla de puerta

En `startEvaluation()` (fase P0):

```
acc = 0.0f; n = 0
while (n < ringN):
    idx = (ringHead - 1 - n) mod CAP          // del más nuevo al más viejo
    t = acc + ring[idx]
    if (t > W_MS) { break; }
    acc = t; n += 1
nf = 0; run = 0; best = 0
for j in 0..n-1:                               // del más viejo al más nuevo
    idx = (ringHead - n + j) mod CAP
    x[j] = ring[idx]
    if (ringFlag[idx] != OK) { nf += 1; run += 1; best = max(best, run); } else { run = 0; }
artPct = (n > 0) ? ((100.0f * nf.toFloat()) / n.toFloat()) : 100.0f
```

### 5.1 Marcador de transición (mismo bucle de P0, del más viejo al más nuevo)

Se calcula en el mismo recorrido que copia `x[j]` (estado O(1), ~`n` sumas y comparaciones más ~12 divisiones):

```
bt = 0.0f; bc = 0; tt = 0.0f; tc = 0; hi = -1.0f; lo = 1.0e9f
para cada latido v de la ventana (j = 0..n-1, tras x[j] = v):
    bt = bt + v; bc += 1
    if (bt >= TRANS_BLOCK_MS) {
        hr = (60000.0f * bc.toFloat()) / bt
        if (hr > hi) { hi = hr; }  if (hr < lo) { lo = hr; }
        tt = tt + bt; tc += bc; bt = 0.0f; bc = 0
    }
if (bt >= TRANS_HALF_MS) {                       // último bloque parcial
    hr = (60000.0f * bc.toFloat()) / bt
    if (hr > hi) { hi = hr; }  if (hr < lo) { lo = hr; }
}
transitional = false
if (hi >= 0.0f) {
    tt = tt + bt; tc += bc
    mean = (60000.0f * tc.toFloat()) / tt
    transitional = ((hi - lo) >= (TRANS_REL * mean))
}
if (jn > 0 or jover or juncPending) { transitional = true; }     // 4.6.1: la ventana tiene un hueco corto dentro o termina antes de uno
```

`jn`, `jover` y `juncPending` los deja el mismo bucle (4.6.1). Con la última línea `transitional` también significa «esta ventana contiene un hueco
corto: tratar el valor con cautela»: suprime las alertas y las estadísticas de vuelta limpia igual que un cambio de FC, y se escribe en el mismo
campo FIT.

El marcador se calcula para toda ventana, pero se independiza de la puerta: no cambia `show`, `reason` ni `alpha1`. En
pantalla, si `show && transitional`, se muestra el valor con un marcador de texto (p. ej. `~`) además del color; en el
FIT se escribe `transitional` (booleano por registro, valor de la última evaluación). Regla y umbral elegidos solo en el
conjunto de desarrollo (`results/transitional.txt`): en *held-out*, sensibilidad 91.1 % para ventanas cuyo alpha1 se
desvía más de 0.10 por el cambio de FC y 3.8 % de marcas en ventanas estables o de rampa lenta.

El mismo recorrido de P0 extrae las uniones de los huecos cortos y enmascara la bandera (4.6.1), y al final de P0 la ventana con una unión
(o con una unión pendiente) pasa a `transitional = true`.

Puerta, en este orden (la primera que se cumple da la razón; la regla «4b» de 4.6.1 va entre la 4 y la 5):

1. `!full` → `warmup` (aún no hay 120 s de RR corregido desde el último `markGap`).
2. `n < N_MIN` → `few_beats` (FC media < 50 lpm en la ventana).
3. `artPct >= ART_MAX_PCT` → `artifacts`.
4. `best > RUN_MAX` → `burst`.
5. Si no, se calcula alpha1 (sección 6); si `F^2(n) <= MS_MIN` en alguna escala o `n / 16 < 1` → `degenerate`.
6. Si no, `ok`, `show = true`.

Tamaño máximo de ventana: a 220 lpm, 120 s contienen 440 latidos; el anillo admite 480 (240 lpm). Si hubiera más de
`CAP` latidos en 120 s la ventana se trunca a los 480 más recientes (no ocurre con `RR_MIN = 240 ms`, que limita a 500).

## 6. Evaluación de alpha1 sobre `x[0..n-1]`

E1, centrado:
```
s = 0.0f; for j: s = s + x[j]
mean = s / n.toFloat()
for j: x[j] = x[j] - mean
```

E2, smoothness priors (Tarvainen et al. 2002, `lambda = 500`), factorización `LDL'` de la matriz pentadiagonal
`I + MU * D2'D2` y solución de `A t = x`; la serie detrendida es `x - t`. `l2[i] = MU / d[i]` no se almacena: se recalcula.

```
for i in 0..n-1:                                        // factorización
    a = (i == 0 or i == n-1) ? A_END : (i == 1 or i == n-2) ? A_NEAR : A_MID
    b = (i == 0 or i == n-2) ? B_END : B_MID
    di = a
    if (i >= 1) { di = di - ((l1[i-1] * l1[i-1]) * d[i-1]); }
    if (i >= 2) { q = MU / d[i-2]; di = di - ((q * q) * d[i-2]); }
    d[i] = di
    bi = b
    if (i >= 1) { q = MU / d[i-1]; bi = bi - ((l1[i-1] * d[i-1]) * q); }
    l1[i] = bi / di
for i in 0..n-1:                                        // L u = x
    ui = x[i]
    if (i >= 1) { ui = ui - (l1[i-1] * u[i-1]); }
    if (i >= 2) { ui = ui - ((MU / d[i-2]) * u[i-2]); }
    u[i] = ui
for i in n-1 down to 0:                                 // L' t = D^-1 u, t sobre u
    ti = u[i] / d[i]
    if (i + 1 < n) { ti = ti - (l1[i] * u[i+1]); }
    if (i + 2 < n) { ti = ti - ((MU / d[i]) * u[i+2]); }
    u[i] = ti
for i in 0..n-1: x[i] = x[i] - u[i]
```

(`A_END = 1 + MU`, `A_NEAR = 1 + 5 MU`, `A_MID = 1 + 6 MU`, `B_END = -2 MU`, `B_MID = -4 MU`, exactos. Requiere
`n >= 4`, garantizado por `N_MIN`.)

E3, perfil `y_k = sum_{i<=k} (x_i - media)` sobre `x` (sin cero inicial):
```
s = 0.0f; for j: s = s + x[j]
mean = s / n.toFloat()
y = 0.0f; for j: { y = y + (x[j] - mean); x[j] = y; }
```

E4, por escala `n_s` en `4, 5, ..., 16` (cajas no solapadas desde el principio; los `n mod n_s` latidos finales se
ignoran), con residuo lineal de forma cerrada sobre valores centrados en cada caja:
```
nb = n / n_s                                            // división entera
tot = 0.0f
for b in 0..nb-1:
    base = b * n_s
    sy = 0.0f; for j in 0..n_s-1: sy = sy + x[base+j]
    ybar = sy / n_s.toFloat()
    sxy = 0.0f; syy = 0.0f
    for j in 0..n_s-1:
        dlt = x[base+j] - ybar
        xc  = j.toFloat() - HALF[n_s]
        sxy = sxy + (xc * dlt)
        syy = syy + (dlt * dlt)
    res = syy - ((sxy * sxy) / SXX[n_s])
    if (res < 0.0f) { res = 0.0f; }
    tot = tot + res
ms[n_s] = tot / (nb * n_s).toFloat()                   // F^2(n_s)
if (!(ms[n_s] > MS_MIN)) { degenerate }
accAlpha = accAlpha + (W[n_s] * ln(ms[n_s]))            // escalas en orden creciente
```

E5: `alpha1 = 0.5f * accAlpha`. (Como `sum W[n] = 0`, las unidades de `F` se cancelan; `0.5` convierte `ln F^2` en
`ln F`.)

## 7. Logaritmo

`ln(v)` = `Math.ln(v)` de Toybox sobre `Float`. El puerto Python usa el logaritmo natural correctamente redondeado a
`Float`. Si `Math.ln` de Monkey C devuelve `Double` o difiere en 1 ulp, el efecto sobre `alpha1` es `< 1e-6`
(`|W| <= 0.37`); por eso la tolerancia frente al puerto `float32` es `1e-4` y no bit a bit (verificar en el simulador
con los vectores; si `Math.ln` es bit a bit igual, se puede exigir igualdad).

## 8. Reparto del cálculo entre llamadas a `compute()`

Una evaluación cada 5 s, repartida en 5 llamadas consecutivas (una fase por llamada). Los latidos que llegan durante
la evaluación se siguen añadiendo al anillo (la instantánea `x` es independiente).

| Fase | Trabajo | Operaciones `Float` aprox. para `n = 440` |
|---|---|---:|
| P0 (`startEvaluation`) | instantánea, `artPct`, marcador de transición (5.1), puerta 1-4, E1 | ~1 800 |
| P1 | E2 (SP completo) | ~10 600 |
| P2 | E3 + escalas 4..7 | ~13 600 |
| P3 | escalas 8..11 | ~12 300 |
| P4 | escalas 12..16 + E5 | ~15 400 |

Total por evaluación (contadores de `dfa_f32.py`, `n = 440`): 35 415 sumas/restas, 16 421 multiplicaciones, 4 007
divisiones y 13 logaritmos (55 856 operaciones). Para `n = 320` (160 lpm): 40 587. El coste por latido (sección 4) es
como máximo 4 ordenaciones por inserción de 11 elementos (≤ 110 comparaciones cada una: la mediana de `ref` y las 3 MAD de
`t`, `tm` y `td`; 2 si la MAD se reutiliza, ver 4.2) más ~40 operaciones.
El motor reparte E4 en las fases P3-P9 (dos escalas por fase, P9 = escala 16), P1 = E2 y P2 = E3. El hueco corto de 4.6.1 añade
trabajo entero acotado a P0 (lista de uniones y bandera) y a P3-P9 (omisión de cajas y regla de cajas válidas) y **nada** a P1 ni P2.
Si la fase más pesada disparase el *watchdog* en el reloj real, dividir P2-P4 en más fases (cada escala cuesta ~7 `n`
operaciones y es independiente); el resultado no cambia.

## 9. Memoria

Carga útil IEEE: 6 × 480 `Float` + 480 bytes + ~30 `Float` ≈ 10.2 KB (`results/f32.txt`, sección 4). La sobrecarga
por elemento de un `Array` de Monkey C no está medida aquí (verificar con el perfilador de memoria del simulador); si
fuese excesiva, `d`, `l1` y `u` pueden alojarse en un único `Array` de `3*CAP`.

## 10. Tolerancias de verificación

| Comparación | Tolerancia |
|---|---|
| Marcas por latido bruto, valores corregidos y sus marcas, `n`, `reason`, `artPct`, `transitional` | idénticos (bit a bit) |
| `alpha1` Monkey C vs `dfa_f32.py` (vectores) | `abs <= 1e-4` (bit a bit si `Math.ln` es correctamente redondeado) |
| `alpha1` `dfa_f32.py` vs `dfa_ref.py` (`float64`) cuando las marcas coinciden | `abs <= 5e-3` (máximo observado `1.6e-3` en 2 000 ventanas) |

Formato de `vectors/*.json`: `input.rr_ticks`, `input.rr_ms`, `input.mark_gap_before_beat` (llamar a `markGap()` antes de
añadir ese latido, índice desde 0), `input.evaluate_after_beat` (evaluar de forma completa y síncrona tras añadir ese
latido); opcional `input.mark_gap_ms` (una duración de hueco en ms por cada índice de `mark_gap_before_beat`, mismo orden: el
argumento de `markGap(gapMs)`; ausente = `-1` para todos = hueco desconocido = reinicio duro, como en los vectores 01-23); `expected.raw_flags` (uno por latido bruto), `expected.corrected_hex` / `corrected_flags` (todos los latidos
corregidos emitidos desde el inicio, en orden, incluidos los anteriores a un hueco), `expected.evaluations[]` con
`reason`, `n`, `art_pct_hex`, `show`, `transitional` y, si hay número, `alpha1_hex` y `alpha1_f64`. El marcador
`transitional` debe coincidir exactamente. Los vectores 17 (sprint, marcado) y 18 (estable, no marcado) lo ejercitan.
Los vectores 19 (ectópicos leves 10-15 %, 1.5 %: marcados `ECTOPIC`, valor mostrado) y 20 (4 %: detectados, razón
`artifacts`) ejercitan la regla 4.4.1. Los vectores 21 y 22 llevan `config.LOWHR_ENABLED = true` y ejercitan la regla opcional
4.4.2 (el puerto debe activarla solo para esos vectores); 23 es la misma serie que 21 con la configuración por defecto
(2 latidos `ECTOPIC` aislados y valor mostrado en las ocho evaluaciones: con los `ECTOPIC` fuera de `ref` tenía 12 marcados
y la última evaluación era `artifacts`; regenerado con la regla de `accept()` de 4.5, igual que el 12 de ruido uniforme). El vector 08 se regeneró con la regla 4.4.1: el par con
prematuridad ~16 % de los latidos 133-134, antes `OK` + `OUTLIER`, ahora `ECTOPIC` + `ECTOPIC` (primera evaluación: alpha1
0.610 -> 0.664).
Los vectores 24-28 ejercitan el hueco corto de 4.6.1 con la configuración por defecto (sin `config`; todos llevan `input.mark_gap_ms`):
el 24 (un hueco de 4.4 s a 150 lpm: ventana conservada, alpha1 mostrado al instante y **`transitional = true` en todas las evaluaciones
posteriores**, `false` antes), el 25 (la misma entrada con `mark_gap_ms = -1`: hueco de longitud desconocida, reinicio duro, `warmup`
durante 120 s; sustituye al antiguo `25_soft_gap_default`, que con el modo activado por defecto ya no era la configuración por defecto),
el 26 (huecos de 3.4, 5.1, 5.7 y 3.8 s: el cuarto supera `JMAX` y da `gaps`; un hueco de 7.6 s > `G_SOFT_MS` es un reinicio duro,
`warmup`), el 27 (dos huecos con el 2 % de artefactos alrededor; `DROPPED` en los pendientes, `ref` conservada) y el 28 (55 lpm,
`n ~ 108`, dos uniones: a algunas escalas les quedan menos de 5/6 de las cajas, `gaps`; alpha1 cuando la primera unión sale de la
ventana, sin `~` por esa causa). Los vectores 01-23 no cambian (sin huecos cortos el modo no cambia ni un bit).
