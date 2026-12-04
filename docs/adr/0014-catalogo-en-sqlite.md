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
