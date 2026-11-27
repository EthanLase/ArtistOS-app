# 0016. Un beat usado en un tema es una copia que recuerda su origen

- **Estado:** aceptada (diseño; sin código todavía)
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
