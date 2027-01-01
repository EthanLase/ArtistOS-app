# LaSelecta: backlog

Tareas del rediseño en el orden en que deben hacerse. Cada una es **un PR** desde su propia rama (la 4, uno por prueba
más el de resultados). Diseño en [laselecta.md](laselecta.md); decisiones en los ADR 0011–0019.

## Definición de terminado (vale para todas)

| Qué | Cuándo |
|---|---|
| Rama, PR y CI en verde | Siempre |
| Resumen de archivos y decisiones antes de escribir código; cambios mínimos | Siempre |
| Pruebas de la lógica; una suite nueva se añade a `.github/workflows/ci.yml`, al README y a CLAUDE.md | Al cambiar código |
| `ruff check .` limpio | Al cambiar código |
| Textos nuevos o rehechos con `t()` | Desde la tarea 1 |
| ADR nuevo, o anotación en el que corresponda | Al elegir entre alternativas |
| Documentación al día en el mismo PR | Al cambiar lo que describe |
| `requirements*.txt` y lockfiles regenerados | Al añadir o cambiar dependencias |
| Lista de lo **no** verificado (Flet real, `.exe`, Android) | Siempre |
| La app sigue funcionando entera | Siempre |

- Las pruebas usan datos y archivos inventados, en carpetas temporales. **Nunca el `artist_os_data.json` real ni música
  real.**
- La interfaz se prueba en PC antes de fusionar: Flet simulado no detecta todos los fallos.
- En cada PR se explica qué cambia, por qué y cómo se comprueba.
- Al terminar cada entrega se valora publicar una versión. El tag lo crea el autor.

---

## Entrega 1: base de traducción

### 1. `feat(i18n): base de traducción y «Desconocido» fuera de los datos` — hecha el 2026-11-28

- **Qué:** `modules/i18n.py` con `t(clave, …)` y plurales, y el diccionario español. `"Desconocido"` deja de guardarse y
  de usarse como condición en `laselecta.py` y `tracklists.py`: artista y álbum vacíos, mostrados traducidos.
- **Hecho cuando:** hay pruebas de huecos, plurales y clave inexistente; una prueba recorre el código y falla si una
  clave usada no está en el diccionario; ordenar, «Añadir temas» y exportar se comportan igual que antes; un
  `"Desconocido"` guardado en una tracklist antigua se trata como vacío.
- **JSON:** sin cambios de esquema.
- **Excepción acordada a «igual que antes»:** en el CSV, el artista y el álbum desconocidos salen vacíos (antes,
  «Desconocido»). Tampoco los encuentra ya el buscador por esa palabra.

## Entrega 2: copia segura de Gig Sync

### 2. `feat(usb): copia verificada en un módulo propio` — hecha el 2026-11-28

- **Qué:** `modules/usb_copy.py`, sin interfaz: plan de copia (qué falta, qué ya está igual, nombres que chocan,
  originales no encontrados) y copia a un archivo temporal que solo recibe su nombre definitivo tras comprobar tamaño y
  contenido. Partir del método de `sync_files.DiskFiles.receive`.
- **Hecho cuando:** `modules/test_usb_copy.py` cubre copia a medias, versión distinta con el mismo nombre (no se pisa),
  dos temas con el mismo nombre de archivo (se copian los dos y repetir no los duplica), original que falta, disco sin
  espacio o desconectado a mitad, y cancelar. Ningún caso deja un archivo a medias con el nombre definitivo.
- **Añadido al concretarla** (ADR 0018): registro en el destino para actualizar las copias propias y no duplicar un tema.
  La desconexión y el disco lleno están probados **simulados**.

### 3. `fix(laselecta): Gig Sync usa la copia verificada` — hecha el 2026-11-28

- **Qué:** la pantalla actual usa el módulo, con progreso, cancelar y una sola copia a la vez. Estados distintos para «sin
  comprobar», «igual», «falta», «hay otro archivo con ese nombre» y «original no encontrado»; resumen al terminar, que
  diga qué se actualizó y qué entró con otro nombre. Un original que falta **no** puede sustituirse por otro del mismo
  nombre: `ds.resolve_path` lo hace como último recurso y aquí no debe usarse. A `usb_copy` se le pasa la ruta esperada
  aunque el archivo no esté. Avisar de que hay que expulsar el USB antes de quitarlo.
- **Hecho cuando:** pruebas de la pantalla con `fake_flet`; **probado por el autor en PC con un USB real**; quitado el
  aviso sobre el verde en CLAUDE.md y en el diseño.

### Adelantado: `feat(laselecta): buscar un original que falta` — hecho el 2026-11-28

No estaba en el backlog: salió al probar la tarea 3 con un USB real. «Buscar archivo» en lo que falte, en Tracklist y en
Gig Sync (escritorio), con confirmación, y «Buscar todos los que faltan» en un solo recorrido, con pantalla de revisión.
Además, Tracklist deja de sustituir un original por otro del mismo nombre (ADR 0020).
No usa huella ni catálogo: las tareas 9 y 10 siguen enteras y rehacen este enlace sobre las fichas. El autor lo probó en
PC mientras se construía y la última versión le funciona (sin detallar los pasos).

## Entrega 3: pruebas de riesgo

### 4. `spike: lo que hay que saber antes de construir` — hecha el 2026-11-29

Prototipos en ramas `spike/…` que **no se fusionan**. Lo que se aprenda se anota en los ADR en un PR de documentación.

| Prueba | Pregunta | Cómo se sabe |
|---|---|---|
| **SQLite** | ¿Funciona `sqlite3` en el `.exe` y en el APK, y persiste? | APK de prueba con **otro identificador**, que instala el autor; nunca llega a `main` |
| **Huella** | ¿Cómo calcularla en cada formato de `AUDIO_EXTS` sin `librosa`, para que no cambie al editar etiquetas? | Con archivos generados para la prueba; medir el tiempo por archivo y estimar el primer escaneo |
| **Lista grande** | ¿Aguanta Flet una lista de miles de filas, o hacen falta tandas? | Datos inventados, en PC y móvil |
| **Arrastre** | ¿Sirven `Draggable` y `DragTarget` para reordenar sin estorbar al desplazar? | En PC y móvil |
| **Carpeta en Android** | Con Flet 0.25.0, ¿se puede elegir una carpeta, listar y leer sus audios, y seguir haciéndolo tras cerrar la app? ¿Qué permisos pide? | APK de prueba con **otro identificador**, en el móvil del autor, con archivos generados para la prueba |

- **Carpeta en Android** se añadió el 2026-11-28, al probar el autor la 0.7.0: echa en falta elegir carpeta en la
  Biblioteca del móvil. Hoy el botón está oculto a propósito fuera del escritorio. La prueba **no mete la función en la
  primera versión** del catálogo: sirve para decidirlo con datos antes de construir las tareas 8 y 10.
- **Hecho cuando:** cada pregunta tiene respuesta escrita, con lo medido. Si una falla, se revisa su ADR **antes** de
  seguir.

**Resultado:** ninguna obligó a cambiar una decisión de los ADR. La rama de pruebas es `spike/tarea-4`: no se fusiona, y
no debe borrarse hasta que la tarea 8 reescriba la huella.

| Prueba | Respuesta | Detalle y límites |
|---|---|---|
| SQLite | Funciona en el `.exe` y en el APK, y persiste al reabrir | [ADR 0014](../adr/0014-catalogo-en-sqlite.md) |
| Huella | Posible en los ocho formatos solo con la librería estándar | [ADR 0012](../adr/0012-biblioteca-como-catalogo-con-huella.md) |
| Lista grande | Hacen falta tandas, y sin ampliar en el sitio la lista en pantalla | [Diseño, §6](laselecta.md#6-plataformas) |
| Arrastre | Sirven; solo desde un asa | [Diseño, §3](laselecta.md#tracklist) |
| Carpeta en Android | Se elige, se lee y se vuelve a leer al reabrir, con permisos de audio y vídeo | [ADR 0015](../adr/0015-biblioteca-independiente-por-dispositivo.md) |

### Antes de la 5: `fix(laselecta): las listas aguantan repintados a la vez` — hecho el 2026-11-29

Salió al aplicar a la app lo aprendido sobre listas. `render_library` vaciaba la lista en pantalla y la volvía a llenar
fila a fila, y cada letra escrita en el buscador la llamaba desde un hilo distinto.

- **Reproducido** antes del arreglo, con la pantalla real y Flet 0.25.0, sin ventana, con la conexión simulada y archivos inventados:

  | Temas | Ritmo de escritura | Resultado |
  |---|---|---|
  | 300 | De una en una, y una letra cada 120 ms | Bien |
  | 300 | Una letra cada 30 ms | Falló en 1 de 2 intentos |
  | 1000 | Una letra cada 120 ms | Falló en los 2 intentos, con filas repetidas |

- Al fallar, quedaban en la lista filas sin identificador y `page.update()` lanzaba `AssertionError`. También apareció
  un `RuntimeError` al recorrer los botones de reproducir mientras otro hilo los cambiaba.
- `_upd` solo anota esos errores de refresco como `debug`, que por defecto no llega al registro.
- **Arreglo:** cada lista se prepara aparte y **sustituye** a la de pantalla, en la Biblioteca, la tracklist, «Añadir
  temas», el registro de Descargas, Gig Sync y «Buscar archivo». Un cerrojo en `laselecta.py` y otro en Gig Sync evitan
  que dos repintados se mezclen. En Gig Sync, además, una revisión lenta podía dejar en pantalla la tracklist que ya no
  estaba elegida.
- **Pruebas:** `modules/test_live_lists.py`, con el Flet real. Sus 10 pruebas fallan con el código anterior y pasan con
  el arreglo. La reproducción de la tabla ya no falla.
- **Sin añadir:** tandas en la Biblioteca actual, que se rehace en la tarea 11.
- **Sin comprobar:** que el fallo llegara a verse en la app real. No se han revisado las listas de los demás módulos.
- **Probado por el autor en PC**, ejecutando desde el código, antes de fusionar: muy fluido, respeta los cambios de
  tamaño de la ventana, la búsqueda es rápida y puede buscar un artista y escuchar su música. Sin detalle de «Añadir
  temas», las flechas de la tracklist, Gig Sync ni «Buscar archivo».

### Antes de la 5: `fix(serato): exportar sin pisar listas, una parte por disco` — 2026-11-29

Salió al preguntar el autor si Gig Sync podría dejar la lista para Serato en el USB. Detalle y lo visto con Serato,
en el [ADR 0021](../adr/0021-exportar-a-serato-sin-pisar-listas.md).

- **Qué:** la exportación a Serato de Tracklist guarda una parte en cada disco y, antes de reemplazar una lista,
  pregunta y guarda una copia. El código de Serato pasa a `modules/serato.py`.
- **Pruebas:** `modules/test_serato.py` (carpetas temporales) y una con el Flet real para el botón «Exportar».
- **Probado por el autor en PC (2026-11-29):** exportar, cambiar el orden y reemplazar; la app preguntó y la copia
  conserva el orden anterior (comprobado en los archivos).
- **Sin comprobar:** una lista exportada desde Tracklist en otro ordenador (las de Gig Sync sí se han visto, ver
  abajo); un disco que nunca haya usado Serato; una lista repartida en varios discos.

### Antes de la 5: `feat(gigsync): listas para Serato y M3U8 en el USB` — implementado el 2026-11-29

Aprobado por el autor. Adelanta parte de lo que el diseño dejaba en «Después». Las reglas y lo descartado, en el
[ADR 0022](../adr/0022-listas-de-gig-sync.md).

- **Qué:** una casilla en Gig Sync; al sincronizar deja una lista para Serato en la raíz del disco y un M3U8 en
  `ArtistOS-listas`, apuntando a las copias. No pisa nada que no haya escrito ArtistOS.
- **Pruebas:** `modules/test_gig_lists.py` (discos inventados en carpetas temporales) y la casilla en
  `modules/test_gig_sync.py`.
- **Probado por el autor (2026-11-29):** dijo que las pruebas con el USB fueron bien y que en otro ordenador Serato
  reconoce las tracklists, sin detallar pasos ni la edición de Serato.
- **Sin comprobar:** un disco que nunca haya usado Serato; que algún programa lea el M3U8. No constan por separado la
  actualización con copia, la creación de «(2)» ni la casilla desactivada.

## Entrega 4: base del catálogo

### 5. `refactor(downloads): el descargador, en su propio módulo` — hecha el 2026-11-30

- **Qué:** Descargas sale de `laselecta.py` a un módulo propio, **sin cambiar su comportamiento** (ADR 0019).
- **Hecho cuando:** pasan las pruebas actuales; el descargador no importa código de la biblioteca y avisa de una
  descarga terminada con una función que recibe; descarga y búsqueda desde Spotify probadas en PC.
- **Pruebas:** `modules/test_downloads.py` (sin red, con `yt-dlp` simulado; incluye la de independencia) y, en
  `modules/test_laselecta_analysis.py`, que la biblioteca solo se reescanee si la descarga cae en su carpeta.
  Decisiones, en la anotación del [ADR 0019](../adr/0019-descargas-se-mantiene-aislada.md).
- **Probado por el autor en PC el 2026-11-30,** antes de fusionar: el primer intento de descarga dio un error y después
  todo funcionó bien, sin detallar los pasos. El registro de la app lo recoge: YouTube pidió confirmar que no era un
  bot.
- **Fallos anteriores que no toca:** «Cancelar» no hace nada y falta el botón de la carpeta de salida. Su arreglo va
  aparte, después de esta tarea (`fix(downloads)`, 2026-11-30; probado por el autor en PC antes de fusionar, sin
  detallar los pasos; ver la anotación del ADR 0019).

### 6. `feat(catalog): base SQLite con esquema versionado`

- **Qué:** `modules/catalog.py`: crear y abrir `artist_os_catalog.db`, `PRAGMA user_version`, migraciones con copia
  previa y acceso desde hilos (punto de partida: una conexión por hilo en modo WAL, ADR 0014). Antes, decidir qué hacer
  si la carpeta de datos se sincroniza con la nube. **En el mismo PR:** el catálogo y sus copias en `.gitignore` y en las exclusiones de
  `flet build`. Revisar de paso que las copias `.vN.bak` e `.import-*.bak` del JSON, que hoy **no** figuran en esas
  exclusiones, tampoco puedan empaquetarse.
- **Hecho cuando:** `modules/test_catalog.py` cubre base nueva, migración con copia, migración que falla (no deja nada a
  medias) y archivo de una versión más nueva; comprobado cómo trata las exclusiones `flet build` (si admite comodines).
- **Hecha el 2026-12-04** (`modules/catalog.py`). Nube: se detecta por la ruta y se avisa en el registro, sin bloquear
  (decisión del autor). `flet build` 0.25.0 no admite comodines: las copias van en `catalog_backups/`. Las copias
  `.import-*.bak` del JSON siguen sin poder excluirse (ver CLAUDE.md).

### 7. `feat(catalog): copia de seguridad, exportación e importación` — hecha el 2026-12-04

- **Qué:** copia coherente de la base, exportar a un archivo e importar validando antes de tocar nada y guardando lo
  anterior. El botón va en LaSelecta.
- **Hecho cuando:** ida y vuelta sin pérdidas; un archivo dañado o de otra versión no cambia nada. Desde aquí, **toda
  tarea que añada datos los incluye** en la exportación y lo prueba.
- **Implementada el 2026-12-04** (`catalog.export_to`, `check_file`, `import_from` y `backup_to`; botones «Exportar
  catálogo» e «Importar catálogo» en la Biblioteca). El archivo exportado es una copia de la propia base, así que una
  tabla nueva viaja sola; para cumplir la regla basta con añadir sus filas a la prueba
  `test_every_table_travels_with_every_kind_of_value` de `modules/test_catalog.py`. Un archivo más nuevo se rechaza; uno
  más antiguo se pone al día en una copia temporal. Importar sustituye el catálogo entero y guarda antes el actual en
  `catalog_backups/` (las 5 últimas). En Android solo se importa, como en el Hub. Decisiones en la anotación del
  [ADR 0014](../adr/0014-catalogo-en-sqlite.md). **Probada por el autor en PC el 2026-12-04**, antes de fusionar:
  exportar, importar ese mismo archivo y rechazar uno que no es un catálogo.

### 8. `feat(catalog): carpetas, escaneo y huella` — implementada el 2026-12-04

- **Qué:** añadir y quitar carpetas, escanear en un hilo con progreso y cancelar, crear fichas con las etiquetas del
  archivo y su huella (método del ADR 0012; decidir ahí si se guarda su versión). Sin interfaz nueva.
- **Hecho cuando:** reescanear no duplica fichas ni borra ninguna; lo que no aparece queda «no encontrado» (también una
  carpeta entera, como un disco desconectado); quitar una carpeta con datos escritos a mano avisa de lo que se pierde; no
  se modifica ningún archivo.
- **Implementada el 2026-12-04:** `modules/fingerprint.py` (la huella del prototipo, con `METHOD_VERSION`),
  `modules/library_scan.py` (el escaneo, sin Flet) y el esquema 2 de `modules/catalog.py` (tablas `folders` y
  `tracks`, con migración desde el 1). Suites nuevas `test_fingerprint` (21) y `test_library_scan` (39); en
  `test_catalog`, la migración y las tablas nuevas en la prueba de exportación. Decisiones en la anotación del
  [ADR 0012](../adr/0012-biblioteca-como-catalogo-con-huella.md): se guarda la versión de la huella; una carpeta dentro
  de otra se rechaza y una que contiene a otras las absorbe; quitar una carpeta borra sus fichas (la pantalla avisará
  antes con `removal_impact`).
- **Medido en PC, sin interfaz:** 2000 FLAC fabricados (400 MB) en 9,1 s el primer escaneo y 0,2 s el reescaneo, con
  los archivos seguramente en caché. **Sin probar** en Android ni con un disco externo.
- Como no tiene interfaz, **no hay nada que probar en pantalla**: la app no lo usa hasta la tarea 10. El autor decidió
  borrar la rama `spike/tarea-4` el 2026-12-04.

### 9. `feat(catalog): relocalizar archivos`

- **Qué:** emparejar por huella los archivos movidos o renombrados; devolver las dudas para que decida el usuario; enlace
  manual.
- **Hecho cuando:** pruebas de movido, renombrado, etiquetas editadas, copias duplicadas (pregunta, no elige) y archivo
  convertido (no empareja). No se usa la búsqueda por nombre de `ds.resolve_path`.
- **Implementada el 2026-12-04** (`catalog.relocate`, `relocation_doubts`, `relink` y `attach_record`;
  `library_scan.link_file`). Al final de cada escaneo, una ficha nueva cuya huella coincide **solo** con la de una
  «no encontrada» recupera esa ficha (su id y lo escrito a mano); lo demás queda como duda. Decisiones en la anotación
  del [ADR 0012](../adr/0012-biblioteca-como-catalogo-con-huella.md). 17 pruebas nuevas en `test_library_scan` (55 en total)
  (movido, renombrado, a otra carpeta, etiquetas editadas, dos copias, dos perdidas, copia que ya estaba, convertido,
  mismo nombre con otro audio, sin huella, otra versión del método, disco desconectado, escaneo cancelado, enlace
  manual, errores y que no se toca ningún archivo). Sin interfaz: **no hay nada que probar en pantalla** hasta la 10.
- **Queda para la pantalla (10 u 11):** decir «son distintos» a una duda. Hoy la duda sigue saliendo hasta que se
  enlaza o se quita la carpeta.

### 10. `feat(laselecta): la app pasa a usar el catálogo`

- **Qué:** importar una vez las tracklists y el análisis de `data["laselecta"]` sin borrarlos; Biblioteca, Tracklist y
  Gig Sync leen del catálogo; «Añadir carpeta» en escritorio; «Buscar archivo» en lo que falte; Ajustes enseña dónde
  están los datos y, en PC, abre la carpeta.
- **Hecho cuando:** pruebas de la importación con un JSON inventado (rutas relativas, absolutas y heredadas, archivos
  que faltan, `"Desconocido"`, repetir no duplica); el JSON queda igual y `schema_version` no cambia; el autor hace una
  copia de sus datos y comprueba en PC que siguen sus tracklists y su análisis.
- Es la tarea más grande: **si no cabe en un PR revisable, se divide** (importación primero, pantallas después).
- **Se divide en dos PR** (decisión del autor, 2026-12-04: dos solo si es útil de verdad; lo es porque el primero no
  cambia nada de lo que usa y el segundo, el delicado, llega más pequeño).
- **Parte 1, implementada el 2026-12-04:** esquema 3 del catálogo (`playlists`, `playlist_entries` y
  `legacy_analysis`), `modules/legacy_import.py` (lee el JSON; guarda `catalog.save_legacy_import`), enlace por la ruta
  al final de cada escaneo (`catalog.link_pending`) y, en Ajustes, «Dónde están tus datos» con «Abrir la carpeta» en
  el PC. Suite nueva `test_legacy_import` (20); en `test_catalog`, la migración desde el 2 y las tablas nuevas en la
  prueba de exportación; en `test_settings`, la sección nueva. Decisiones en la anotación del
  [ADR 0014](../adr/0014-catalogo-en-sqlite.md). **La app todavía no lanza la importación**: lo hará la parte 2, a la
  vez que las pantallas pasan a leer del catálogo; si no, lo cambiado en la pantalla vieja quedaría fuera. En pantalla
  solo cambia Ajustes. **Probada por el autor en PC el 2026-12-04**, antes de fusionar: la primera vez «Abrir la
  carpeta» no abría nada y sin error (`os.startfile`); desde que las carpetas se abren con `explorer`, sí se abre.
- **Parte 2, implementada el 2026-12-04:** la primera vez que se abre LaSelecta se añade al catálogo la carpeta de la
  biblioteca de antes y se importan las tracklists y el análisis (`laselecta.prepare_catalog`). La Biblioteca lee las
  fichas del catálogo y escanea sus carpetas en un hilo (`library_scan`), con progreso, «Cancelar» y un resumen
  (nuevos, movidos, no encontrados); el permiso de Android pasa a ese escaneo. «Cargar carpeta» pasa a ser «Añadir
  carpeta» (varias) y «Carpetas» las lista y deja quitarlas, avisando de lo que se pierde. El análisis y el género se
  guardan en la ficha (el análisis sigue escribiendo TBPM/TKEY en los MP3, como antes). Tracklist y Gig Sync trabajan
  con las tracklists del catálogo (`tracklists.catalog_load` y `catalog_save`); «Buscar archivo» sigue igual y lo que
  cambia se guarda en el catálogo. Un archivo movido que el escaneo relocaliza por su huella arrastra sus entradas.
  Pruebas: `test_legacy_import` (29) y, en `test_laselecta_analysis`, una clase nueva de la pantalla con el catálogo y
  las de antes adaptadas (cada prueba con su catálogo). Decisiones en la anotación del ADR 0014.
- **Queda fuera** (para la 11 o la 9): decir «son distintos» a una duda de relocalización y enseñar en la Biblioteca
  las fichas «no encontradas»; hoy solo se ven las que están.
- **Falta la comprobación del autor** con una copia de sus datos: abrir LaSelecta y ver sus tracklists, su BPM y su
  tonalidad.

### 10 bis. `feat(library): elegir carpetas en Android`

Se añadió el 2026-11-29, con el resultado de la tarea 4; no se renumeran las demás.

**Adelantada el 2026-12-04** (el autor echaba en falta el botón en el móvil), sobre la Biblioteca actual: al hacer la
10 habrá que llevar la comprobación del permiso al escaneo del catálogo. Código y pruebas hechos
(`modules/media_access.py`). **Probada por el autor con un APK en su móvil el 2026-12-04** (PR #70): funciona, y con la
biblioteca cargada también pudo crear tracklists.

- **Qué:** «Añadir carpeta» también en Android, pidiendo los permisos de audio y vídeo, sin el de todos los archivos
  (anotación del ADR 0015). Añade `flet_permission_handler` y los permisos a `pyproject.toml`.
- **Hecho cuando:** pruebas de los estados sin permiso, con solo audio y con los dos; sin permiso, un reescaneo **no**
  marca nada como «no encontrado»; se avisa de que sin el de vídeo pueden faltar los `.webm`; el autor lo prueba con un
  APK, también al cerrar y volver a abrir la app.

## Entrega 5: pantalla de biblioteca

### 11. `feat(library): lista con búsqueda y filtros`

- **Qué:** pantalla nueva en su módulo: columnas, búsqueda, orden (incluido Camelot), filtros por tipo, etiqueta y
  carpeta; vista de móvil. Cargada por tandas, cumpliendo la regla del [diseño, §6](laselecta.md#6-plataformas).
- **Hecho cuando:** búsqueda y filtros probados con miles de fichas inventadas; se anota cuánto tardan; no desborda a
  360 px.
- **Implementada el 2026-12-05.** `modules/library_list.py` (sin Flet: búsqueda, filtros, orden y tandas) y
  `modules/library_view.py` (la lista en pantalla, `LibraryList`); `laselecta.py` solo le pasa su cerrojo
  (`lists_lock`), el botón de reproducir y el menú de cada fila.
  - **Búsqueda:** título, artista, álbum, género y nombre del archivo; sin mayúsculas ni tildes (la ñ cuenta), y
    con varias palabras tienen que estar todas.
  - **Orden:** título, artista, BPM, tonalidad (rueda Camelot), duración, género, álbum, fecha de alta y carpeta;
    con el desplegable o pulsando la cabecera (otra vez, al revés). Sin el dato, al final en los dos sentidos; los
    empates, por título.
  - **Filtros:** carpetas (varias; ninguna marcada = todas), «solo sin BPM o tonalidad» y «ver las que no se
    encuentran» (lo que quedó pendiente de la 10: se ven atenuadas, sin reproducir ni menú). **Tipo y etiqueta
    pasan a la 12** (decisión del autor, 2026-12-05): el catálogo aún no los tiene y un filtro sin datos no se puede
    probar.
  - **Pantalla:** el panel de filtros va **encima de la lista**, no a un lado como en el boceto del diseño: con solo
    carpetas y dos interruptores no llena una columna. Abierto en PC y detrás del botón «Filtros» por debajo de
    600 px. Columnas BPM, tono, duración, género y carpeta; entre 600 y 900 px, sin género ni carpeta; por debajo de
    600, la fila de siempre con etiquetas. La barra de búsqueda salta de línea (`wrap`), que era el desborde
    pendiente en móvil (tarea 3 de `docs/estado.md`, §5).
  - **Tandas de 100:** al acercarse al final (`on_scroll`, a 400 px) y con el botón «Mostrar N más» al final de la
    lista. Repintar y añadir sustituyen la lista dentro de `lists_lock`.
  - **Tiempos** (`test_library_list`, contenedor Linux de la nube, Python 3.13, sin dibujar): con 10 000 fichas,
    índice de búsqueda 49 ms, búsqueda 6–9 ms, carpeta + sin analizar 3 ms, orden por título 23 ms, Camelot
    27 ms; con 5000, la mitad. La prueba falla por encima de 2 s.
  - Pruebas: suite nueva `test_library_list` (45) y 3 en `test_live_lists` con el Flet real (una tanda que llega
    mientras se envía la lista, que no se cambia en el sitio y búsqueda y tanda a la vez; se comprobó que fallan
    con un `extend`). En `test_laselecta_analysis` y `test_live_lists`, las anteriores adaptadas a la lista nueva.
  - **Sin comprobar:** Flet real en pantalla (columnas, cabecera, carga al bajar), el ancho real de 360 px (solo se
    comprueba que nada con `expand` va en una fila que salta y que el buscador cabe) y Android.

### 12. `feat(library): tipos y etiquetas`

- **Qué:** tipos iniciales y propios, etiquetas, tipo por defecto por carpeta.
- **Hecho cuando:** renombrar un tipo inicial no cambia cómo lo reconoce la app; un reescaneo no deshace cambios
  manuales; borrar un tipo en uso tiene un comportamiento definido y probado.
- **Va en dos PR** (decisión del autor, 2026-12-05): primero el catálogo y los filtros, sin pantalla; después la
  pantalla.
- **Parte 1 implementada el 2026-12-05.** Esquema 4 del catálogo (tablas `types`, `tags` y `track_tags`;
  `tracks.type_id` y `folders.default_type_id`), con copia antes de migrar, y filtros en `library_list.Query`.
  - **Tipos iniciales** con una marca interna (`beat`, `own_song`, `dj_music`, `sample`): renombrarlos solo cambia
    el nombre, y con un nombre vacío vuelven al de siempre (que traducirá la interfaz). **No se pueden borrar**: la
    tarea 15 necesita saber cuál es «Beat».
  - **Tipo de una ficha:** el elegido a mano (también «sin tipo» a propósito) o, si no, el **tipo por defecto de su
    carpeta**. El escaneo no lo toca, así que un reescaneo no deshace nada, y cambiar el de la carpeta solo mueve
    las fichas que no se tocaron a mano.
  - **Borrar un tipo en uso:** `type_usage` dice cuántas fichas y carpetas lo usan, para confirmar. Las fichas que lo
    tenían a mano vuelven al tipo de su carpeta; las carpetas que lo tenían por defecto se quedan sin, y sus fichas
    también.
  - **Etiquetas:** sin repetirse por mayúsculas ni tildes (la ñ cuenta); borrar una la quita de sus fichas.
  - **Filtros:** tipos, vale cualquiera de los marcados (con «Sin tipo»); etiquetas, tiene que tenerlas todas.
  - Al absorber una carpeta, sus fichas guardan el tipo que les daba; relocalizar conserva tipo y etiquetas.
  - **Tiempos** (`test_library_list`, contenedor Linux, Python 3.13, sin dibujar) con 5000 fichas: tipo 4 ms, dos
    tipos y una etiqueta 2 ms, dos etiquetas y búsqueda 1 ms.
  - Pruebas: 20 nuevas en `test_catalog` (migración 3 → 4, renombrar, reescaneo, borrar en uso, absorber,
    relocalizar, catálogo de solo lectura…) y 6 en `test_library_list`.
  - **Sin pantalla:** nada que probar en PC todavía. La parte 2 trae el menú de cada fila, los filtros, las columnas,
    el tipo por defecto en «Carpetas» y el diálogo «Tipos y etiquetas».
  - Fusionada (PR #83).
- **Parte 2 implementada el 2026-12-05.** Los diálogos, en un módulo nuevo, `modules/library_labels.py`
  (`LabelDialogs`); `laselecta.py` solo los conecta y `library_view.py` pinta columnas y filtros.
  - **Menú de cada fila:** «Tipo…» (el de su carpeta, uno de los tipos o «Sin tipo») y «Etiquetas…» (casillas y
    un campo para crear una nueva sin salir).
  - **«Tipos y etiquetas»** (botón de la Biblioteca): cuántas fichas tiene cada uno; renombrar, crear y borrar, con
    confirmación que dice qué pasa con las fichas y las carpetas. Los tipos iniciales tienen la papelera
    desactivada. Como Flet 0.25 no enseña bien dos diálogos a la vez, se cierra al abrir el siguiente y vuelve al
    terminar.
  - **«Carpetas»:** un desplegable con el tipo por defecto de cada carpeta.
  - **Lista:** columna Tipo en PC y con la ventana media, y Etiquetas solo en PC; en el móvil, tipo y etiquetas
    debajo del título. Filtros por tipo (con «Sin tipo»), etiqueta y carpeta **en columnas, una al lado de la otra**
    en PC (pedido por el autor al probarlo, 2026-12-05) y una debajo de otra en el móvil; el de etiquetas no sale si
    no hay ninguna. Un tipo o una etiqueta borrados dejan de filtrar.
  - **Ordenar por tipo** (también pedido al probarlo): por el nombre que se ve; sin tipo, al final.
  - Pruebas: 17 nuevas en `test_library_list` (8 de la lista y 9 de los diálogos, con el catálogo real en una
    carpeta temporal) y 1 en `test_laselecta_analysis` (menú, botón y desplegable de «Carpetas» con la vista
    entera). Los diálogos y la lista se construyeron también con el Flet real (sin dibujar) para comprobar los
    argumentos.
  - **Sin comprobar:** Flet real en pantalla (los diálogos, el `RadioGroup`, el desplegable dentro de «Carpetas»
    y las columnas nuevas), los 360 px reales y Android.
  - **Probada por el autor en PC** (2026-12-05); de esa prueba salieron los filtros en columnas y ordenar por tipo.
    Fusionada (PR #84).

### 13. `feat(library): selección múltiple`

- **Qué:** etiquetar, cambiar el tipo y añadir a una tracklist varias fichas.
- **Hecho cuando:** pruebas de la selección con filtros activos: se ve cuántas hay seleccionadas, también las ocultas.
- **Implementada el 2026-12-05.** En `library_view.py` (selección y barra) y `library_labels.py` (los diálogos de la 12
  aceptan varias fichas); `laselecta.py` solo pasa las acciones y coloca la barra encima de la cabecera.
  - **Casilla en cada fila**, menos en las que no se encuentran. La selección son ids y **no cambia al buscar ni al
    filtrar**; al recargar el catálogo se quitan las que ya no están.
  - **Barra** (solo con algo seleccionado): «N seleccionadas», «(M ocultas por la búsqueda o los filtros)», Tipo,
    Etiquetar, A tracklist, «Seleccionar las que se ven» (todas las del filtro, no solo la tanda cargada) y «Quitar
    selección».
  - **Las acciones van a todas las seleccionadas, también a las ocultas** (decisión del autor, 2026-12-05): por eso la
    barra dice cuántas no se ven.
  - **Tipo de varias:** si no todas tienen lo mismo, no sale nada marcado y no cambia nada hasta que se elige.
    **Etiquetas de varias:** casilla de tres estados; una etiqueta que solo tienen algunas sale a medias y no se toca
    si no se cambia.
  - Pruebas: 8 nuevas en `test_library_list` (6 de la selección y 2 de los diálogos con varias fichas) y 1 en
    `test_laselecta_analysis` (la barra con la vista entera y «A tracklist» con las dos fichas).
  - **Sin comprobar:** Flet real en pantalla (la casilla de tres estados, la barra que salta de línea) y Android.
  - **Probada por el usuario en PC y fusionada** (PR #85).

### 14. `feat(library): ficha y escritura a petición`

- **Qué:** ficha editable. Editar y analizar **dejan de escribir en los archivos**; «Escribir en los archivos», para una
  o varias fichas, con vista previa y aviso de formatos no admitidos.
- **Hecho cuando:** pruebas de que nada escribe sin pedirlo; un fallo en un archivo no para los demás y se informa; un
  reescaneo no pisa lo editado. Probado en PC **con copias** de archivos.
- **Implementada el 2026-12-05.** `modules/tag_writer.py` (sin Flet: vista previa y escritura por formato) y
  `modules/library_sheet.py` (la ficha y el diálogo de escritura); `library_view.py` añade `on_open` (pulsar el
  título) y la acción «Escribir en los archivos» en la barra; `laselecta.py` quita `write_genre` y «Editar género», y
  `write_analysis` solo guarda en el catálogo. Decisiones en la anotación del ADR 0013.
  - **Ficha:** se abre con el título o con «Ficha…» (sustituye a «Editar género»). Título, artista, álbum, género, BPM
    y tonalidad, editables; tipo, etiquetas, carpeta, ruta y si su formato se escribe, a la vista. «Guardar» cambia solo
    el catálogo; «Guardar y escribir en el archivo…» guarda y abre la vista previa. Título vacío o BPM que no sea un
    número de 1 a 999 no se guardan.
  - **Escribir:** primero lee todos los archivos en un hilo y enseña cuántos cambian, cuántos ya coinciden, los formatos
    que no se escriben, los que no están o no se pudieron leer, y campo a campo lo que cambia (hasta 30 archivos; del
    resto, cuántos). Nada se escribe hasta pulsar «Escribir N archivos». Con barra de progreso y «Parar»; al final,
    cuántos se escribieron y cuáles fallaron, con el motivo.
  - **Formatos:** MP3, FLAC, OGG y Opus, todos los campos; M4A, todos menos la tonalidad; WAV, AAC y WEBM, ninguno.
    Tipo y etiquetas nunca salen del catálogo.
  - Pruebas: suite nueva `test_tag_writer` (22: vista previa sin tocar nada, cada formato escrito y leído de vuelta, un
    fallo no para los demás, «Parar», archivo cambiado tras la vista previa, reescaneo tras editar y tras escribir, y la
    ficha y los diálogos con Flet simulado) y 1 en `test_laselecta_analysis` («Ficha…», el título y la barra). Las que
    escriben necesitan mutagen: en el CI corren en «Instalación desde cero».
  - **Sin comprobar:** Flet real en pantalla (la ficha, el diálogo que cambia de contenido mientras escribe), archivos
    reales del usuario, un archivo que se está reproduciendo (en Windows puede estar bloqueado: saldría como fallo),
    Opus escrito (solo se probó OGG Vorbis) y Android.
  - **Probada por el usuario en PC con copias y fusionada** (PR #87). Cierra la entrega 5.

## Entrega 6: parte creativa

### 15. `feat(library): usar un beat en un tema`

- **Qué:** «Usar en un tema», `beat_origin` y la lista de temas que usan cada ficha (ADR 0016).
- **Hecho cuando:** cargar otro beat desde LyriCraft vacía el origen; un id desconocido no falla ni se borra;
  `beat_origin` sobrevive a sincronizar; `SCHEMA_VERSION` sigue igual.
- **Implementada el 2026-12-06.** `modules/beat_use.py` (sin Flet: copiar, anotar y calcular qué temas usan cada
  ficha), `library_sheet.py` (diálogo «Usar en un tema», «Usado en» en la ficha), `laselecta.py` (opción en el menú de
  la fila), `lyricraft.py` (cargar otro beat vacía `beat_origin`), `producer.py` (los temas nuevos nacen con
  `beat_origin: ""`) y `data_store.project_folder` / `track_folder` (la carpeta de un tema, que antes calculaba solo
  `ControlRoomState.paths`). Decisiones del usuario (2026-12-06) en la anotación del ADR 0016:
  - **Solo en los beats:** «Usar en un tema…» sale en el menú de las fichas de tipo Beat (el inicial, se llame como se
    llame) cuyo archivo está, y en su ficha como «Guardar y usar en un tema…».
  - **Siempre copia** en `Proyectos/<álbum>/<tema>/`, también si el original ya está dentro de `Proyectos/` (otro
    tema). Si hay un archivo con el mismo nombre y es igual, se reutiliza; si es otro, la copia se llama «nombre
    (2).ext». La copia va a un `.part` y se renombra al terminar.
  - **Elegir el tema:** un desplegable con todos («Álbum › Carpeta › Tema»). Si el tema ya tiene beat, el diálogo avisa
    con su nombre antes de sustituirlo; el archivo anterior se queda en su carpeta.
  - **Usado en:** la ficha enseña los temas cuyo `beat_origin` es su id, calculados al abrirla.
  - Pruebas: suite nueva `test_beat_use` (16: copia y origen, subcarpetas, siempre copia, nombre repetido, fallos sin
    cambios ni archivos a medias, `songs_using`, esquema, id desconocido, exportar/importar, fusión con el otro
    dispositivo y la pantalla con Flet simulado), 2 en `test_controlroom` (cargar otro beat vacía el origen; los temas
    nuevos nacen con él y los antiguos no lo ganan al cargar) y 1 en `test_laselecta_analysis` (el menú de los beats).
  - **Sin comprobar:** Flet real en pantalla, la copia de un WAV grande (va en un hilo, sin barra de progreso), Android
    y la sincronización real con el móvil (probada con la fusión y `sync_files.referenced`, no de punta a punta). Un
    beat `.webm` se copia al tema pero «Copiar beats» no lo lleva al móvil (`sync_files.AUDIO_EXT`).
  - **Probada por el usuario en PC y fusionada** (PR #92, 2026-12-06).

### 16. `feat(library): origen y licencia`

- **Qué:** los cuatro campos de la ficha. Antes, acordar los tipos de licencia y si el justificante es una ruta, un
  enlace o ambos.
- **Hecho cuando:** son opcionales, migran el esquema del catálogo con su copia y van en la exportación.
- **Implementada el 2026-12-06.** Esquema 5 del catálogo (`catalog._create_v5`: cinco columnas de texto en `tracks`,
  `''` por defecto), `catalog.set_license` y `LicenseError`, y la sección «Origen y licencia» de la ficha
  (`library_sheet.py`); `laselecta.py` le pasa el selector de archivos. Decisiones del usuario (2026-12-06) en la
  anotación del ADR 0017:
  - **Tipos de licencia** (lista fija, se guarda la clave): propio, exclusiva, no exclusiva (lease), gratis con crédito,
    solo uso no comercial, libre de derechos, encargo o colaboración, y otra. Vacío = «Sin indicar». Los límites de
    cada lease van en Notas.
  - **Justificante: archivo y enlace**, dos campos. El archivo, con «Elegir archivo…» y «Abrir»; el enlace, solo
    http(s), se abre en el navegador.
  - No son etiquetas: ningún escaneo los toca, relocalizar los conserva y nunca se escriben en el audio. Cuentan como
    «escrito a mano» al quitar una carpeta.
  - Pruebas: 11 más en `test_catalog` (migración de la 4 con copia, guardar, valores erróneos, reescaneo, relocalizar,
    quitar carpeta, exportar/importar, catálogo más nuevo) y 7 en `test_tag_writer` (la ficha con Flet simulado: guardar
    sin tocar el archivo, enlace erróneo, elegir archivo, abrir el justificante).
  - **Sin comprobar:** Flet real en pantalla (la ficha es más larga: tiene scroll), abrir un PDF con `launch_url` y
    una ruta `file:` en Windows, el selector de archivos con la ficha abierta, y Android (la ruta que devuelve el
    selector puede ser una copia temporal y abrir archivos locales puede no funcionar).

### 17. `feat(library): fuentes de samples`

- **Qué:** crear, buscar y enlazar fuentes; fragmento y permiso en cada uso; ver dónde se usa una fuente; filtrar por
  estado del permiso. Antes, acordar los estados.
- **Hecho cuando:** la misma fuente en dos fichas puede tener permisos distintos; borrar una fuente en uso avisa; van en
  la exportación.
- **Implementada el 2026-12-06, en versión mínima** (el usuario la considera poco importante a este nivel de la app).
  Esquema 6 del catálogo (`catalog._create_v6`: `sample_sources` y `sample_uses`) y `modules/library_samples.py`.
  Decisiones del usuario (2026-12-06), en la anotación del ADR 0017:
  - **Estados del permiso** (se guarda la clave): sin indicar, no hace falta, pendiente, concedido y denegado.
  - **Justificante:** un solo campo de texto (enlace o nota); solo se abre si es http(s). Sin selector de archivos.
  - Una fuente necesita título o artista. Borrar una fuente en uso avisa con cuántos usos tiene y los quita también.
  - En la ficha, la lista de samples y «Guardar y editar samples…»; el botón «Fuentes de samples» de la Biblioteca para
    buscar, editar, borrar y ver dónde se usa cada una; el grupo «Permiso de samples» en los filtros.
  - Pruebas: 14 más en `test_catalog` (migración de la 5 con copia, misma fuente con permisos distintos, borrar en uso,
    valores erróneos, reescaneo y relocalizar, quitar carpeta, exportar/importar, catálogo más nuevo) y la suite nueva
    `test_library_samples` (16, con Flet simulado: textos, búsqueda, filtro, añadir con fuente nueva sin perder lo
    escrito, editar y quitar, borrar con aviso, la sección de la ficha).
  - **Sin comprobar:** Flet real en pantalla (el paso de un diálogo a otro, el desplegable al buscar) y Android.
  - **Fuera, para «Después»:** samples en Composer y en ControlRoom, justificante como archivo.

## Entrega 7: Tracklist

### 18. `feat(tracklist): reordenar arrastrando`

- **Qué:** arrastre **solo desde un asa**, según la prueba de la tarea 4. Subir y bajar se quedan.
- **Hecho cuando:** pruebas del nuevo orden (principio, final, mismo sitio); probado en PC y móvil. Si en móvil estorba,
  allí quedan solo los botones.
- **Implementada el 2026-12-07** (plan aprobado por el usuario ese día). `tracklists.move_entry_to(playlist, origen,
  destino)`: el tema va a la posición de la fila donde se suelta y los de en medio se desplazan; el mismo sitio o un
  índice fuera de rango no cambia nada (False). En `laselecta.playlist_row`, el asa (`ft.Icons.DRAG_INDICATOR`) es un
  `ft.Draggable` vertical con `data=(id de la tracklist, índice)` y la fila entera, un `ft.DragTarget` del mismo grupo;
  al soltar se guarda y se repinta con `render_playlist` (lista nueva, con `lists_lock`). Un asa de otra tracklist no hace
  nada. Las flechas de subir y bajar siguen igual.
  - Pruebas: 7 más en `test_tracklists` (principio, final, entre dos, vecinos, mismo sitio, fuera de rango, lista de uno
    o vacía) y 1 en `test_live_lists` con el Flet real (soltar el asa de la fila 1 en la 6: orden guardado en el
    catálogo, lista sana y el asa vieja fuera de la página).
  - **Probada por el usuario en PC el 2026-12-07** («funciona»), antes de fusionar el PR #96; sin detallar los casos.
  - **Sin comprobar:** el móvil (arrastrar y si el asa estorba al desplazar).

### 19. `feat(tracklist): duplicar`

- **Hecho cuando:** la copia es independiente y recibe un nombre que no se confunde con el original.
- **Implementada el 2026-12-07** (plan aprobado por el usuario ese día). Botón «Duplicar tracklist»
  (`ft.Icons.CONTENT_COPY`) junto a «Renombrar»: abre el diálogo de siempre con el nombre propuesto. Sin ADR ni cambio
  de esquema (una tracklist nueva ya cabe en el catálogo).
  - **Nombre:** `tracklists.copy_name(nombre, usados, etiqueta)` da el primero libre de «X (copia)», «X (copia 2)»…
    (reutiliza huecos; compara sin mayúsculas ni espacios de los lados). El texto sale de `i18n`
    (`tracklist.copy_name`, plural). El usuario puede cambiarlo; vacío no se acepta.
  - **Copia:** `tracklists.duplicate_playlist(cfg, original, nombre)`: id nuevo, temas en copia profunda y detrás de la
    original. Cada tema conserva su ficha (`track_id` y `loaded_path`), así que la copia sigue a los archivos
    relocalizados igual que la original. La copia pasa a ser la activa y se repinta con `sync_tracklist_views`. No
    hereda nada de Gig Sync: lleva otro id.
  - Pruebas: 12 más en `test_tracklists` (nombres: copia, numeración, hueco, mayúsculas, parecidos, copia de una copia;
    copia: orden e id, independiente en los dos sentidos, nombre vacío, la última y vacía; guardar y releer del
    catálogo con las mismas fichas) y 1 en `test_laselecta_analysis` con Flet simulado (el botón, el nombre propuesto,
    vacío rechazado, la copia activa, y quitar un tema de la copia no toca la original).
  - **Probada por el usuario en PC el 2026-12-08** («funciona»), antes de fusionar el PR #98; sin detallar los casos.
  - **Sin comprobar:** el móvil.

### 20. `feat(tracklist): importar M3U y M3U8`

- **Qué:** leer la lista, emparejar por ruta y proponer lo demás por nombre y duración para que **confirme el usuario**.
- **Hecho cuando:** pruebas con rutas relativas, absolutas y de otro sistema, codificaciones distintas, líneas
  inválidas, duplicados y archivos que no están; se importa lo que exporta la propia app.
- **Implementada el 2026-12-08** (plan aprobado por el usuario ese día). Botón «Importar M3U» en Tracklist; sin ADR ni
  cambio de esquema (la regla de qué viene marcado es la del ADR 0020).
  - **Lógica sin Flet** en `modules/m3u_import.py`: lee UTF-8 (con o sin BOM), UTF-16 con BOM y, si no, Windows-1252;
    `#EXTINF` (duración y «Artista - Título»), `#PLAYLIST` y rutas absolutas, relativas a la lista (con `\` o `/`) y
    `file:///`. Los enlaces y las líneas que no son de audio se cuentan como no válidas.
  - **Emparejar:** si el archivo está en su ruta, entra solo (con su ficha si está en la biblioteca; si no, se lee).
    Si no, hasta 5 candidatos de la biblioteca por nombre de archivo, «Artista - Título» o título, y duración (±3 s).
    **Solo viene marcado** un candidato único con el mismo nombre y la misma duración que no esté ya en la lista ni
    marcado para otra entrada. Lo que no tiene candidatos no se importa. Cada archivo entra una vez.
  - **Pantalla** en `modules/m3u_review.py`: nombre de la tracklist (el del archivo o el de `#PLAYLIST`; «X (2)» si ya
    existe), recuentos, las filas para decidir primero y «Importar (N)». Crea una tracklist nueva, que pasa a ser la
    activa. En PC el selector filtra `.m3u` y `.m3u8`; en Android enseña todo.
  - Pruebas: suite nueva `test_m3u_import` (34: codificaciones, líneas inválidas, `#EXTINF`, rutas relativas,
    absolutas, `file:` y de otro sistema, candidatos y cuándo se marcan, duplicados, archivos que no están, lo que
    exporta «Exportar» y lo que deja Gig Sync, y la pantalla con Flet simulado) y 1 en `test_laselecta_analysis`
    (botón, selector, revisión, tracklist nueva enlazada a sus fichas y activa).
  - **Probada por el usuario en PC el 2026-12-13** («funciona»), antes de fusionar el PR #99; sin detallar los casos.
  - **Sin comprobar:** Android (allí el selector puede dar una copia del archivo: las rutas relativas no se
    encontrarían y quedaría solo el emparejamiento por nombre).

### 21. `feat(laselecta): ordenar la música por géneros`

- **Qué:** pestaña «Géneros» y mover los archivos del PC a carpetas por género (pedido por el usuario el 2027-01-01;
  ADR 0031).
- **Hecho cuando:** nada se mueve sin confirmar; fichas y tracklists siguen valiendo; se puede deshacer; un cierre a
  medias no pierde nada.
- **Implementada el 2027-01-01.** `modules/organize.py` (sin Flet) y `modules/genre_view.py`.
  - Pruebas: suite nueva `test_organize` (35) y 2 en `test_live_lists` con el Flet real (ordenar y deshacer desde la
    pantalla). Mirada en Flet web a 1280 y 390 px, moviendo y devolviendo archivos inventados en Linux.
  - **Sin comprobar:** Windows (sobre todo mover una canción que está sonando), el `.exe`, Android y una biblioteca
    grande. Falta que el usuario la pruebe en PC, mejor con una copia de una carpeta.

---

## Después

Ver [laselecta.md, §8](laselecta.md#8-después). No se empieza sin pedirlo.

## Pendiente fuera del código

- ~~Revisar Descargas antes de hacer público el repositorio~~ Hecho el 2026-12-24: se queda como está (ADR 0019).
