# 0001. ControlRoom como módulo contenedor y LyriCraft como submódulo

- **Estado:** aceptada
- **Fecha:** 2026-11-14
- **Diseño relacionado:** [docs/modulos/controlroom.md](../modulos/controlroom.md)

## Contexto

LyriCraft mezcla dos trabajos distintos en una sola pantalla: organizar los proyectos (crear álbum, carpeta y tema;
renombrar, mover, borrar) y escribir la letra de un tema con su beat. Además, el artista quiere un sitio para la parte de
producción y gestión del proyecto (con el manager) y, más adelante, utilidades para músicos. Meter todo eso en la
pantalla actual la haría inmanejable, sobre todo en móvil.

LaSelecta ya resuelve un problema parecido con un `ft.Tabs` de cuatro pestañas dentro de una sola vista.

## Decisión

- El módulo pasa a llamarse **ControlRoom**, con ruta `/controlroom`, y es un contenedor con pestañas como LaSelecta.
- Submódulos del MVP: **Producer** (estructura y ficha del proyecto) y **LyriCraft** (escritura de letras con la barra de
  beat, DAW y metrónomo). **Composer** queda para después y no se crea una pestaña vacía.
- **Ensayo** no es parte de ControlRoom: irá a StagePass.
- Se mantiene la paleta ámbar y su clave `"LyriCraft"` en `theme_manager`, y el valor guardado `"module": "LyriCraft"`
  de cada proyecto. `/lyricraft` sigue funcionando como alias.

## Alternativas descartadas

- **Dejar LyriCraft como está y añadir funciones:** la pantalla ya tiene seis botones de jerarquía, dos barras y el
  editor; en móvil no cabe más.
- **Módulos independientes en el Hub** (Producer y LyriCraft como tarjetas separadas): comparten el tema seleccionado y
  la paleta; separarlos obligaría a pasar el estado entre rutas, y `main.run_cleanups` lo reinicia todo al navegar.
- **Cambiar también el valor guardado `module` a `"ControlRoom"`:** es un renombrado de valor en el JSON, que según la
  regla del proyecto exige subir `schema_version` y escribir una migración, sin ningún beneficio para el usuario.
- **Crear ya las pestañas Composer y Ensayo vacías:** prometen algo que no existe y se quedan sin mantener.

## Consecuencias

- El cambio es de interfaz: no toca el esquema del JSON.
- El nombre visible (ControlRoom) y el guardado (`LyriCraft`) dejan de coincidir. Hay que dejarlo claro en el código y en
  CLAUDE.md para que nadie lo «arregle».
- El contenedor tiene que coordinar lo que hoy es de una sola vista: `page.on_resized`, `file_picker.on_result`, las
  funciones de limpieza y el tema seleccionado, compartido por las dos pestañas.
- Nuevos submódulos (Composer) se añaden como pestañas sin tocar el resto de la app.
