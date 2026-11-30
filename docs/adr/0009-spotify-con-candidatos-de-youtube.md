# 0009. Enlaces de Spotify: candidatos de YouTube que elige el usuario

- **Estado:** aceptada
- **Fecha:** 2026-11-15
- **Código relacionado:** `modules/spotify_match.py`, `modules/downloads.py` (`_lookup_spotify`, `_show_candidates`; hasta el 2026-11-29 estaban en `modules/laselecta.py`), `modules/test_spotify_match.py`, `modules/test_downloads.py`

## Contexto

LaSelecta descarga audio con `yt-dlp`. Con un enlace de Spotify falla: el audio de Spotify está cifrado (DRM) y `yt-dlp`
responde que no lo soportará. El usuario quería poder partir de un enlace de Spotify, pero desconfiaba de que una
búsqueda automática en YouTube encontrara la canción correcta (remixes, directos, subidas de fans, otra duración).

Spotify sí publica sin credenciales una página por canción (`open.spotify.com/track/<id>`) con título, artista y
duración exacta en sus metaetiquetas (`og:title`, `music:musician_description`, `music:duration`).

## Decisión

- **No se descarga nada de Spotify ni se intenta saltar su cifrado.** Spotify solo identifica la canción.
- Un enlace de canción de Spotify lee esa ficha pública y busca 8 resultados en YouTube con `yt-dlp` (`ytsearch8:`).
  Solo se pide `https://open.spotify.com/track/<id>` construido con el ID extraído, nunca la URL que pegó el usuario.
- Cada resultado se **puntúa** (`spotify_match.score_candidate`): duración a ±3 s de la de Spotify, el título completo,
  el artista en el título o el canal, canal automático «- Topic», y se penalizan las palabras de otra versión (live,
  remix, cover, karaoke…) que no estén en el título original, comparadas como palabras enteras.
- **Se enseñan los 5 mejores y elige el usuario;** nunca se descarga sin elegir. Cada candidato muestra título, canal,
  duración y segundos de diferencia con Spotify.
- **Solo se marca «Recomendada» el primero, y solo si coincide en duración y en título.** Si ninguno coincide, la app
  lo avisa en lugar de recomendar el menos malo.
- La lógica de puntuación es pura (sin red) y vive en `spotify_match.py`; la interfaz solo la muestra.

## Alternativas descartadas

- **Descargar el primer resultado automáticamente:** es justo lo que el usuario no quería; un remix o un directo con
  la misma duración aproximada pasaría desapercibido.
- **Automático con verificación estricta** (descargar solo si un candidato cumple duración, artista y título, y avisar
  si no): más cómodo para listas largas, pero falla en silencio con versiones y el usuario no ve qué se eligió hasta
  después. Se puede añadir más adelante sobre las mismas funciones de puntuación.
- **Dejar Spotify fuera** (solo YouTube y SoundCloud, con un mensaje claro): era la opción de menor riesgo, pero deja
  sin resolver el caso de uso real.
- **Buscar en YouTube Music:** sus resultados, con `extract_flat`, no traen duración ni canal, justo lo que hace falta
  para puntuar.
- **API oficial de Spotify:** exigiría registrar una aplicación y guardar credenciales; la página pública basta para
  título, artista y duración.
- **`spotdl`:** se quitó de las dependencias el 2026-11-12 (ningún módulo lo importaba y arrastraba unos 40 paquetes).

## Consecuencias

- Descargar desde Spotify exige un paso más (elegir), a cambio de no bajar la canción equivocada.
- **Frágil:** depende del formato de la página pública de Spotify. Si cambia, la lectura falla y la app muestra un
  error claro sin descargar nada. Es el primer sitio donde mirar si deja de funcionar.
- Solo se admiten enlaces de una canción (también `spotify:track:<id>` y `open.spotify.com/intl-xx/track/<id>`), no
  álbumes ni listas.
- La búsqueda y la descarga siguen necesitando `yt-dlp`: en Android no funcionan, como el resto de las descargas.
- Las pruebas no usan red; la lectura real de la página y la búsqueda se comprobaron a mano con una canción conocida.
