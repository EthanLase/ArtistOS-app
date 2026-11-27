# 0018. Gig Sync se mantiene; se rehace su forma de copiar

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-27
- **Código relacionado:** `render_sync` y `execute_sync` en `modules/laselecta.py`; `DiskFiles.receive` en
  `modules/sync_files.py`

## Contexto

Gig Sync copia una tracklist a un USB o disco. Leyendo el código: decide por el **nombre** del archivo (una copia vieja
o a medias sale como actualizada y no se repite); copia todo a la raíz del destino (dos temas con el mismo nombre de
archivo chocan); salta sin avisar los originales que faltan; y no muestra progreso, no se puede cancelar ni impide lanzar otra
copia a la vez. Hoy casi no se usa, porque no hay bolos.

## Decisión

- **La pantalla se queda como está** y se arregla la copia: comprobar el contenido, no sobrescribir un archivo distinto,
  resolver los nombres repetidos de forma que repetir la copia los reconozca, informar de lo copiado, lo fallido y lo no
  encontrado, con progreso, cancelar y una sola copia a la vez.
- La lógica va en un **módulo propio, sin interfaz y con pruebas**, que servirá igual si la función cambia de sitio.
- Va al principio del backlog: un «verde» falso puede descubrirse en pleno bolo.

## Alternativas descartadas

- **Convertirlo en un botón «Copiar a USB» de cada tracklist** (fue la primera recomendación): al compararlo bien, las
  correcciones importantes caben en las dos opciones; esta solo ganaba en orden de la interfaz, y obligaba a rehacer una
  pantalla sin bolos que digan qué hace falta.
- **Ampliar la pestaña** para preparar bolos (estado de varios discos, etc.): el mayor coste, sin uso que lo guíe.

## Consecuencias

- Sigue habiendo una pestaña y un selector de tracklist aparte.
- Comprobar el contenido es más lento que mirar el nombre, sobre todo en un USB lento: la pantalla tiene que distinguir
  «sin comprobar» de «copiado».
- Dejar la lista en el destino es una función nueva y queda para después.
- Falta probarlo con un USB real.
