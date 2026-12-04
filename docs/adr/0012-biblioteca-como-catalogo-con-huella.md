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

## Anotación (2026-12-04): la tarea 8, carpetas, escaneo y huella

- **La huella** está en `modules/fingerprint.py`, con el mismo método del prototipo (comprobado: da el mismo resultado
  en los ocho formatos). Sus pruebas fabrican los archivos byte a byte, sin `ffmpeg` ni música real.
- **Se guarda la versión del método** con cada huella (`fp_version`; ahora 1). Si el método cambia, se sube la versión y
  el siguiente escaneo recalcula las huellas antiguas. **Descartado no guardarla:** un cambio del método haría que
  ningún archivo coincidiera, sin forma de saber por qué.
- **Si la huella falla, la ficha se crea igual, sin huella:** solo admitirá el enlace manual. No se reintenta hasta que
  el archivo o el método cambien.
- **Reescaneo rápido:** con la misma ruta, tamaño, fecha y versión del método, el archivo no se vuelve a leer. Si solo
  cambian la fecha o el tamaño, la ficha no cuenta como cambiada.
- **Carpetas una dentro de otra (decisión del autor):** una carpeta dentro de otra
  ya añadida se rechaza, porque sus archivos ya se escanean con la de fuera y tendrían dos fichas. Una que contiene
  carpetas ya añadidas las **absorbe**: sus fichas pasan a la nueva tal cual, con lo escrito a mano. **Descartado**
  rechazar también ese caso: obligaría a quitar antes las de dentro, y eso borra sus fichas.
- **Quitar una carpeta borra sus fichas** (decisión del autor). Es un acto explícito: la pantalla enseñará antes
  `removal_impact` (cuántas fichas y cuántas con datos escritos a mano) y pedirá confirmación. **Descartado** dejarlas
  huérfanas: quitar una carpeta no serviría para limpiar.
- **Nunca se pierde una ficha al escanear:** lo que no aparece en un recorrido completo queda «no encontrado». Un
  escaneo cancelado, o con subcarpetas que no se pudieron leer, no marca nada; una carpeta que no está (disco
  desconectado) marca todas sus fichas, y vuelven al conectarlo.
- **Un archivo movido o renombrado es, de momento, una ficha nueva** y la antigua queda «no encontrada». Emparejarlos es
  la tarea 9 (hay un índice por huella para ello).

## Anotación (2026-12-04): la tarea 9, relocalizar

- **Relocalizar es que la ficha antigua pase al archivo** y la recién creada se borre: se conservan el id (al que
  apuntarán las tracklists), la fecha de alta y lo escrito a mano; las etiquetas no escritas a mano se toman del
  archivo. **Descartado** lo contrario (quedarse con la nueva y copiar los datos): habría que rehacer cada referencia.
- **Solo se empareja sin dudas**, al final de cada escaneo: la ficha creada en ese escaneo tiene huella y la única otra
  con esa huella y la misma versión del método está «no encontrada». Dos copias, dos fichas perdidas con el mismo audio o
  una copia que ya estaba son **dudas** (`relocation_doubts()`), que se calculan de la base cada vez y no se pierden al
  cerrar la app. El usuario las resuelve con `relink`.
- **Una ficha de una carpeta que no está (disco desconectado) no se empareja sola:** el archivo nuevo puede ser una
  copia del disco, y al volver a conectarlo habría dos archivos para una ficha. Queda como duda.
- **Un escaneo cancelado** no da nada por perdido, así que no empareja; en el siguiente, la ficha nueva ya no es nueva
  y el caso queda como duda. **Descartado** guardar qué fichas son «nuevas» entre escaneos: más estado para un caso raro.
- **Enlace manual** (`library_scan.link_file`): el usuario elige el archivo, sin mirar la huella (sirve para un archivo
  convertido, que tiene otra). Tiene que estar en una carpeta del catálogo; si ya tenía ficha, esa se borra.
- **Nunca por el nombre:** no se usa la búsqueda de `ds.resolve_path`. Un archivo con el mismo nombre y otro audio no se
  empareja (probado).
- Queda para la pantalla poder decir «son distintos» a una duda; hoy sigue saliendo hasta que se enlaza.
