# 0019. La pestaña Descargas se mantiene por ahora, aislada

- **Estado:** aceptada; revisada el 2026-12-24 al publicar el repositorio (última anotación)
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
  primer commit existían los dos; desde `966d8a1` (v0.1.2) no.
- **Para quitar Descargas** habría que borrar el módulo, `spotify_match.py` y sus pruebas, la pestaña y el aviso en
  `laselecta.py` (cambia la numeración de las pestañas), y revisar `yt-dlp` en las dependencias y los paquetes.

## Anotación del 2026-11-30: «Cancelar» y «Carpeta de salida» vuelven a funcionar

Son los dos fallos de la anotación anterior. Recuperan lo que había en el primer commit, así que no cuentan como
funciones nuevas.

**Cómo se cancela.** `yt-dlp` solo se detiene cuando uno de sus avisos lanza `DownloadCancelled`. Mientras `ffmpeg`
trabaja no avisa.

- **Durante la conversión se espera a que `ffmpeg` termine y se borra el resultado.** Se descartó cortarlo: obliga a
  modificar piezas internas de `yt-dlp`, y el paquete de Windows no fija su versión. En la prueba local, 4 minutos de
  audio se descargaron y convirtieron en 1,1 s en total; con audios muy largos la espera será mayor.
- **Se borra solo lo que la descarga ha creado para la canción a medias, nunca un archivo que ya estuviera en la
  carpeta.** Se descartó conservar el `.part` para reanudar: quien cancela no espera restos en su carpeta de música.
  Lo que no se puede borrar se nombra en el registro.
- En una lista, las canciones terminadas se quedan y se avisa a la biblioteca.
- Mientras se cancela y se limpia no puede empezar otra descarga.
- Al salir de LaSelecta (también a Ajustes) la descarga sigue. La vista nueva permite cancelarla y enseña cómo acaba.

**Carpeta de salida.** Solo en PC. La pestaña no tiene selector propio: LaSelecta le pasa el suyo, así que sigue sin
depender de la biblioteca. **Cambia solo el destino de las descargas.** En el primer commit también movía la carpeta de
la biblioteca si coincidían; se descartó porque la biblioteca no depende de Descargas. Consecuencia: si no se cambia
también la de la biblioteca, las descargas nuevas no aparecen en ella.

**Comprobado** con `yt-dlp` 2026.10.26 y `ffmpeg` en Windows contra un servidor en `127.0.0.1`, con audio generado
(sin YouTube ni SoundCloud). **Probado por el autor en PC el 2026-11-30,** antes de fusionar: dijo que funciona, sin
detallar los pasos ni los enlaces. **Límites:** mientras consulta el enlace, según el código, se cancela al
llegar la respuesta o vencer la espera (20 s por intento; no se ha medido con la red cortada). Si quien descarga es
`ffmpeg`, no hay avisos hasta que acaba, y un directo no pararía hasta terminar.

**Visto de paso y sin cambiar:** con `ffmpeg`, un `.mp3` con el mismo nombre se sobrescribe sin preguntar. Cancelar no
lo borra, porque ya estaba, pero si la conversión había empezado su contenido ya se ha reemplazado.

## Anotación del 2026-11-30: Descargas pasa a ser la última pestaña

A petición del autor, el orden es Biblioteca, Tracklist, Gig Sync y Descargas, y LaSelecta se abre en Biblioteca.
Motivo: poder quitarla más adelante (en el móvil o en una versión comercializable, **sin decidir**) sin cambiar apenas
el aspecto. Sustituye lo que decía la anotación de la tarea 5 sobre la numeración: quitarla ya no mueve las otras
pestañas. El título de la pantalla todavía la nombra.

Se descartó darle un módulo propio en el Hub: le daría más presencia mientras sigue pendiente decidir si se queda.

**Probado por el autor en PC el 2026-11-30,** antes de fusionar: dijo que funciona, sin detallar los pasos.

## Anotación del 2026-11-30: una lista que se quedaba en un vídeo ya no pasa por completa

**Fallo.** Con «Descargar lista de reproducción completa» activado, si `yt-dlp` no reconoce la lista de un enlace avisa
«Unable to recognize playlist. Downloading just video …», baja solo ese vídeo y termina bien. La app oculta los avisos
(`no_warnings`), así que decía «✔ Completado». El autor lo vio con una lista de YouTube. Al reproducirlo sin descargar,
la página de la propia lista respondía «The playlist does not exist»; no se sabe si era privada o estaba borrada. No es
una función nueva, y esto no hace que una lista así se pueda bajar.

**Decisión del autor:** no se descarga nada y se explica. Para tener solo el vídeo se desactiva la lista completa y se
vuelve a iniciar. El mensaje no da una causa, porque no se conoce.

- **Descartado descargar el vídeo y avisar:** baja algo que no se pidió así y, con `ffmpeg`, puede sobrescribir un
  `.mp3` con el mismo nombre.
- **Descartado preguntar en un diálogo:** añade interfaz.

**Cómo se detecta.** Solo con YouTube, la lista completa activada y un enlace con `list=`: si la llamada a
`match_filter` de justo antes de descargar (`incomplete=False`) llega sin `playlist_id`, la descarga se detiene.

- **No vale la primera llamada sin `playlist_id`:** en una lista reconocida, `yt-dlp` también pasa así sus vídeos antes
  de empezar. Esa regla habría rechazado listas buenas.
- **Descartado leer el texto del aviso:** depende de la frase, y el paquete de Windows no fija la versión de `yt-dlp`.
- **Descartado consultar el enlace antes de descargar:** es otra petición a YouTube.

**Comprobado** con el `downloads.py` de la app y `yt-dlp` 2026.10.26 en Windows, con la red bloqueada, respuestas de
YouTube inventadas y la escritura del audio fingida: con enlaces de `youtube.com`, `youtu.be` y `music.youtube.com`
cuya lista no se reconoce no se creó ningún archivo; las listas reconocidas de uno y dos vídeos se completaron, igual
que el vídeo con la lista completa desactivada y un enlace sin `list=`.

**Probado por el autor en PC el 2026-11-30,** antes de fusionar: dijo que funciona, sin detallar los pasos ni los
enlaces. El registro de esa ejecución no tiene la línea que se escribe al detener una descarga por esta regla: **no
consta que el aviso se haya visto en la app** con YouTube real.

**Límites:** no detecta una lista reconocida que devuelva menos vídeos de los que tiene. Si una versión futura de
`yt-dlp` dejara de poner `playlist_id`, se rechazarían listas buenas, con el aviso a la vista.

## Anotación del 2026-11-30: la descarga vuelve a enseñar cómo va

Al probar el cambio anterior, el autor comentó que la pestaña se quedaba en «Iniciando...» hasta el final y parecía
colgada aunque trabajaba. El primer commit enseñaba el título, el porcentaje y la conversión; desde `966d8a1` (v0.1.2)
no, igual que pasó con «Cancelar» y la carpeta. Recuperarlo no cuenta como función nueva.

**Qué se ve** (aprobado por el autor):

- «Consultando el enlace…» mientras no llegan datos; después, el porcentaje de la canción actual o, sin tamaño
  conocido, los MB descargados; y «Convirtiendo a MP3…».
- En una lista, «3 de 12» delante del título y «Preparando la siguiente canción…» entre dos. Este último texto se
  añadió al implementarlo: sin él seguiría puesto «Convirtiendo» mientras se consulta la siguiente.
- La barra se mueve sin porcentaje cuando no se sabe cuánto falta. Durante la conversión no hay porcentaje.
- Cada canción terminada se anota en el registro. Una vista nueva enseña por dónde va la descarga.

**Descartado que la barra recorra toda la lista:** no se sabe cuánto ocupa cada canción, así que sería menos fiel.

La pantalla solo se refresca cuando cambia lo que se ve, porque `yt-dlp` avisa muy seguido.

**Comprobado** con el `downloads.py` de la app, `yt-dlp` 2026.10.26 y `ffmpeg` en Windows contra un servidor en
`127.0.0.1` con audio generado: una canción con tamaño, otra sin él y una lista de tres (sin YouTube ni SoundCloud).
**Límite:** si quien descarga es el propio `ffmpeg`, no llegan datos y solo se ve la barra en movimiento.

**Probado por el autor en PC el 2026-11-30,** antes de fusionar: dijo que funciona, sin detallar los pasos ni los
enlaces. El registro de esa ejecución tampoco tiene la línea del aviso de la anotación anterior: **sigue sin constar
que se haya visto en la app**.

## Anotación del 2026-11-30: una canción que falla ya no corta la lista

**Fallo.** La app no pedía a `yt-dlp` que siguiera tras un error: al fallar un vídeo, los siguientes no se
descargaban. Además solo avisaba a la biblioteca si la descarga terminaba bien o se cancelaba, así que lo ya
descargado quedaba sin avisar. Reproducido sin red con un segundo vídeo privado inventado, no con YouTube. En las
tres primeras versiones que se miraron tampoco se continuaba: es una corrección, sin controles nuevos.

**Decisión del autor:**

- Se continúa con las demás. Cada fallo se anota al momento, con la posición y el título si se conocen. El motivo es
  el de `yt-dlp`, normalmente en inglés.
- Con algún fallo **nunca** se dice «Completado». Si algo terminó, «⚠ Terminado con N fallos» y se repite al final lo
  que ha fallado.
- La biblioteca se entera siempre que haya terminado alguna canción.
- **Tras 5 fallos seguidos se detiene** y lo explica; una canción terminada reinicia la cuenta. **Descartado no parar
  nunca:** sin conexión, con una verificación de la web o con el disco lleno se recorrería la lista entera. A cambio,
  cinco vídeos no disponibles seguidos detienen una lista que quizá tuviera más. El número es una elección prudente,
  sin medir con YouTube.
- Los archivos de una canción fallida se quedan, como ya pasaba con un error: un `.part` o, si falla la conversión, el
  audio sin convertir. Cancelar después no los borra.

**Cómo.** `ignoreerrors="only_download"`. Con esa opción `yt-dlp` deja de lanzar los errores: los da a un `logger` y
sigue. Solo cuentan los mensajes que empiezan por `ERROR:`, porque por el mismo sitio le llega lo demás que iría a la
salida de errores. Para parar, el `logger` lanza `DownloadCancelled`.

- **Descartado `ignoreerrors=True`:** tras fallar una conversión, la prueba daba esa canción por terminada.
- **Descartado `skip_playlist_after_errors`:** en la prueba paró los fallos al consultar, pero no cinco de descarga.
- **Descartado parar desde `match_filter`:** según el código, `yt-dlp` no siempre lo llama antes de consultar una
  canción, por ejemplo en algunas entradas de SoundCloud.

**Comprobado** con el `downloads.py` de la app, `yt-dlp` 2026.10.26 y `ffmpeg` en Windows, sin internet. Con
respuestas de YouTube y errores inventados: fallos al consultar, al descargar, al convertir y por disco lleno (uno
en medio y todos seguidos), un vídeo suelto privado, una lista que no se abre y cancelar con la opción puesta. Con el
descargador HTTP real contra `127.0.0.1`: una lista de tres con un 404 en medio y un archivo que no existe.

**Probado por el autor en PC el 2026-11-30,** antes de fusionar, con la app reiniciada después del cambio: dijo que
funciona, sin detallar los pasos ni los enlaces. Al anotarlo, el registro de la app no tenía ninguna línea de fallo:
**no consta que ningún caso de fallo se haya visto en la app** con YouTube ni SoundCloud.

## Anotación del 2026-12-24: se publica con el repositorio

Al preparar el repositorio público se hizo la revisión pendiente. Se plantearon quitar Descargas, dejar solo el código sin
incluirla en los paquetes o no cambiar nada. **El autor decidió dejarla como está**, también en el APK y el instalador.
Se le avisó de que descargar música puede incumplir las normas de las webs de origen.
