# 0019. La pestaña Descargas se mantiene por ahora, aislada

- **Estado:** aceptada, **provisional** (se revisa antes de distribuir la app o hacer público el repositorio)
- **Fecha:** 2026-11-27
- **Código relacionado:** Descargas en `modules/laselecta.py`, `modules/spotify_match.py`,
  [ADR 0009](0009-spotify-con-candidatos-de-youtube.md)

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
