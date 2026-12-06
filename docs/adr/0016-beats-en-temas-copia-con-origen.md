# 0016. Un beat usado en un tema es una copia que recuerda su origen

- **Estado:** aceptada; implementada el 2026-12-06 (tarea 15 de LaSelecta)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/lyricraft.py` (cargar beat), `data_store.import_file`, `modules/sync_files.py`

## Contexto

Hoy, al cargar en LyriCraft un beat de fuera de `Proyectos/`, la app lo copia a la carpeta del tema, y la
sincronización solo copia los beats que están dentro de `Proyectos/`. La biblioteca no sabe en qué temas se ha usado
cada beat.

## Decisión

- «Usar en un tema» hace **una copia** y guarda en el tema `beat_origin`, el id de la ficha.
- La ficha muestra los temas que la usan, calculados a partir de los proyectos: no se guarda dos veces.
- `beat_origin` es una clave nueva con `""` por defecto: no sube `SCHEMA_VERSION`. Cargar otro beat desde LyriCraft la
  vacía, y un id que no esté en el catálogo del dispositivo se ignora sin borrarlo.

## Alternativas descartadas

- **Solo copia, como hoy:** no se sabe de dónde salió ni dónde se ha usado.
- **Solo enlace al original:** habría que rehacer la copia de beats al móvil, y cambiar o perder el original afectaría a
  los temas.

## Consecuencias

- El audio ocupa el doble.
- La copia conserva la versión sobre la que se escribió; si el original cambia, no se actualiza. «Sustituir la copia»
  queda para después.
- Los beats ya cargados no tienen origen.

## Anotación (2026-12-06, tarea 15)

- La lógica está en `modules/beat_use.py`; la pantalla, en `library_sheet.py` («Usar en un tema…» y «Usado en»).
- **Solo las fichas de tipo Beat** ofrecen «Usar en un tema…» (decisión del usuario): para eso el tipo inicial «Beat»
  no se puede borrar (tarea 12).
- **Siempre se copia** en la carpeta del tema, también si el original ya está dentro de `Proyectos/` (decisión del
  usuario). `data_store.import_file`, que LyriCraft sigue usando al cargar un beat a mano, no copia en ese caso: se deja
  como estaba. Nunca se pisa un archivo distinto con el mismo nombre: la copia pasa a «nombre (2).ext».
- `beat_origin` **no se añade al cargar** los datos (`_normalize`): se lee con `beat_use.origin_of`, que da `""` si
  falta. Así los temas antiguos no cuentan como cambiados al sincronizar. Los temas nuevos de Producer nacen con él.
- Antes de sustituir el beat de un tema, el diálogo avisa con el nombre del que tiene; el archivo anterior se queda en
  su carpeta.
