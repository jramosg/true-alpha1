# Validación offline del canal DFA alpha1 de TrueAlpha1

Cifras de `results/*.txt`, generadas con `python3 -B research/dfa/run_all.py` (semillas fijas; 366 s en 10 núcleos). Especificación de puerto: `SPEC.md`. Puerto `float32`: `dfa_f32.py`. Referencia `float64`: `dfa_ref.py`.

> **Alcance de la evidencia.** Todo procede de series RR **sintéticas** y de `4` registros reales **en reposo** del autor ($n = 1$, banda pectoral, solo latidos aceptados por TrueHRV). No hay grabaciones de ejercicio con verdad de referencia (ECG + corrección tipo Kubios) ni ejecución en reloj o simulador. Esto **no** es validación fisiológica.
>
> **Rango de uso.** El detector de artefactos y la puerta se ajustaron y evaluaron con frecuencias cardiacas de carrera (estable y rampa a 100–190 lpm). Con FC de reposo o de caminata y mucha arritmia sinusal respiratoria el detector corrige de más y la puerta muestra `--` (sección 5.5). Esto es un límite conocido, no un fallo silencioso.

## 1. Metodología de verificación

| Capa | Mecanismo | Demuestra | **No** demuestra |
|---|---|---|---|
| Estimador | vectorizado frente a `dfa_naive` (bucles, `polyfit`, `log10`) y casos a mano | DFA según Peng et al. | equivalencia con Kubios |
| Generador | calibración numérica `beta -> alpha1` en `2^16` latidos | la verdad se mide, no se supone | realismo fisiológico |
| Ventana | 150 repeticiones por celda (ventana × FC × alpha × tendencia) | sesgo y DE por ventana | fisiología real |
| Artefactos | conjunto de desarrollo (ajuste) frente a *held-out* (semillas, rangos y mezcla distintos; evaluado con constantes congeladas) | error de alpha1 por estrategia y tasa; regla de puerta | artefactos reales de banda en carrera |
| `float32` | puerto con `numpy.float32` en cada operación | impacto de la precisión simple | `Math.ln`, *watchdog* y memoria reales |
| Vectores | 18 JSON autovalidados en `tests/test_dfa.py` | comparación bit a bit posible | que el puerto Monkey C sea correcto |

Circularidad: generador, detector, estudio y puerto los escribió el mismo agente. El puerto `float32` se escribió desde `SPEC.md` con otra estructura (anillos fijos) y coincide en todas las marcas de los vectores, pero no es una reimplementación por un segundo autor. Además, las cifras de este informe se contrastaron una a una con `results/artifacts.txt` antes de guardarlo.

## 2. Convenciones verificadas en la literatura

- DFA-1 (Peng et al. 1994/1995, citados y descritos por PhysioNet [P1]): integración, cajas iguales, ajuste lineal, `F(n)` RMS y pendiente log-log. Cajas no solapadas por defecto y caja mínima `2k+2 = 4` [P2].
- Escalas `4 ≤ n ≤ 16`, ventanas de 2 min recalculadas cada 5 s, detrendido *smoothness priors* (λ = 500), corrección automática de Kubios 3.3.2 y ECG; umbral 0.75 como punto medio entre 1.0 y 0.5; artefactos del 0–3 % en el tramo analizado [R1].
- Umbral 0.50 frente a VT2: FC `174 ± 12` frente a `171 ± 16` lpm, `r = 0.78`, sesgo −4 lpm; artefactos < 5 %; los métodos de corrección sesgan alpha1 "especialmente por encima del 5 %" [R3].
- [R2] eliminó latidos al 1, 3 y 6 %. La corrección **elevó** alpha1: automática +0.0012 / +0.0048 / +0.0146; media 0 / +0.0111 / +0.0223; sesgo proporcional de hasta 19 % al 6 % con corrección media. El HRVT no cambió más de 1 lpm. Polar H7 frente a ECG: −4 lpm.
- [G1]: umbral "~0.75" sin valor exacto determinable; 0.5 es "en todo caso demasiado bajo"; se necesitan "~200 latidos o 2 min"; Giles y Draper informaron de casi un 5 % de artefactos a alta intensidad; recomiendan trazados casi libres de artefactos.
- FatMaxxer [F1]: ventana de 2 min, recálculo cada 20 s, umbral de artefacto por cambio entre RR adyacentes (5 % si FC > 90, 25 % si FC < 85) y *smoothness priors*.
- *Smoothness priors*: `(I - (I + λ² D2'D2)^-1) z` [T1]; Andrecut usa la misma forma con `μ` y Cholesky [T2]. Que Kubios use `μ = 500²` es **(verificar)**. Si lo aplica por ventana o al registro completo, y si coloca las cajas solo desde el inicio, también **(verificar)**.
- La corrección offline de referencia es una reimplementación del clasificador de Lipponen y Tarvainen 2019 a partir del código abierto de NeuroKit2 (`c1 = 0.13`, `c2 = 0.17`, `α = 5.2`, ventana 91, mediana de 11) [L1]. No se abrió el artículo original **(verificar)**. **No es Kubios.**

## 3. Generador y propiedades del estimador

Modelo: `RR = 60000/FC(t) + RSA + sd·ruido(1/f^β)`, cuantizado a `1000/1024 ms`.

Calibración (escalas 4..16, `2^16` latidos): `β = 0 → 0.582`; `0.4 → 0.747`; `0.5 → 0.793`; `1.0 → 1.024`; `1.2 → 1.124`. Ruido gaussiano fraccional: `H = 0.5 → 0.579`; `0.75 → 0.817`; `0.9 → 0.959`.

**Hallazgo:** el ruido blanco da alpha1 ≈ 0.58, no 0.50. Con escalas cortas el DFA sobreestima en +0.05..+0.08 para `H ≤ 0.75`. Por eso la "verdad" del estudio es el alpha1 calibrado.

Comprobaciones:
- vectorizado frente a ingenuo: `3.8e-15`;
- `x = ±1` alternante: `F²(4) = 0.2` y `F²(5) = 0.24` exactos;
- serie constante: alpha1 indefinido (la puerta da `degenerate`);
- *smoothness priors* por bandas frente a matriz densa: `1.3e-8`.

**RSA:** una amplitud del 2 % a 0.7 Hz con FC 150 baja alpha1 de 1.00 a 0.58 y de 0.75 a 0.54. La respiración cae dentro de las escalas 4..16. Es fisiología, no artefacto, y explica que la comparación con la verdad de diseño tenga una RMSE de ~0.2 (sección 5).

## 4. Ventana, detrendido y cajas

| Ventana | DE media (FC 100..190) | DE máx. | DE a FC 60 |
|---:|---:|---:|---:|
| 90 s | 0.075 | 0.117 | 0.115 |
| **120 s** | **0.064** | **0.095** | **0.098** |
| 150 s | 0.057 | 0.086 | 0.090 |
| 180 s | 0.052 | 0.082 | 0.079 |
| 240 s | 0.045 | 0.068 | 0.067 |

Sesgo `≤ 0.007` en régimen estable. **Se elige 120 s** porque los umbrales se calibraron con 2 min [R1][R3].

*Smoothness priors* (SP):
- En régimen estable o rampa no cambia la DE (≤ 0.001) y desplaza alpha1 entre −0.004 y −0.010.
- Con un *sprint* (+45 lpm en 20 s) dentro de la ventana, el alpha1 sube +0.23..+0.36 sin SP y +0.12..+0.20 con SP.
- Con intervalos 30/30 s: +0.28..+0.42 sin SP y +0.16..+0.26 con SP.
- **Se mantiene el SP**: reproduce el preprocesado de los umbrales y reduce a la mitad el sesgo. **Resultado negativo:** ningún detrendido evita que alpha1 se infle durante unos 2 min tras un cambio brusco de FC.
- *Held-out*: quitar el SP tiene un coste nulo frente a la ventana limpia (d frente a d sin SP, diferencia de RMSE ≤ 0.004). Frente a la verdad de diseño, el SP desplaza el sesgo de −0.03 a −0.06.

Cajas desde ambos extremos: −7 % de DE (0.061 → 0.056), el doble de coste y más sesgo en intervalos. **Se usan solo desde el inicio** [P2].

`N_MIN = 100` (FC < 50 lpm); con `N ≈ 119` la DE es 0.098.

## 5. Artefactos y corrección

Modelo de artefactos de banda, todos con conservación del eje temporal:
- latido omitido (se fusionan dos RR);
- latido extra (un RR se divide en u ∈ [0.25, 0.75]);
- ectópico corto-largo compensado (prematuridad 0.15–0.35 en desarrollo, 0.10–0.40 en *held-out*);
- ráfaga de 2–5 latidos en desarrollo y 2–7 en *held-out*, sustituidos por 1..2k detecciones aleatorias;
- *dropout* (fusión de 3–4 latidos).

Mezcla de desarrollo: 35/25/25/10/5 %. Mezcla *held-out*: 20/35/15/20/10 %. El *held-out* amplía además los rangos de FC, alpha, DE y RSA y añade intervalos.

Estrategias comparadas: (a) ninguna; (b) borrar marcados, con detector y con oráculo; (c) interpolar marcados, con detector y con oráculo; (d) detector causal de `SPEC.md`; (e) offline estilo Lipponen-Tarvainen.

### 5.1 Ajuste (solo desarrollo)

- Barrido exploratorio sobre desarrollo: fijó `K = 11`, la vía de tendencia (`TAU_PREV = 0.08`, `TAU_WIDE = 0.30`) y `KMAX = 5`.
- Rejilla de 108 configuraciones × 6 tasas × 70 ventanas. Ganó `LOOK = 5`, `TAU_MATCH_MIN = 0.04`, `TAU_MIN = 0.15`, `MAD_K = 3`: RMSE media 0.0217 y 0.10 falsas alarmas por 1000 latidos limpios.
- Con `LOOK = 2`, la RMSE media fue ≥ 0.062.
- Primera versión, solo con reglas fijas de pares: RMSE media 0.038. Diagnóstico por tipo (desarrollo, 3 %): omitidos 0.008, extra 0.005, ectópicos 0.011, ráfagas 0.090. Esto motivó la reconstrucción por sumas.

### 5.2 Resultados *held-out* (400 ventanas por tasa; sesgo / RMSE frente a la ventana limpia)

| Tasa | a | b | b oráculo | c | c oráculo | **d causal** | d sin SP | e LT |
|---:|---|---|---|---|---|---|---|---|
| 0 % | 0/0 | +.001/.015 | 0/0 | +.002/.011 | 0/0 | **+.001/.006** | +.001/.006 | +.014/.020 |
| 1 % | 0/.282 | +.004/.073 | +.007/.049 | +.011/.070 | +.007/.032 | **+.005/.068** | +.003/.064 | +.094/.257 |
| 2 % | −.012/.302 | +.008/.065 | +.014/.061 | +.026/.085 | +.015/.045 | **+.005/.058** | +.004/.058 | +.121/.313 |
| 3 % | −.022/.268 | +.003/.063 | +.009/.058 | +.030/.087 | +.019/.048 | **+.008/.058** | +.008/.057 | +.148/.320 |
| 5 % | −.057/.281 | +.003/.070 | +.006/.054 | +.043/.099 | +.030/.061 | **+.012/.071** | +.010/.071 | +.147/.333 |
| 8 % | −.051/.266 | −.002/.075 | +.014/.063 | +.062/.122 | +.048/.077 | **+.015/.086** | +.013/.085 | +.192/.350 |
| 10 % | −.070/.258 | −.002/.100 | +.023/.082 | +.075/.146 | +.065/.094 | **+.014/.103** | +.011/.105 | +.178/.330 |

Lectura:
- Sin corrección, RMSE ≈ 0.26–0.30 desde el 1 %.
- La interpolación sesga hacia arriba (+0.03 al 3 %).
- Borrar tiene poco sesgo pero rompe el eje temporal.
- El causal tiene el menor sesgo de las estrategias realizables.
- **Resultado negativo:** la reimplementación LT no es un techo. Corrige bien errores aislados, pero falla en ráfagas (RMSE 0.356 en ráfagas al 3 % en desarrollo) y marca en falso latidos limpios de ejercicio (sesgo +0.014 al 0 %).
- Con verdad de diseño, incluso la serie limpia tiene RMSE ≈ 0.18–0.21 (RSA, tendencias, DE de ventana).

Detector *held-out* (por latido bruto):

| Tasa | Sensibilidad | Especificidad | Falsas alarmas por 1000 |
|---:|---:|---:|---:|
| 0 % | – | 99.82 % | 1.8 |
| 3 % | 95.6 % | 99.40 % | 6.0 |
| 10 % | 96.2 % | 98.72 % | 12.8 |

Fuera del *held-out* (bloque de cambios de FC, 150 ventanas por celda, mezcla *held-out*), por tipo de cambio de FC:
- Estable y rampa a 100–190 lpm: falsas alarmas ≤ 0.27 por 1000 y RMSE ≤ 0.003 al 0 %; al 3 %, sensibilidad 97–98 % y RMSE 0.026–0.052.
- *Sprint* desde 100 lpm: 18 falsas alarmas por 1000 y RMSE 0.107 al 0 %. **Negativo:** un salto del 45 % de FC desde FC baja supera la vía de tendencia.
- Intervalos desde 100 lpm: 7.4 por 1000 y RMSE 0.043.

### 5.3 Por qué alpha1 "colapsa" sin corrección

FC 160, `sd` 2 %, 100 ventanas. Media de alpha1 limpio → sin corrección → corregido:
- ectópicos: 0.75 → 0.43 / 0.37 / 0.31 / 0.27 (al 1 / 2 / 3 / 5 %) → 0.74–0.75;
- omitidos: 0.75 → 0.65..0.59;
- mixto: 0.75 → 0.68..0.63;
- extra: 0.75 → 0.80..0.74.

Mecanismo: durante el ejercicio la DE latido a latido es de ~2 % (unos 8 ms). Un artefacto desvía 100–400 ms y domina `F(n)` en todas las escalas. Un pico aislado aporta un escalón al perfil: `F ∝ n^0.5`, alpha → 0.5. Un dipolo corto-largo (ectópico) aporta un pulso de anchura 1: `F` casi independiente de `n`, alpha → 0. La mezcla da los ~0.3–0.6 observados, coherente con la queja de "0.4 sin corregir" que se lee en los foros de usuarios.

### 5.4 Regla de puerta (elegida en desarrollo, comprobada en *held-out*)

Criterio fijado antes de mirar: en cada intervalo de % de artefactos medido, RMSE ≤ 0.03 y |sesgo| ≤ 0.02, con ≥ 30 ventanas.

RMSE en desarrollo por intervalo: [0,1) 0.004; [1,2) 0.019; [2,3) 0.013; **[3,4) 0.033**. → **Se muestra solo si el % de artefactos < 3.**

En *held-out* (comprobación, sin reajustar): [1,2) 0.027; [2,3) 0.025; [3,4) 0.089 (confirma el corte).

La racha máxima de marcados no tuvo ningún intervalo con ≥ 30 ventanas que incumpliera el criterio (*held-out*: rachas de 7–9, 28 ventanas, RMSE 0.095). Se fija `RUN_MAX = 9` como regla de seguridad: equivale a ~3–4 s de latidos sintetizados, como un hueco. No está demostrada por los datos.

Huecos (`markGap`) → reinicio completo, sin interpolación a través del hueco.

*Held-out* con la puerta:

| Tasa | % ventanas mostradas | Sesgo | RMSE | Mediana \|err\| | P95 | \|err\| > 0.1 (con fallos no detectados) |
|---:|---:|---:|---:|---:|---:|---:|
| 0 % | 98.8 | +0.001 | 0.005 | 0.000 | 0.013 | 0 |
| 1 % | 90.2 | 0.000 | 0.067 | 0.002 | 0.059 | 12 (8) |
| 2 % | 65.2 | −0.004 | 0.041 | 0.003 | 0.095 | 12 (10) |
| 3 % | 35.8 | −0.001 | 0.035 | 0.005 | 0.055 | 3 (3) |
| 5 % | 5.5 | −0.004 | 0.022 | 0.006 | 0.028 | 0 |

**Resultado negativo:** la puerta no elimina los fallos que el detector no ve. Son sobre todo ectópicos del 10–15 % (bajo el suelo `TAU_MIN = 0.15`, rango solo presente en el *held-out*), que pasan con 0 % de artefactos medidos y pueden partir alpha1 por la mitad en series muy suaves. Es el siguiente punto de mejora (v0.2, con un conjunto *held-out* nuevo).

### 5.5 Textura real (reposo, solo como textura)

4 series de 45–92 latidos aceptados; alpha1 de 0.36 a 0.87. El detector, ajustado para ejercicio, marcó 0 / 2 / 10 / 18 latidos limpios (RSA de reposo con DE ~8 % del RR) y produjo un sesgo de +0.10 al 0 %. Esas ventanas tienen ≥ 11 % de artefactos medidos y la puerta muestra `--`.

Con artefactos inyectados:
- sin corrección: RMSE 0.12–0.28;
- causal: 0.15–0.18;
- LT: 0.009–0.237.

Conclusión: el detector **no** sirve para reposo y la puerta lo oculta. No hay artefactos reales grabados: el FIT de TrueHRV solo guarda latidos aceptados, uno por segundo.

### 5.6 Marcador de transición (cambios bruscos de FC)

Los cambios bruscos de FC dentro de la ventana inflan alpha1 (sección 4). Como no hay detrendido que lo evite, se añadió un marcador que **califica** el valor sin ocultarlo. La regla toma bloques de 10 s de RR corregido (el último parcial cuenta si dura ≥ 5 s) y calcula la FC media de cada bloque como `60000·latidos/tiempo`. La ventana se marca como transitoria si `max − min ≥ 0.10 ×` la FC media de toda la ventana. Necesita estado O(1) y unas `n` sumas y 12 divisiones por evaluación, dentro del recorrido de la instantánea (`SPEC.md`, sección 5.1). En el FIT se escribe como booleano por registro.

**Diseño del estudio** (`study_transitional.py`, `results/transitional.txt`):
- Seis perfiles de FC con parámetros aleatorios: estable, rampa lenta (0.02–0.12 lpm/s), deriva, *sprint* (+10–50 lpm), intervalos (+15–40 lpm) y colina (+8–30 lpm en 60–240 s).
- 500 ventanas de 120 s por perfil y conjunto, con FC 100–180 y alpha, DE, RSA y posición del evento aleatorios.
- La verdad se obtiene emparejando cada ventana con la misma realización de ruido y RSA a FC constante, sobre los mismos índices de latido. Una ventana está "afectada" si |alpha1 (con SP) − alpha1 estable| > 0.10.
- Objetivos fijados antes de mirar: marcar ≥ 90 % de las ventanas afectadas y ≤ 5 % de las estables o de rampa lenta.
- Procedimiento de elección, también fijado antes: rejilla de bloque 10/15/20 s × rango absoluto o relativo × umbral; se toma la mayor sensibilidad con ≤ 5 % de marcas en estable + rampa lenta + deriva.
- Primer resultado de desarrollo descartado por un error de método: el emparejamiento no estaba alineado por latido y atribuía al cambio de FC un 4–6 % de ventanas afectadas en perfiles estables. Ninguna regla alcanzaba entonces el objetivo (mejor: 79.4 % de sensibilidad con 4.9 % de falsas marcas). Corregido el emparejamiento, solo en desarrollo, se eligió bloque de 10 s y umbral relativo de 0.10.

**Resultados:**
- **Desarrollo:** sensibilidad 96.4 % (253 ventanas afectadas); falsas marcas 4.9 % en estable + rampa lenta + deriva y 4.7 % en estable + rampa lenta. Con umbral 0.11: 96.0 % y 2.7 %; con 0.09: 96.4 % y 8.8 %.
- ***Held-out*, evaluado una sola vez con la regla congelada:** sensibilidad 91.1 % (257 afectadas); falsas marcas 3.3 % (estable + rampa lenta + deriva) y 3.8 % (estable + rampa lenta). **Se cumplen los dos objetivos.**
- **Sesgo:** las ventanas marcadas tienen sesgo +0.073 y RMSE 0.137 frente a la ventana estable emparejada; las no marcadas, +0.004 y 0.025.
- **Por perfil:** *sprint* 39.6 % marcadas (sesgo +0.085 frente a +0.006 sin marca); intervalos 92.0 % (+0.106 frente a +0.053); colina 44.0 % (+0.007 frente a +0.002); rampa lenta 7.4 %; deriva 2.2 %; estable 0.2 %.
- ***Held-out* con 2 % de artefactos** (marcador calculado sobre la serie corregida): sensibilidad 95.5 %; falsas marcas 4.3 % (estable + rampa lenta + deriva) y **5.5 % (estable + rampa lenta), por encima del objetivo del 5 %**.

**Resultados negativos y límites:**
1. El umbral 0.10 está en el borde del objetivo (4.9 % en desarrollo), y la rampa lenta sola se marca un 7.4–10.2 %: el objetivo solo se cumple de forma agregada.
2. Las colinas se marcan en un 44 % aunque su sesgo es despreciable (marcas innecesarias pero inocuas).
3. En intervalos, las ventanas no marcadas siguen con sesgo de +0.04 a +0.05 (el 22.5 % de ellas está afectado).
4. El marcador no corrige alpha1: solo avisa de que el valor puede estar inflado por un cambio de FC reciente.
5. Todo procede de perfiles de FC sintéticos; no se ha comprobado en carreras reales.

## 6. Aritmética `float32` y diseño de tiempo real

Ventanas idénticas (2000 ventanas, N entre 199 y 419):
- canal completo `float32` frente a `float64`: media `9e-5`, P99 `7.9e-4`, máximo `1.6e-3`;
- solo DFA: máximo `9e-6`;
- solo SP (SP en `float64` y DFA en `float32`): máximo `9e-7`.

Por tanto el error lo aporta el SP en `float32` (número de condición ~4e6). Es un error suave, de baja frecuencia, que el DFA apenas ve. Resolver directamente para la serie detrendida no lo mejora (máximo 1.6e-3 frente a 2.6e-3).

Rechazados: sumas prefijo globales en `float32` (error hasta 1.14) y perfil sin restar la media (hasta 3e-3).

En flujo completo (120 series), 3 series cambian alguna marca por decisiones justo en el umbral; diferencia máxima `4.5e-3`. Tolerancias: bit a bit frente a `dfa_f32` (1e-4 en alpha1 por `ln`) y 5e-3 frente a `float64`.

Coste por evaluación (contadores del puerto):

| N | sumas/restas | mult. | div. | ln | total |
|---:|---:|---:|---:|---:|---:|
| 200 | 16 025 | 7 439 | 1 827 | 13 | 25 304 |
| 320 | 25 725 | 11 932 | 2 917 | 13 | 40 587 |
| 440 | 35 415 | 16 421 | 4 007 | 13 | 55 856 |

Reparto en 5 llamadas a `compute()` para N = 440: P0 ~1.3k, P1 (SP) ~10.6k, P2 ~13.6k, P3 ~12.3k, P4 ~15.4k operaciones. Una evaluación cada 5 s.

Memoria: ≈ 10.2 KB de datos IEEE. La sobrecarga de los `Array` de Monkey C está sin medir.

## 7. Vectores

18 vectores: ventana no llena, RR constante, tres limpios (FC 160 / 130 / 175), omitidos, extra, ectópicos, ráfagas, 8 % de artefactos, hueco, todo artefacto, FC 238, FC 45, *sprint* con artefactos, límites duros, un *sprint* marcado como transitorio y una ventana estable sin marca. `tests/test_dfa.py` los reproduce bit a bit en `dfa_f32` y comprueba `dfa_ref` dentro de 5e-3. Resultado: ALL CHECKS PASSED.

## 8. Qué NO está verificado

- Validez fisiológica: no hay ejercicio real con ECG de referencia.
- Equivalencia con Kubios: interpretación de λ, SP por ventana, colocación de cajas, algoritmo exacto de corrección.
- Artículo original de Lipponen-Tarvainen y texto de Peng 1995 (solo vía [L1] y [P1]).
- Monkey C: precisión de `Math.ln`, ausencia de multiplicación-suma fusionada, límite del *watchdog*, tiempo por operación y memoria por elemento.
- Que el puerto Monkey C exista y coincida (pendiente).
- Sesgo tras cambios bruscos de FC: está documentado y se señala con el marcador de transición (sección 5.6), no se corrige; en intervalos el marcador deja sin avisar el 22.5 % de las ventanas afectadas.
- Ectópicos del 10–15 %: no se detectan.
- Frecuencias de reposo y caminata: el detector sobrecorrige y la puerta muestra `--`.

## Referencias abiertas

- [R1] https://www.frontiersin.org/articles/10.3389/fphys.2020.596567/full
- [R2] https://pmc.ncbi.nlm.nih.gov/articles/PMC7865269/
- [R3] https://pmc.ncbi.nlm.nih.gov/articles/PMC8167649/
- [G1] https://www.frontiersin.org/articles/10.3389/fphys.2020.550572/full
- [F1] https://github.com/IanPeake/FatMaxxer
- [L1] https://raw.githubusercontent.com/neuropsychology/NeuroKit/master/neurokit2/signal/signal_fixpeaks.py
- [T1] https://gist.github.com/gelez/2bd4441558749a473d35c1a8ef458fda
- [T2] https://arxiv.org/pdf/2002.06509
- [P1] https://physionet.org/content/dfa/1.0.0/
- [P2] https://physionet.org/physiotools/dfa/dfa-1.htm
