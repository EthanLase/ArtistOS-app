# 0019. La pestaña Descargas se mantiene por ahora, aislada

- **Estado:** aceptada, **provisional** (se revisa antes de distribuir la app o hacer público el repositorio)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/downloads.py` (hasta el 2026-11-29, dentro de `modules/laselecta.py`),
  `modules/spotify_match.py`, [ADR 0009](0009-spotify-con-candidatos-de-youtube.md)

## Contexto

Descargas usa `yt-dlp` y es la segunda función más usada de LaSelecta. Al contemplar otros usuarios, deja de ser un
asunto solo personal. Consultado el 2026-11-27 (**no es asesoramiento legal**):

- Las [condiciones de YouTube](https://www.youtube.com/static?template=terms) (se leyó una versión regional fechada
  el 2026-01-09; pueden cambiar según el país) no permiten descargar salvo que el
  servicio lo permita, haya autorización escrita o lo permita la ley aplicable, y prohíben saltarse las medidas contra
  la copia.
- La [política de propiedad intelectual de Google Play](https://support.google.com/googleplay/android-developer/answer/9888072)
  recoge como infracción las aplicaciones de streaming que permiten guardar copias no autorizadas.
- Las normas sobre copia privada cambian según el país; este repositorio no las analiza. Una copia privada no da
  licencia para publicar un tema hecho sobre ese audio.

El autor está investigando cómo se podría tratar en una app comercializable. Hoy es un proyecto personal y un ejercicio
de informática; eso **no cambia** las condiciones de las plataformas ni la ley.

## Decisión

- Se **mantiene** por ahora, **sin funciones nuevas**.
- Pasa a un **módulo propio**. La biblioteca no depende de él: su carpeta de destino es una carpeta más del catálogo.
- Sus textos usan claves de traducción cuando se toquen.
- Antes de distribuir la app o hacer público el repositorio se decide si se quita o se adapta, incluido lo que llevan
  los paquetes publicados (el de Windows incluía `yt-dlp` cuando se abrió).

## Alternativas descartadas

- **Sustituirla ya por «Importar música»** (era la recomendación): se perdería una función muy usada mientras la
  cuestión sigue en estudio.
- **Dos ediciones, una con descargas y otra sin ellas:** dos versiones que mantener, y separarlas no hace legal el uso
  propio.

## Consecuencias

- El riesgo al distribuir sigue ahí hasta la revisión.
- Aislarla hace que quitarla sea un cambio pequeño.

## Anotación del 2026-11-29: una prueba para una persona

El autor decidió enviar a **otra persona** un paquete de Windows de prueba (una compilación en borrador, sin
publicar) **con Descargas tal como está**, para que probara la app en otro ordenador. Se le avisó antes de lo recogido
en este documento. **No resuelve la revisión:** sigue pendiente antes de distribuir la app a más gente, publicar una
descarga o hacer público el repositorio.

## Anotación del 2026-11-29: ya está en su módulo propio (tarea 5)

- `modules/downloads.py` (`DownloadsTab`) tiene la pestaña entera, también la búsqueda desde Spotify. Cuando una
  descarga termina bien llama a la función `on_downloaded(carpeta)` que recibe. LaSelecta decide si reescanea.
- **No importa nada de la biblioteca ni del resto de LaSelecta**, y `modules/test_downloads.py` lo comprueba también
  de forma indirecta. `fmt_time`, que usan los dos lados, pasó a `ui_helpers`.
- **Preparar la ruta de `ffmpeg` (`inject_tool_paths`) se queda en `laselecta.py`**, porque el análisis también podría
  usarlo: si quedara en Descargas, quitar la pestaña podría afectar a la biblioteca. Quien monte la pestaña tiene que
  llamarlo antes.
- **Sus textos no se han pasado a claves de traducción:** se movieron sin cambiar ninguno. Se hará cuando se toquen.
- Se quitó código al que nada llegaba (`_ANSI`, `pick_output` y su parte del selector de carpetas).
- **Dos fallos anteriores se mantienen en este cambio**, vistos en el código y el historial, no en la app: «Cancelar»
  aparece durante una descarga y no tiene ninguna acción, y no hay botón para elegir la carpeta de salida. En el
  primer commit existían los dos; desde `1821b15` (v0.1.2) no.
- **Para quitar Descargas** habría que borrar el módulo, `spotify_match.py` y sus pruebas, la pestaña y el aviso en
  `laselecta.py` (cambia la numeración de las pestañas), y revisar `yt-dlp` en las dependencias y los paquetes.
