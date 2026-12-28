# 0029. Navegación fija en todas las pantallas y aspecto plano común

- **Estado:** aceptada al fusionar su PR
- **Fecha:** 2026-12-28
- **Código relacionado:** `modules/shell.py`, `main.py`, `modules/theme_manager.py`, `modules/ui_helpers.py`

## Contexto

Para ir de un módulo a otro había que volver al Hub, que además se construía por debajo de cada módulo aunque no se
viera. En PC el contenido se estiraba sin aprovechar el ancho. Cada pantalla ponía sus propios tamaños, y los menús y
desplegables usaban el azul por defecto de Flet en lugar del color del módulo.

## Decisión

- **Una navegación fija.** A partir de 900 px, barra lateral de 208 px con los seis destinos, «Sincronizar» y «Ajustes»;
  por debajo, barra inferior con los seis. Las dos se construyen a la vez y solo cambia cuál se ve, porque mover
  controles entre contenedores falla en Flet 0.25.0.
- **La pone `shell.decorate_view` desde el enrutador**, antes que el reproductor. Los módulos no saben que existe, salvo
  «Solo letra», que la oculta con `shell.set_nav_visible`. El título, el subtítulo y las acciones de cada pantalla salen
  de `build_appbar`; las acciones se dan como función porque cada cabecera necesita sus propios controles.
- **El Hub pasa a ser «Inicio»**, con datos en cada mosaico, los proyectos y los próximos bolos. Debajo de un módulo
  queda una vista vacía, que basta para que funcione el botón atrás.
- **Sin animación al cambiar de pantalla.** Con la navegación fija, la de serie parecía abrir otra ventana. La vista
  nueva se pone encima y la vieja se retira después (`shell.show_view`).
- **Un tema de Flet por módulo** (`theme_manager.flet_theme`) y piezas comunes en `ui_helpers` (`panel`, `rows_panel`,
  `badge`, `empty_state`, `segmented`…). Un solo botón destacado por pantalla.
- Se mantienen los tres modos, la familia de color de cada módulo, las esquinas de 4 px y el logotipo.

## Alternativas descartadas

- **`ft.NavigationRail` y `ft.NavigationBar`:** no permiten un color por destino ni separar abajo Sincronizar y Ajustes.
- **Un menú desplegable (hamburguesa):** esconde los módulos y añade un toque a cada cambio.
- **Cambiar los controles de sitio al estrechar la ventana:** es lo que rompe Flet 0.25.0.
- **Reducir a un solo modo de tema:** los tres son una decisión del autor.

## Consecuencias

- El ancho útil no es el de la ventana: hay que usar `ui_helpers.content_width(page)`, no `page.width`.
- La barra inferior quita 64 px de alto en el móvil; con el teclado abierto, «Solo letra» la oculta.
- Una pantalla nueva se añade en `shell.MODULES` además de en `main.ROUTES`; `test_shell` comprueba que coinciden.
