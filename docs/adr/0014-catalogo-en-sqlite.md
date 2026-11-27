# 0014. El catálogo se guarda en SQLite

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/data_store.py` (el JSON de hoy)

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

- `sqlite3` viene con Python y no añade dependencias. En el `venv` del PC funciona (SQLite 3.53.4, Python 3.15);
  **en el `.exe` y en el APK no está comprobado** y es lo primero que se prueba.
- El archivo no se lee con un editor de texto.
- Pasan a convivir dos almacenes, con dos exportaciones.
- Los escaneos van en hilos: hay que definir cómo comparte la app la conexión.
- Si se borra el catálogo y se vuelve a crear, la importación recuperaría las tracklists **antiguas** del JSON.
