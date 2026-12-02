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

1. ~~**Detector específico de ectópicos leves (10–15 % de prematuridad) por firma dipolar:**~~ *(implementado en `research/dfa`: regla del par compensado con `TAU_DIP = 0.08`, `SPEC.md` 4.4.1, `REPORT.md` 5.7; fuera de muestra detecta ~83 % de los ectópicos de 10–15 % y reduce el RMSE de las ventanas mostradas de 0.15 a 0.03 a cambio de +0.4 marcas por 1000 latidos limpios; pendiente de portar a Monkey C).*
   - **Problema actual:** Los ectópicos entre el 10 % y el 15 % quedan por debajo del suelo `TAU_MIN = 0.15`, pasan con `0 %` de artefactos medidos y hunden $\alpha_1$ a la mitad. Bajar `TAU_MIN` globalmente dispara las falsas alarmas.
   - **Propuesta:** Añadir una regla de **par compensado corto–largo** sin tocar el suelo general: si $\Delta RR_i < -\tau_{\text{dip}}$ (ej. $-0.09\,m$), $\Delta RR_{i+1} > +\tau_{\text{dip}}$ y la suma de la pareja conserva el periodo esperado ($|RR_i + RR_{i+1} - 2m| \le \tau_{\text{match}}\cdot 2m$), clasificar como `ECTOPIC` y sustituir ambos por $(RR_i + RR_{i+1})/2$.
2. **Tolerancia adaptativa para FC baja (< 100 lpm), calentamientos y *trail* (caminata en subida):** *(parcial: apertura del suelo `TAU_MIN` con `m > 600 ms` implementada y validada fuera de muestra en `research/dfa` (`SPEC.md` 4.4.2, `REPORT.md` 5.8), pero **desactivada por defecto**; desde `REPORT.md` 5.10 (los reconstruidos `ECTOPIC` entran en `ref`) ya pasa la prueba de bloqueo armónico con RSA del 22 % a 53 lpm, falta repetir su *held-out* con esa lógica antes de activarla)*
   - **Problema actual:** En reposo, caminata o trote muy suave con arritmia sinusal respiratoria (RSA) alta, el detector sobrecorrige y la puerta oculta el dato (`--`).
   - **Propuesta:** Modular `TAU_MIN` o `MAD_K` en función del RR medio `m` (por ejemplo, abriendo gradualmente el suelo cuando $m > 600\text{ ms}$, es decir FC < 100 lpm) y validar en un nuevo conjunto *held-out* que cubra 55–110 lpm.
3. **Seguimiento de pendiente en la vía de tendencia (sprints desde FC baja):**
   - **Problema actual:** Un sprint brusco partiendo de ~100 lpm genera falsas alarmas en latidos limpios porque el RR cae más rápido que la mediana de los últimos 11 latidos.
   - **Propuesta:** Proyectar la referencia `m` con una pendiente local acotada cuando los últimos 3–4 intervalos aceptados son monótonamente decrecientes.
4. ~~**Aislamiento de micro-cortes (*gap-aware DFA*) en lugar de descartar 120 s enteros:**~~ *(implementado y adoptado en `research/dfa` (`SPEC.md` 4.6.1, `REPORT.md` 5.9, `results/softgap2.txt`): un hueco de hasta 6 s conserva la ventana, la mediana de tiempo hasta ver alpha1 baja de ~125 s a 2-4 s sin sesgo, y toda ventana con una unión se publica con `transitional = true` (la marca `~`), así que ningún valor mostrado sin `~` contiene un hueco; pendiente de portar a Monkey C)*
   - **Problema actual:** Un corte de señal de 3.5 s vacía toda la ventana y deja al corredor hasta **2 minutos** viendo `Gap` (`--`), aunque tenga 116 s de latidos impecables.
   - **Propuesta:** Estudiar en `research/dfa/` un modo para huecos cortos ($\le 6\text{ s}$) que no interpole a través del hueco, pero conserve los segmentos limpios a ambos lados y descarte únicamente las cajas de `scales()` que crucen el índice del corte. Si quedan suficientes cajas válidas por escala, la lectura se recupera en ~10–15 s en vez de 120 s.
5. **Refinar el marcador de transición (`~`) y mostrar tiempo de estabilización:**
   - **Problema actual:** Subidas tendidas (*colinas*) se marcan con `~` el 44 % de las veces pese a no tener sesgo real, mientras que un 22 % de ventanas de intervalos siguen sesgadas sin marca.
   - **Propuesta:** Basar `transitional` en el salto máximo entre bloques adyacentes (derivada máxima de FC dentro de la ventana) o en la varianza residual de la tendencia extraída por el propio *Smoothness Priors* (`x - u`, que ya se calcula gratis en `backwardSolve()`), en vez de `max - min` bruto de bloques de 10 s.

---

## 3. Experiencia en carrera y dispositivos soportados

1. ~~**Alertas hápticas / sonoras con histéresis:**~~ *(implementado en v0.1.0: alertas por vibración `alertMode` con 3 evaluaciones consecutivas `!transitional`, histéresis y pausa mínima).*
2. ~~**Métricas por vuelta (`MESG_TYPE_LAP`) sin contaminación de la vuelta previa (`lap_alpha1_avg` y `lap_alpha1_end`):**~~ *(implementado en v0.1.0 descartando `t_lap < 120 s`).*
3. **Modo pantalla completa (`Large`) ampliado (Distancia y Tiempo de vuelta en vivo):**
   - El ritmo medio de vuelta (`Lap avg pace`) y el `α1` de vuelta en la fila secundaria (`Lap 0.82`, cediendo sitio a la batería al conectar o si baja de `20 %`) ya están disponibles en v0.1.0; queda para v0.2 añadir distancia/tiempo de vuelta dedicados si se desea sustituir la vista actual.
4. ~~**Flecha de tendencia:**~~ *(implementado en v0.1.0 junto al marcador de zona).*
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
