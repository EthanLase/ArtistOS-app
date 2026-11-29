# 0012. La biblioteca es un catálogo: los archivos no se mueven y se reconocen por su huella

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/laselecta.py` (lo que hay hoy). Diseño en [laselecta.md](../modulos/laselecta.md)

## Contexto

LaSelecta muestra hoy una sola carpeta y la relee en cada visita: no hay fichas que duren. Se quiere que sea la
biblioteca maestra del artista, y cada persona ordena sus carpetas a su manera. Además, cuando un archivo de una
tracklist no aparece, no hay forma de volver a localizarlo.

## Decisión

- La app lleva un **catálogo**: el usuario añade las carpetas que quiera y los archivos **se quedan donde están**.
  Organizar es ordenar fichas.
- Cada archivo se identifica además por una **huella del audio**, que no cambia al editar sus etiquetas. Al reescanear,
  un archivo movido o renombrado que coincide sin dudas recupera su ficha.
- Con varias candidatas, la app **pregunta**. Siempre hay enlace manual.
- Las tracklists apuntan a la ficha, así que relocalizar una vez las arregla todas.

## Alternativas descartadas

- **Biblioteca gestionada** (la app copia o mueve la música a su carpeta): duplica espacio o rompe las rutas que usen
  otros programas.
- **Mixta** (catálogo con opción de copiar al importar): dos comportamientos que explicar, programar y probar. Se puede
  ampliar hacia ella más adelante.
- **Reconocer solo por la ruta:** reordenar una carpeta grande obligaría a enlazar a mano archivo por archivo.
- **Escribir un identificador dentro de cada archivo:** modifica la música, no sirve si no se puede escribir en ella y
  otro programa podría borrarlo.

## Consecuencias

- Convertir o volver a exportar un archivo da otro archivo: hay que enlazarlo a mano.
- El primer escaneo cuesta más. Solo se ha medido el cálculo de la huella (abajo), no un escaneo completo.
- Cómo se calcula la huella en cada formato se decidió con la prueba de la tarea 4 (abajo).
- Si el método cambia, las huellas guardadas dejan de coincidir. Conviene guardar con cada una la versión del método; se
  decide en la tarea 8.

## Resultado de la prueba (tarea 4, 2026-11-29)

La decisión se mantiene. La huella se puede calcular en los ocho formatos de `AUDIO_EXTS` **solo con la librería
estándar y sin decodificar**: es un SHA-256 que empieza por el tipo de contenedor y sigue con la parte de audio del
archivo.

| Formato | Qué entra en la huella |
|---|---|
| MP3 y AAC | Lo que queda tras quitar las etiquetas ID3v2 del principio (y su relleno) y las del final: ID3v1, ID3v1 ampliada, Lyrics3v2, APE e ID3v2 añadida |
| FLAC | Lo que sigue a los bloques de metadatos, sin las etiquetas del final |
| WAV | Solo los bloques `fmt ` y `data` |
| M4A | Solo las cajas `mdat` |
| OGG y Opus | Los paquetes reconstruidos, cada uno con su longitud delante, sin los de comentarios |
| WebM | Los datos de cada bloque, sin número de pista, marca de tiempo ni opciones |

Si un archivo no se entiende, el cálculo falla: en el catálogo, ese archivo solo admitiría el enlace manual.

**En PC, con ruido generado por `ffmpeg`:**

- En los ocho formatos, la huella **no cambió** con las ediciones de etiquetas y carátulas probadas (con `mutagen`) ni al
  rehacer el archivo con `ffmpeg -c copy`.
- Una copia con otro nombre dio la misma huella; otro audio y el mismo audio recortado dieron otra.
- Una canción de 4 minutos tardó de 4 a 28 ms. WebM fue el formato más lento (unos 118 MB/s); los demás, de 530 a
  2000 MB/s. Seguramente los archivos estaban en caché: **no mide el disco**.
- Con 2128 archivos cortados, corrompidos o con basura, siempre devolvió una huella o un error controlado, en 10 ms como
  máximo. Ningún archivo cortado dio la huella del original.

**En aparatos reales:**

- Móvil (Android 16): hasta 14 archivos de prueba (114 MB) en 0,56 a 0,92 s, unos 120 a 200 MB/s, sin fallos. **No se
  compararon sus huellas con las del PC.**
- PC (`.exe`): 30 archivos de una carpeta de música del autor (194 MB) en 0,11 a 0,27 s, sin fallos.

**Estimación del primer escaneo, no medida:** al ritmo más bajo del móvil, 10 GB serían alrededor de un minuto y medio
solo en huellas. No incluye leer etiquetas, ni un disco externo o sin caché.

**Límites:**

- Un archivo cortado suele dar **otra huella sin ningún error**. En MP3 y AAC, cualquier contenido da una huella: la
  huella no sirve para saber si un archivo está sano.
- Sin probar: los WebM que descarga `yt-dlp` y las etiquetas que escriben los programas de DJ.

El prototipo es `spike/huella.py`, en la rama `spike/tarea-4`, que **no se fusiona**. La tarea 8 lo reescribe como
módulo con sus pruebas, así que la rama no debe borrarse antes.
