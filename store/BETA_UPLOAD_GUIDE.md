# Guía: subir la beta 1.1.0 (Edge) al portal de Connect IQ

Esta guía es para **actualizar la app beta** con la versión 1.1.0, que añade los
ciclocomputadores Edge, sin tocar la ficha **pública** (1.0.0). En el repo
público `manifest.xml` lleva un `id` placeholder neutro (suficiente para pruebas
locales por USB); pon tu UUID real solo en local al exportar el `.iq` y no lo
subas al repo. La guía general está en `store/UPLOAD_GUIDE.md`.

## 0. Antes de nada: el archivo y la firma

El portal rechaza cualquier `.iq` que no esté firmado con **la misma clave** que
la versión anterior de esa app ("Signature check has failed. All app versions
must be signed with the same key pair").

Hay dos `.iq` generados, idénticos salvo la clave de firma. Pruébalos en este
orden:

| Orden | Archivo | Clave |
|---|---|---|
| 1 | `bin/TrueAlpha1-1.1.0-key-garmin.iq` | `~/.garmin/developer_key.der` (la de `CONNECTIQ_KEY`) |
| 2 | `bin/TrueAlpha1-1.1.0-key-legacy.iq` | `true-alpha1-legacy/developer_key.der` |

Si el portal los rechaza a los dos, la beta se firmó con otra clave (otro
ordenador o una copia perdida). Entonces: o recuperas esa clave y vuelves a
exportar (`CONNECTIQ_KEY=<clave.der> scripts/build.sh --export`), o subes la app
como entrada **nueva** con otro UUID (cambia `id` en local en `manifest.xml`
antes de exportar, sin hacer commit de ese UUID).

Después de una subida buena, **guarda esa clave** (copia fuera del repo): sin
ella no se podrán subir más versiones.

## 1. Qué cambiar en la ficha beta

Marca **Beta App** y pega los textos de **`store/beta_edge/PASTE_IN_PORTAL.txt`**:
un solo archivo con el nombre, la descripción y las novedades, en EN y ES, cada
bloque entre líneas `#####` (copia lo que hay entre dos líneas, sin ellas). No
uses los de `store/description_*.txt`, que son los de la versión pública.

El portal **no admite los caracteres `<` y `>`**. Ningún texto de `store/` los
contiene (en vez de "< 3%" dice "por debajo del 3%") y `tests/verify_project.py`
falla si vuelven a aparecer. Si editas un texto, regenera el archivo único con
`python3 scripts/make_portal_paste.py`.

| Campo del portal | Qué poner |
|---|---|
| Archivo | el `.iq` de arriba (7.5 MB, 160 dispositivos, incluidos los 16 Edge) |
| Versión | `1.1.0` (sale del manifiesto) |
| Nombre (EN / ES) | déjalo como está (están al principio de `PASTE_IN_PORTAL.txt` por si el portal los pide) |
| Descripción EN / ES | bloques `DESCRIPTION` de `PASTE_IN_PORTAL.txt` (2798 y 3133 caracteres; el límite es 4000) |
| Novedades EN / ES | bloques `WHAT'S NEW` de `PASTE_IN_PORTAL.txt` |
| Categoría, precio, idiomas | sin cambios (Health & Fitness / Running, gratis, EN + ES) |
| Dispositivos | se calculan solos desde el `.iq`: comprueba que aparecen los Edge (530, 540, 550, 830, 840, 850, 1030 y variantes, 1040, 1050, 1060, Explore 2/3/3 Plus, MTB) |

Los textos nuevos dicen, en este orden: qué es la beta, **qué está y qué no está
verificado**, el juego de bici de Edge, cómo funciona y los requisitos. No les
quites el bloque "BETA: WHAT IS AND IS NOT VERIFIED".

## 2. Imágenes

Todas son RGB opacas y están por debajo de los límites del portal
(cover 300 KB, hero 2 MB, screen 150 KB).

| Slot | Qué hacer |
|---|---|
| Cover 500×500 | sin cambios (`store/cover_500x500.png`) |
| Hero EN / ES 1440×720 | sin cambios. Ojo: dicen "Live DFA α1 for Running" / "para Correr"; no hay hero específico de bici (pendiente, opcional) |
| Screens 1 a 5 (reloj) | déjalas si el portal admite 9 imágenes. Si hay límite, quita primero la 4 y la 5 (diseños y FIT del reloj) |
| **Screens 6 a 9 (nuevas, Edge)** | añádelas: `store/screen_6_edge_bike_aerobic.jpg`, `screen_7_edge_bike_threshold.jpg`, `screen_8_edge_bike_quality_gate.jpg`, `screen_9_edge_bike_two_fields.jpg` |

Las capturas 6 a 9 son del **simulador** (Edge 540, datos de reproducción de
prueba) y lo dicen en el pie de cada imagen. Cuando tengas capturas del Edge real
con un ride, sustitúyelas: `RAW_OUT=store/edge scripts/screenshots.sh …` y
`python3 scripts/render_edge_store_assets.py` (comandos en `UPLOAD_GUIDE.md`).

## 3. Qué NO cambiar ni afirmar

- Nada de "validado", "de laboratorio", "igual que Kubios" ni "mejor que otras
  apps". Sigue sin haber referencia ECG ni salida real con Edge.
- No digas que el Edge funciona "con cualquier sensor": ANT+/BLE junto al sensor
  del propio Edge no está probado.
- No toques la ficha pública (1.0.0) hasta que la beta se haya probado.

## 4. Después de subir: probar en tu Edge 540

1. Instala la beta desde Garmin Connect / Connect IQ en el Edge.
2. En el Edge: perfil de ciclismo → pantallas de datos → añade el campo
   TrueAlpha1 (1 campo grande se ve mejor; también valen 2, 3 y 6).
3. Ajustes de la app: *Junto a alpha1* = **Auto**. Si no sale el juego de bici,
   prueba **Bici** forzado y anota qué pasa. *Promedio de potencia*: 3 s;
   *Alpha1 móvil*: 3 min.
4. Rueda con banda de pecho (RR) y medidor de potencia. Si es posible, graba
   también con los campos nativos de potencia a 3 s y potencia de vuelta en la
   misma pantalla, para compararlos.
5. Pulsa lap varias veces. El α1 de vuelta no debe mostrar valor en los primeros
   120 s de cada vuelta.
6. Sube el FIT a https://truealpha1.jonramos.dev (Lab): comprueba potencia, NP,
   vueltas y los umbrales en vatios con su IC.

La lista completa de comprobaciones es el **experimento (h)** de
`docs/REAL_WORLD_VALIDATION.md`. Lo que más ayuda como resultado: modelo y
firmware del Edge, el FIT, y si el modo Auto detectó la bici.

## 5. Código y ramas

- Rama `beta/edge-bike` en los dos repos (reloj y analizador), con PR en borrador
  hacia `main`.
- El repo público conserva un `id` placeholder en `manifest.xml` (para instalar
  por USB no hace falta el UUID del portal); cambia `id` solo en local al
  exportar un `.iq` y no hagas commit de él.
- El analizador no tiene ese problema: se puede fusionar cuando quieras que el
  Lab público muestre vatios, FTP y deriva por fatiga.
