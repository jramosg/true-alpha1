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
| `markGap()` | (a) el receptor ANT+ notifica hueco (`onAntBeatGap`), (b) no llega ningún latido durante más de `GAP_S = 3 s` de reloj, (c) cambio o reconexión de sensor, (d) inicio de actividad | sección 4.6 |
| `startEvaluation()` | cada `EVAL_PERIOD_S = 5 s` (contador de llamadas a `compute()`) | toma la instantánea (sección 6, fase P0) |
| `stepEvaluation()` | una vez por `compute()` mientras haya evaluación en curso | ejecuta la siguiente fase P1..P4 (sección 8) |

Entrada desde los receptores de TrueHRV: `rrMs = (ticks.toFloat() * 1000.0f) / 1024.0f` (exacto en `Float` para
`ticks < 16777`). Los vectores dan `rr_ticks` y `rr_ms`; ambos deben coincidir.

Salida de cada evaluación: `(show, alpha1, reason, n, artPct, transitional)`. `reason` en `{ok, warmup, few_beats,
artifacts, burst, degenerate}`. Si `show == false` la pantalla muestra `--`. El valor mostrado es el de la última
evaluación completada. `transitional` (sección 5.1) **no oculta** el valor: lo califica (marcador en pantalla) y se
escribe como booleano por registro en el FIT; solo tiene significado cuando `show == true`.

**Rango de uso evaluado.** El detector (sección 4) y la puerta (sección 5) se ajustaron y evaluaron solo con FC media de
carrera: 110–185 lpm en desarrollo, 100–195 lpm en *held-out* y 100–190 lpm en el estudio de cambios de FC
(`REPORT.md`, sección 5). Por debajo de ~100 lpm (calentamiento, caminar, pausas) no está validado: en los registros
reales en reposo (FC media 46–50 lpm, RSA con DE ≈ 8 % del RR) el detector marcó en falso hasta 18 de 86 latidos limpios.
Esas ventanas superan el 3 % de artefactos y el campo muestra `--`, lo cual es aceptable pero significa que **el campo
puede quedarse en `--` por debajo de ese rango**. Límite conocido (candidato v0.2): los latidos ectópicos con
prematuridad del 10–15 % quedan dentro de la tolerancia mínima `TAU_MIN = 0.15` y no se detectan.

## 2. Constantes

| Nombre | Valor | Uso |
|---|---:|---|
| `K` | `11` | latidos de referencia (mediana / MAD) |
| `TAU_MIN` | `0.15f` (`0x3e19999a`) | suelo de tolerancia relativa para latido normal |
| `TAU_MATCH_MIN` | `0.04f` (`0x3d23d70a`) | suelo de tolerancia para reconstrucción por sumas |
| `TAU_MAX` | `0.30f` (`0x3e99999a`) | techo de ambas tolerancias |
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
t  = tol(m, TAU_MIN);         tm = tol(m, TAU_MATCH_MIN)
lo = (1.0f - t) * m;          hi = (1.0f + t) * m
mlo = (1.0f - tm) * m;        mhi = (1.0f + tm) * m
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

### 4.5 `accept(c, v, k, flag)` y `outlier(m)`

```
accept(c, v, k, flag):
    marcar los c latidos brutos pend[0..c-1] con flag; quitar c elementos de la cabeza de pend
    repetir k veces: appendOut(v, flag); refPush(v)
    outRun = 0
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

`prev` solo cambia en la aceptación como `OK` (y en `markGap`). La reconstrucción conserva la suma de los RR
consumidos (eje temporal intacto) salvo `outlier(m)`, que sustituye un valor por la mediana.

### 4.6 `markGap()`

Marca los `pendN` latidos pendientes como `DROPPED`, y pone `refN = refHead = pendN = outRun = 0`, `prev = null`,
`ringN = ringHead = 0`, `elapsed = 0.0f`, `full = false`. Si hay una evaluación en curso, se aborta (su resultado se
descarta y la pantalla pasa a `--` con `reason = warmup`). Nunca se interpola a través de un hueco.

Al final de una actividad no se vacía `pend` (los vectores tampoco lo hacen).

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
```

El marcador se calcula para toda ventana, pero se independiza de la puerta: no cambia `show`, `reason` ni `alpha1`. En
pantalla, si `show && transitional`, se muestra el valor con un marcador de texto (p. ej. `~`) además del color; en el
FIT se escribe `transitional` (booleano por registro, valor de la última evaluación). Regla y umbral elegidos solo en el
conjunto de desarrollo (`results/transitional.txt`): en *held-out*, sensibilidad 91.1 % para ventanas cuyo alpha1 se
desvía más de 0.10 por el cambio de FC y 3.8 % de marcas en ventanas estables o de rampa lenta.

Puerta, en este orden (la primera que se cumple da la razón):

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
como máximo 2 ordenaciones por inserción de 11 elementos (≤ 110 comparaciones cada una) más ~30 operaciones.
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
latido); `expected.raw_flags` (uno por latido bruto), `expected.corrected_hex` / `corrected_flags` (todos los latidos
corregidos emitidos desde el inicio, en orden, incluidos los anteriores a un hueco), `expected.evaluations[]` con
`reason`, `n`, `art_pct_hex`, `show`, `transitional` y, si hay número, `alpha1_hex` y `alpha1_f64`. El marcador
`transitional` debe coincidir exactamente. Los vectores 17 (sprint, marcado) y 18 (estable, no marcado) lo ejercitan.
