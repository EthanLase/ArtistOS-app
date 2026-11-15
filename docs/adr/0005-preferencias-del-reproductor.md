# 0005. Preferencias del reproductor: dónde viven, cuándo se guardan

- **Estado:** aceptada
- **Fecha:** 2026-11-12
- **Código relacionado:** `modules/player.py`, `modules/data_store.py`

## Contexto

El reproductor global gana volumen, silencio y un modo de repetición, y el usuario espera que se recuerden entre
sesiones. El JSON de datos ya existe en instalaciones antiguas, y un slider de volumen genera decenas de eventos por
segundo mientras se arrastra.

## Decisión

- El estado vive en `Player` (`volume`, `last_volume`, `repeat`) y se guarda en el JSON bajo la clave `"player"`, a
  través de `data_store`, rellenando los valores que falten con `setdefault`. Un JSON antiguo funciona sin migración.
- **El silencio no se guarda como bandera:** se deriva de `volume == 0`, y `last_volume` recuerda a qué volumen volver.
- **Se guarda al soltar el slider** (`on_change_end`), no en cada `on_change`.

## Alternativas descartadas

- **Tocar `data_store.py` o `_normalize` para esta clave:** innecesario, `setdefault` basta y no cambia el esquema.
- **Una bandera `muted`:** se desincroniza con el slider (volumen distinto de cero con la bandera puesta, o al revés).
- **Guardar en cada movimiento del slider:** decenas de escrituras del JSON por segundo.

## Consecuencias

- Añadir una clave con valor por defecto no exige subir `schema_version`; solo renombrar o reestructurar claves lo
  hace (regla que se concretó después, al introducir `schema_version`).
- Si la app se cierra a mitad de un arrastre, se pierde el último volumen no soltado. Se acepta.
