# Ideas de mejora futura (`TrueAlpha1`)

Este documento recoge propuestas concretas de evolución para **TrueAlpha1**, ordenadas por impacto y horizonte técnico, partiendo del estado actual de la versión `0.1.0` (`source/Alpha1Engine.mc`, `docs/METHODS.md` y los hallazgos abiertos de `research/dfa/REPORT.md`).

---

## 1. Prioridad inmediata: del simulador al reloj real (v0.1.x)

Antes de añadir funciones nuevas, el mayor salto de valor está en cerrar las incógnitas de hardware tras las primeras salidas reales:

1. ~~**Alinear `README.md` y crear `docs/VALIDATION.md`:**~~ *(completado en v0.1.0)*.
2. **Validación en reloj físico + banda pectoral en carrera (Polar H10 / Garmin HRM-Pro):**
   - Comprobar si un *data field* puede abrir un canal **ANT+** libre mientras el propio reloj mantiene la banda emparejada nativamente para FC.
   - Medir tiempos reales de cada fase `P0..P9` en CPU física: si el margen frente al *watchdog* real es holgado, **volver a refrescar $\alpha_1$ cada 5 s** (`ENGINE_PERIOD = 5`, como en `SPEC.md`) en lugar de cada 10 s.
   - Verificar si `compute()` sigue ejecutándose cuando el corredor pasa a otra pantalla de datos y cómo afectan los arrays `rr_ms[6]` / `rr_flag[6]` al tamaño final del `.fit` en tiradas de 2+ horas.
   - Comprobar cómo dibuja Garmin Connect el centinela `-1.0` en la gráfica de `alpha1` (`displayInChart="true"`).
3. **Vaciar (*flush*) los últimos latidos al parar o guardar la actividad:**
   - Hoy hasta `LOOK = 5` latidos quedan pendientes en la cola del clasificador al terminar la sesión y no llegan al `.fit`. Añadir un vaciado explícito en fin de sesión preserva el tacograma completo.
4. **Contraste empírico con Kubios HRV y ECG:**
   - Usar las propias series `rr_ms` grabadas en carrera para cerrar las dudas marcadas como `(verificar)` en `REPORT.md` ($\mu = 500^2$, *Smoothness Priors* por ventana frente a registro completo, colocación de cajas).

---

## 2. Mejoras del motor matemático y corrector de artefactos (v0.2)

`research/dfa/REPORT.md` ya dejó identificados con métricas exactas los puntos ciegos del algoritmo actual. Todos ellos tienen solución acotada en `O(1)` por latido:

1. **Detector específico de ectópicos leves (10–15 % de prematuridad) por firma dipolar:**
   - **Problema actual:** Los ectópicos entre el 10 % y el 15 % quedan por debajo del suelo `TAU_MIN = 0.15`, pasan con `0 %` de artefactos medidos y hunden $\alpha_1$ a la mitad. Bajar `TAU_MIN` globalmente dispara las falsas alarmas.
   - **Propuesta:** Añadir una regla de **par compensado corto–largo** sin tocar el suelo general: si $\Delta RR_i < -\tau_{\text{dip}}$ (ej. $-0.09\,m$), $\Delta RR_{i+1} > +\tau_{\text{dip}}$ y la suma de la pareja conserva el periodo esperado ($|RR_i + RR_{i+1} - 2m| \le \tau_{\text{match}}\cdot 2m$), clasificar como `ECTOPIC` y sustituir ambos por $(RR_i + RR_{i+1})/2$.
2. **Tolerancia adaptativa para FC baja (< 100 lpm), calentamientos y *trail* (caminata en subida):**
   - **Problema actual:** En reposo, caminata o trote muy suave con arritmia sinusal respiratoria (RSA) alta, el detector sobrecorrige y la puerta oculta el dato (`--`).
   - **Propuesta:** Modular `TAU_MIN` o `MAD_K` en función del RR medio `m` (por ejemplo, abriendo gradualmente el suelo cuando $m > 600\text{ ms}$, es decir FC < 100 lpm) y validar en un nuevo conjunto *held-out* que cubra 55–110 lpm.
3. **Seguimiento de pendiente en la vía de tendencia (sprints desde FC baja):**
   - **Problema actual:** Un sprint brusco partiendo de ~100 lpm genera falsas alarmas en latidos limpios porque el RR cae más rápido que la mediana de los últimos 11 latidos.
   - **Propuesta:** Proyectar la referencia `m` con una pendiente local acotada cuando los últimos 3–4 intervalos aceptados son monótonamente decrecientes.
4. **Aislamiento de micro-cortes (*gap-aware DFA*) en lugar de descartar 120 s enteros:**
   - **Problema actual:** Un corte de señal de 3.5 s vacía toda la ventana y deja al corredor hasta **2 minutos** viendo `Gap` (`--`), aunque tenga 116 s de latidos impecables.
   - **Propuesta:** Estudiar en `research/dfa/` un modo para huecos cortos ($\le 6\text{ s}$) que no interpole a través del hueco, pero conserve los segmentos limpios a ambos lados y descarte únicamente las cajas de `scales()` que crucen el índice del corte. Si quedan suficientes cajas válidas por escala, la lectura se recupera en ~10–15 s en vez de 120 s.
5. **Refinar el marcador de transición (`~`) y mostrar tiempo de estabilización:**
   - **Problema actual:** Subidas tendidas (*colinas*) se marcan con `~` el 44 % de las veces pese a no tener sesgo real, mientras que un 22 % de ventanas de intervalos siguen sesgadas sin marca.
   - **Propuesta:** Basar `transitional` en el salto máximo entre bloques adyacentes (derivada máxima de FC dentro de la ventana) o en la varianza residual de la tendencia extraída por el propio *Smoothness Priors* (`x - u`, que ya se calcula gratis en `backwardSolve()`), en vez de `max - min` bruto de bloques de 10 s.

---

## 3. Experiencia en carrera y dispositivos soportados

1. **Alertas hápticas / sonoras con histéresis:**
   - Permitir avisos por vibración (`Attention.vibrate`) cuando $\alpha_1$ baje de VT1 o VT2 durante $N$ evaluaciones válidas consecutivas **y no transitorias** (`!transitional`). Permite hacer rodajes en Zona 2 real sin ir mirando la muñeca.
2. **Métricas por vuelta (`MESG_TYPE_LAP`) sin contaminación de la vuelta previa + tramo final (`lap_alpha1_end`):**
   - **El problema de una media ingenua:** como cada $\alpha_1$ mira 120 s hacia atrás, durante los primeros 120 s de una vuelta nueva el valor mezcla latidos de la vuelta anterior y además sufre la inflación por transición de FC al cambiar de ritmo.
   - **Diseño propuesto (solo 2–3 campos FIT para respetar el presupuesto de Connect IQ):**
     - **Descartar siempre `t_lap < 120 s`:** ninguna evaluación cuyos 120 s pisen la vuelta anterior entra en las estadísticas de la vuelta (si una vuelta dura < 120 s, ej. series cortas de 400 m, escribe el centinela `-1.0`).
     - **`lap_alpha1_end` (últimos 60 s de evaluaciones válidas y `!transitional`):** un anillo fijo de 6 `Float`s (a 1 evaluación cada 10 s, cubre los latidos de `[T - 180 s, T]`, exigiendo p. ej. ≥ 3 muestras limpias con `t_lap >= 120 s`). En tests escalonados (4–6 min por escalón) o series largas clava el régimen estacionario del escalón con menor varianza que mirar solo el último punto (`DE ≈ 0.064`).
     - **`lap_alpha1_avg` (media limpia desde `t_lap >= 120 s`) y `lap_valid_pct`:** en tiradas o bloques largos a ritmo constante (10–20 min), comparar `lap_alpha1_end` frente a `lap_alpha1_avg` revela directamente la deriva fractal interna del bloque.
   - **Detalle de implementación en Connect IQ:** `onTimerLap()` se dispara *después* de que el firmware congele el registro `LAP`, por lo que `setData()` debe actualizarse en cada evaluación durante la vuelta y resetearse a `-1.0` dentro de `onTimerLap()`.
   - **Nota sobre distancia, tiempo y ritmo medio en el `.fit`:** no hace falta crearlos como campos de desarrollador porque el firmware de Garmin ya los escribe nativamente en cada fila `LAP`; nuestros campos `lap_alpha1_*` aparecen adjuntos en esa misma fila de parciales.
3. **Modo pantalla completa (`Large`) autosuficiente (Distancia, Tiempo y Ritmo medio de vuelta en vivo):**
   - **Problema actual:** si el corredor usa `TrueAlpha1` en un hueco pequeño (`S`), ya ve distancia y ritmo medio en los campos nativos vecinos de Garmin. Pero si lo pone a **pantalla completa (`L`)** para llevar la gráfica *sparkline* de 10 min, pierde el resto de métricas de carrera y la segunda fila (`[st.artifactText, st.batteryText]` en `Layouts.drawL`) gasta espacio permanente en `% artefactos` (que ya sabemos `< 3 %` si hay valor) y `% batería` (estática durante horas).
   - **Propuesta:**
     - Calcular en `Alpha1Field` la **distancia de vuelta**, **tiempo de vuelta** y **ritmo medio de vuelta** restando `info.elapsedDistance` e `info.timerTime` respecto al inicio del *lap* guardado en `onTimerLap()` (4 enteros de estado).
     - Añadir ajuste para elegir entre **Ritmo actual / Ritmo medio vuelta / Distancia** en los slots secundarios (`M` y `L`).
     - En `drawL`, mostrar batería de la banda solo al conectar (primeros 20 s) o si baja del `20 %`, y dedicar esa segunda fila a contexto útil de entrenamiento: p. ej. `Distancia (total o lap) | Tiempo lap | α1 lap`, convirtiendo el modo `L` en una pantalla única completa para rodajes Z2, series o tests incrementales sin tocar botones.
4. **Flecha de tendencia e indicador de deriva:**
   - Al ser una ventana móvil de 120 s, añadir una micro-flecha (`↑` / `→` / `↓`) calculada sobre las últimas 3–4 evaluaciones ayuda a anticipar cuándo se va a cruzar VT1 antes de pasarse de intensidad.
5. **Soporte para ciclocomputadores Garmin Edge y Potencia (W):**
   - En ciclismo la banda pectoral sufre mucho menos ruido mecánico que corriendo, por lo que DFA $\alpha_1$ funciona especialmente bien. Añadir los productos Edge al `manifest.xml` y ofrecer **Potencia (W / W medios 3 s)** como métrica secundaria alternativa al ritmo/velocidad abriría el campo a ciclismo y triatlón.
6. **Optimización de RAM para relojes de 64 KB (e incluso 32 KB):**
   - Hoy el motor ocupa ~13,6 KB en Monkey C porque cada `Array<Float>` de 480 elementos paga sobrecarga por objeto (`5 bytes` + cabecera por celda).
   - **Dos mejoras directas:**
     1. Reutilizar buffers entre fases (*in-place*): varios de los 4 arrays de 480 elementos (`_x`, `_d`, `_l1`, `_u`) no viven a la vez en todas las fases.
     2. Empaquetar los anillos numéricos en `ByteArray` con lectura/escritura IEEE-754 `FLOAT32` (`encodeNumber` / `decodeNumber`), eliminando la sobrecarga de objetos de Monkey C y reduciendo la huella del motor casi a la mitad.

---

## 4. Interoperabilidad y herramientas post-actividad

1. **Modo opcional compatible con Intervals.icu / Runalyze:**
   - Hoy los campos FIT usan nombres propios y el centinela `-1.0`, que plataformas externas dibujarían como caídas a `-1` si no filtran valores negativos. Añadir un ajuste (*Formato FIT: Auditoría TrueAlpha1 / Compatible Intervals.icu*) permitiría integración directa sin pasos manuales en las plataformas más usadas por corredores, manteniendo los arrays `rr_ms` / `rr_flag` como opción avanzada.
2. **Analizador offline de archivos `.fit` en el repositorio (`scripts/analyze_fit.py`):**
   - Aprovechar que `TrueAlpha1` ya graba los RR crudos y las banderas de veredicto para incluir una herramienta que lea el `.fit` de una carrera real y genere un informe HTML interactivo:
     - Comparativa entre el $\alpha_1$ en vivo del reloj (`float32` causal) y el reprocesado offline (`float64` no causal / Lipponen-Tarvainen).
     - Mapa de artefactos por kilómetro y ritmo (útil para detectar si la banda falla al sudar, en bajadas o a cierta cadencia).
     - **Estimación automática de HRVT1 y HRVT2** (FC y ritmo correspondientes a $\alpha_1 = 0.75$ y $\alpha_1 = 0.50$) mediante regresión en sesiones progresivas o tests de rampa.
3. **Frecuencia respiratoria derivada de RSA:**
   - A partir de la serie RR limpia y detrendida (`u`), estimar la frecuencia dominante de la oscilación respiratoria permite añadir frecuencia respiratoria (rpm) en el `.fit` sin sensores extra y explorar la detección conjunta de VT1/VT2 por ventilación + fractalidad.
