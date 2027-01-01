# 0031. Ordenar la música por géneros, también en las carpetas del PC

- **Estado:** aceptada al fusionar su PR
- **Fecha:** 2027-01-01
- **Código relacionado:** `modules/organize.py`, `modules/genre_view.py`, `catalog.move_track`, `library_scan.exclusive`

## Contexto

El usuario no sabía cómo organizar su música y pidió hacerlo por géneros, también en las carpetas del PC. El diseño de
LaSelecta decía que la app no mueve archivos para ordenarlos (`docs/modulos/laselecta.md`, §9). El género ya era un
campo de la ficha, pero había que escribirlo canción a canción.

## Decisión

- **Una pestaña «Géneros» en LaSelecta**, no otra herramienta: la misma música, sin duplicar el catálogo.
- El género sigue siendo el campo de la ficha. Cambiarlo guarda **solo en el catálogo** (ADR 0013).
- **Mover archivos, solo a petición**, tras una vista previa con el origen y el destino de cada uno y una confirmación.
- Cada archivo va a `<carpeta de la Biblioteca>/<Género>/`: nunca sale de su carpeta ni cambia de disco, así que es un
  cambio de nombre y no una copia que pueda quedarse a medias. **Nunca se sobrescribe.**
- Lo que está en subcarpetas se queda, salvo que se marque lo contrario.
- **No se mueve** lo de ArtistOS (`Proyectos/` y sus datos), lo que usa un tema de ControlRoom (su ruta viaja al móvil),
  las copias de Gig Sync ni lo que está en una subcarpeta con un proyecto de un DAW.
- **Se puede deshacer**, hasta diez veces seguidas. El registro se escribe antes de mover nada, en la tabla `meta` del
  catálogo: no sube el esquema, y una versión anterior de la app puede seguir usando el mismo catálogo.
- Solo en escritorio. En Android la pestaña agrupa y clasifica, pero no mueve archivos.

## Alternativas descartadas

- **Otra herramienta u otro módulo:** tendría la misma música en dos sitios.
- **Copiar en vez de mover:** ocupa el doble y deja dos versiones de cada canción.
- **Una carpeta de destino común:** podría ser otro disco, y entonces mover es copiar y borrar.
- **Mover al cambiar el género:** movería archivos sin enseñarlo antes.
- **Dejar que el reescaneo encuentre lo movido por su huella:** no sirve para los formatos sin huella ni si hay copias.

## Consecuencias

- Serato, Rekordbox y los DAW guardan la ruta de cada archivo: pierden los que se muevan. La confirmación lo avisa.
- Deshacer devuelve los archivos, no los géneros.
- Importar un catálogo anterior trae también su registro: lo movido después ya no se puede deshacer desde la app.
