# 0007. Barra del reproductor responsive: copias sincronizadas, no controles movidos

- **Estado:** aceptada (revisada el 2026-11-15)
- **Fecha:** 2026-11-12
- **Código relacionado:** `modules/player.py` (`_build_bar`, `_relayout`, `_apply_ui`, `_apply_prefs_ui`, `set_bar_visible`)

## Contexto

La barra del reproductor (anterior, play, siguiente, título, barra de la canción, repetición, volumen) no cabe en una
fila en un móvil en vertical (unos 360 px). El umbral es `NARROW_PX = 600`.

## Decisión

- Por debajo del umbral hay dos filas:
  - **Fila 1:** anterior, play, siguiente, repetición, silencio, volumen pequeño (ocupa lo que sobra) y cerrar.
  - **Fila 2:** título, subtítulo y barra de la canción a todo el ancho. *(Revisión del 2026-11-15, tras probar la
    versión anterior en el móvil: antes el volumen ocupaba la segunda fila y la barra de la canción era pequeña.)*
- **Hay dos copias de los controles que cambian de sitio** (repetición y volumen; título y barra de la canción), una
  para ancho y otra para estrecho. Se alternan con `visible` desde `_relayout` y se mantienen sincronizadas desde
  `_apply_prefs_ui`, `_apply_ui` y `_apply_position`.
- La barra de una vista puede ocultarse con `set_bar_visible(False)` sin parar el audio (lo usa el modo «Solo letra»
  de LyriCraft); cada vista nueva vuelve a empezar con la barra visible.

## Alternativas descartadas

- **Mover los mismos controles entre contenedores:** el reparentado de controles en Flet no es seguro.
- **`PopupMenuButton` para el volumen:** un slider dentro de un popup se cierra al tocar, y no se podía verificar sin
  dispositivo.
- **Un panel plegable:** más complejidad sin poder probarlo.

## Consecuencias

- Cualquier control nuevo en la barra debe añadirse a las dos copias y sincronizarse; hay pruebas que lo vigilan.
- `decorate_view` debe llamarse **después** de construir la vista: `main.run_cleanups` pone `page.on_resized = None` en
  cada navegación y `Player._hook_resize` se encadena con el handler del módulo.
- No se debe poner un hijo con `expand=True` dentro de un `Row(wrap=True)`.
- Visto funcionar en el móvil con la 0.5.0.
