# 0008. Análisis de BPM y tonalidad: qué analiza, qué escribe y dónde corre

- **Estado:** aceptada
- **Fecha:** 2026-11-12
- **Código relacionado:** `modules/laselecta.py` (`analyze_file`, `write_analysis`, `start_analysis`), `modules/test_laselecta_analysis.py`

## Contexto

La biblioteca de LaSelecta muestra BPM, tonalidad y duración, que a menudo faltan en los archivos. Calcularlos con
`librosa` es lento, y `write_analysis` **modifica los archivos MP3 del usuario** (escribe `TBPM` y `TKEY` con `mutagen`).

## Decisión

- **Se analiza sobre las pistas mostradas** (`lib["shown"]`, es decir, respetando el filtro de búsqueda) y **solo las
  que les falta algún dato** (BPM, tonalidad o duración).
- **Se respetan los BPM y la tonalidad que ya existen.** Las etiquetas ID3 **solo se reescriben si se calcula algo
  nuevo** (`tag=need_tags`); el resultado se guarda siempre en la caché `cfg["analysis"]`.
- **El análisis solo corre en escritorio:** necesita `librosa`. En Android el botón queda desactivado con un tooltip que
  lo explica.
- Corre en un hilo, con barra de progreso y «Cancelar»; al salir de la vista, el hilo se detiene en la siguiente pista
  y guarda lo hecho.

## Alternativas descartadas

- **Reanalizar todo siempre:** lento y pisaría datos buenos del usuario.
- **Analizar toda la biblioteca, no solo lo mostrado:** quita al usuario el control de qué se toca.
- **Incluir `librosa` en el APK:** no se ha intentado; el análisis se queda en escritorio.

## Consecuencias

- Analizar escribe etiquetas en los MP3 del usuario: conviene hacer copia antes de analizar música real.
- No hay opción de forzar el reanálisis ni de analizar un solo tema (pendiente).
- Los hilos actualizan la interfaz directamente, con `_upd` que traga las excepciones (patrón ya existente en LaSelecta).

## Anotación (2026-12-05)

Desde la tarea 14 de LaSelecta (ADR 0013) el análisis **ya no escribe `TBPM` ni `TKEY`**: guarda solo en la ficha del
catálogo. Al archivo llega únicamente con «Escribir en los archivos».
