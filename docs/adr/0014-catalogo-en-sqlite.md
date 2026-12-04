# 0014. El catálogo se guarda en SQLite

- **Estado:** aceptada (código desde la tarea 6: `modules/catalog.py`)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/catalog.py`, `modules/data_store.py` (el JSON)

## Contexto

El JSON de la app se reescribe entero en cada guardado. Un catálogo de miles de fichas ahí haría que guardar una letra
reescribiera también la biblioteca. El catálogo necesita buscar, filtrar y relacionar fichas con tracklists, etiquetas y
samples.

## Decisión

- Un archivo **SQLite**, `artist_os_catalog.db`, en la carpeta de datos (`ds.BASE_DIR`). **Solo un módulo lo abre**,
  como hoy solo `data_store` abre el JSON.
- Esquema con versión propia (`PRAGMA user_version`), migraciones en orden, probadas, y copia de seguridad antes de
  migrar.
- El catálogo tiene **copia de seguridad, exportación e importación**, disponibles antes de que haya pantallas en las que
  escribir datos a mano.
- Las **tracklists** pasan al catálogo, porque sus entradas apuntan a fichas.
- Los datos antiguos de `data["laselecta"]` se importan una vez y **no se borran**. El `schema_version` del JSON **no
  sube**: es una clave local, que no viaja, y subirlo rompería la sincronización entre versiones.
- Ni el catálogo ni sus copias se versionan ni se empaquetan.

## Alternativas descartadas

- **Dentro de `artist_os_data.json`:** cada guardado reescribe todo.
- **Un JSON aparte:** sencillo y legible, pero cada cambio en una ficha reescribe el archivo entero y las búsquedas y
  relaciones habría que programarlas a mano.

## Consecuencias

- `sqlite3` viene con Python y no añade dependencias. Funciona en el `venv` del PC (SQLite 3.53.4, Python 3.15), en un
  `.exe` y en un APK (ver el resultado de la prueba, abajo).
- El archivo no se lee con un editor de texto.
- Pasan a convivir dos almacenes, con dos exportaciones.
- Los escaneos van en hilos: hay que definir cómo comparte la app la conexión.
- Si se borra el catálogo y se vuelve a crear, la importación recuperaría las tracklists **antiguas** del JSON.

## Resultado de la prueba (tarea 4, 2026-11-29)

La decisión se mantiene. Probado con una app aparte («ArtistOS Lab») compilada con `flet build`, con Python 3.12.13 y
5000 fichas inventadas.

| Qué | `.exe` (Windows 11) | APK (Android 16) |
|---|---|---|
| Versión de SQLite | 3.49.1 | 3.45.3 |
| Crear, cerrar la app y volver a leer | Bien | Bien |
| Modo WAL, `PRAGMA user_version` y FTS5 | Disponibles | Disponibles |
| Guardar 5000 fichas en una transacción | 34 a 44 ms | 73 a 88 ms |
| Buscar por texto (`LIKE`) / ordenar todas | 2 ms / 5 a 6 ms | 4 ms / 14 a 16 ms |
| 300 escrituras sueltas en otro hilo, leyendo a la vez | Sin errores | Sin errores |
| Copia de seguridad (`backup`) | 8 a 11 ms | 8 a 12 ms |

- En la prueba de hilos, **cada hilo abrió su propia conexión** (modo WAL, `timeout=10`). Es el punto de partida
  propuesto para la tarea 6. No se probaron dos hilos escribiendo a la vez.
- La versión de SQLite depende de dónde se ejecute: no usar funciones posteriores a la 3.45.
- **Actualizar la app:** en PC, una compilación nueva leyó lo que había guardado la anterior, porque los datos están
  fuera de la carpeta de la app. En Android **no se ha probado**.
- **Dónde están los datos:** el `.exe` del Lab definió `FLET_APP_STORAGE_DATA`, en `Documentos\flet\artistoslab`. Para
  el de ArtistOS es de suponer una carpeta equivalente, **sin comprobar**.

**Por decidir en la tarea 6:** en muchos PC, Documentos se sincroniza con un servicio en la nube. Un programa así podría
bloquear o copiar a medias la base y sus archivos auxiliares. **No se ha probado.**

## Anotación (2026-12-04): la tarea 6

- **Conexiones:** una por hilo, en modo WAL y con `timeout=10`, como en la prueba. Las migraciones van todas en una
  transacción y, si el catálogo ya tenía algo, después de copiarlo a `catalog_backups/`. Si la copia falla, no se migra.
- **Nube (decisión del autor):** si la carpeta de datos está en OneDrive, Dropbox, Google Drive o iCloud, la app lo
  detecta por la ruta y avisa, **sin bloquear**. Por ahora el aviso va al registro; en pantalla, cuando el catálogo
  tenga una. **Descartado:** negarse a abrir (dejaría sin biblioteca a quien tiene Documentos en la nube) y mover los
  datos solos a otra carpeta (cambia dónde están sin que el usuario lo decida).
- **Empaquetado:** `flet build` 0.25.0 solo excluye rutas exactas (comprobado en el código de serious_python 0.8.2):
  las copias del catálogo van en una carpeta propia, que se excluye entera.

## Anotación (2026-12-04): la tarea 7, exportar e importar

- **Formato:** el archivo exportado es una **copia de la propia base** (función de copia de SQLite, que incluye lo que
  haya en el `-wal`), en un solo archivo `.db`. **Descartado un JSON:** cada tarea tendría que escribir y leer su parte
  a mano, y olvidarlo perdería datos en silencio. Con la copia, una tabla nueva viaja sola y la prueba de ida y vuelta
  compara todas las tablas. Lo malo: no se lee con un editor de texto.
- **Importar valida una copia temporal** (en `catalog_backups/`), nunca el archivo elegido ni el catálogo: cabecera de
  SQLite, `integrity_check`, versión y que sus tablas y columnas sean exactamente las de un catálogo de esa versión. Uno
  de una versión **más nueva** se rechaza; uno **más antiguo** se migra en la copia y, si falla, no cambia nada.
- **Sustituye el catálogo entero, sin fusionar,** con la copia de SQLite hacia la conexión abierta: de una vez, sin
  cerrar ni renombrar archivos que Windows pueda tener bloqueados, y las conexiones de otros hilos ven el resultado.
  Antes se guarda el actual en `catalog_backups/artist_os_catalog.import-AAAAMMDD-HHMMSS.db`; se conservan las 5
  últimas. **Descartado fusionar:** sin fichas todavía, no hay con qué decidir qué gana.
- Si el catálogo actual es de una versión más nueva que la app (solo lectura), **no se importa** encima.
- **En Android solo se importa:** `FilePicker.save_file` de Flet 0.25 no escribe allí, como en el Hub.
- Sin copias automáticas periódicas por ahora.

## Anotación (2026-12-04): la tarea 10, tracklists e importación del JSON (parte 1)

- **Esquema 3:** `playlists` (id, nombre, posición) y `playlist_entries` (lista, posición, ficha y una copia de la
  ruta y los datos de cuando se añadió). La entrada apunta a la ficha, así que relocalizar una vez arregla todas las
  listas. **La ficha es opcional en la entrada** (`ON DELETE SET NULL`): un archivo que no está en el catálogo, o cuya
  carpeta se quita, deja la entrada «sin ficha» en vez de borrarla, y al escanear se vuelve a enlazar por la ruta
  (`catalog.link_pending`). **Descartado** que la entrada guarde solo el id de la ficha: quitar una carpeta borraría en
  silencio filas de las tracklists, y el JSON tiene entradas de archivos que no están en ninguna carpeta.
- Al relocalizar o enlazar a mano, las entradas que apuntaban a la ficha que se borra pasan a la que se conserva.
- **Ids de las listas:** las importadas conservan el del JSON (`pl_…`), porque el registro que Gig Sync deja en el USB
  (ADR 0022) los usa para reconocer sus listas. Las nuevas siguen con `ds.new_id("pl")`, como hasta ahora.
- **Importación una sola vez:** se apunta en `meta` (`legacy_import`, con un resumen y la fecha) dentro de la misma
  transacción que lo importado: o entra todo y queda apuntado, o nada. El JSON no se escribe, ni siquiera se guarda.
  Las rutas se resuelven con `data_store.expected_path`, **sin** la búsqueda por nombre (ADR 0020).
- **El análisis del JSON** cuyo archivo aún no tiene ficha espera en `legacy_analysis` y se aplica al escanear. Solo
  rellena lo que la ficha no tiene, y el BPM y la tonalidad quedan **como escritos a mano** (`manual_fields`): no se
  recuperan reescaneando (el análisis solo escribe etiquetas en los MP3), así que un escaneo no debe borrarlos y quitar
  la carpeta debe avisar de que se pierden. **Descartado** guardarlos como datos del archivo: un reescaneo tras
  cambiar el archivo los dejaría vacíos.

## Anotación (2026-12-04): la tarea 10, las pantallas (parte 2)

- **La pantalla de tracklists no se reescribe:** sigue con su formato de siempre (`{"playlists": [...]}`, rutas
  guardadas y `key`), que ahora se lee del catálogo (`tracklists.catalog_load`) y se guarda **entero** en él
  (`catalog_save` → `catalog.replace_playlists`) tras cada cambio. Así Tracklist, Gig Sync y «Buscar archivo» siguen
  igual. **Descartado** reescribirlas para trabajar con ids de ficha: un PR mucho mayor para la misma función; la
  pantalla nueva de la Biblioteca llega en las tareas 11 a 14.
- Cada entrada recuerda la ruta con que se leyó: si la pantalla no la cambió, conserva su ficha aunque esta se haya
  movido entre tanto (un escaneo la relocalizó); si la cambió («Buscar archivo»), se busca la ficha de la ruta nueva.
  Guardar y releer van con un cerrojo, y tras un escaneo que movió o enlazó algo se guarda lo que haya en pantalla
  antes de releer.
- **El análisis** (`catalog.set_analysis`) deja el BPM y la tonalidad como escritos a mano, como el importado; si la
  ficha no tenía duración, también la duración medida, para que un reescaneo que no sabe leerla no la deje en 0.
- **Primera apertura:** el aviso de que ya se importó es lo que marca «primera vez»; quitar después todas las carpetas
  no vuelve a añadir la de antes.
