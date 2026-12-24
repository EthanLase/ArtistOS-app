# ControlRoom: backlog

Tareas del MVP en el orden en que deben hacerse. Cada una es **un PR** desde su propia rama. Diseño en
[controlroom.md](controlroom.md); decisiones en los ADR 0001–0004.

Reglas que valen para todas (CLAUDE.md, sección 9): resumen de archivos y decisiones antes de escribir código; cambios
mínimos; lógica probada con `modules/fake_flet.py` (cada suite en su proceso); `ruff check .` limpio; decir qué **no** se ha
comprobado en Flet real ni en Android; nunca usar el `artist_os_data.json` real.

**Ninguna tarea sube `schema_version`.** Solo la 1 cambia el JSON, y solo añadiendo claves con valor por defecto.

---

## 1. `feat(data_store): valores por defecto de la ficha de proyecto e id de tema`

- **Qué:** en `_normalize`, `setdefault` de `target_date` (`""`), `notes` (`""`) y `team` (`[]`) en cada proyecto, y de
  `id` (`new_id("track")`) en cada tema de la raíz y de las subcarpetas.
- **Hecho cuando:** nuevas pruebas en `modules/test_data_store.py` cubren: proyecto antiguo sin las claves; temas sin
  `id` dentro y fuera de subcarpetas; que no se pisan valores existentes; que los `id` generados son únicos; que
  `schema_version` sigue en 1 al guardar. La suite entera pasa y no hay cambios de interfaz.
- **JSON:** sí, solo añade claves. **Sin migración.**

## 2. `refactor(controlroom): contenedor con pestañas Producer y LyriCraft`

- **Qué:** nuevo `modules/controlroom.py` con `ft.Tabs`. Ruta `/controlroom` en `main.py` (`ROUTES` y
  `MODULE_BY_ROUTE` → paleta `"LyriCraft"`); `/lyricraft` sigue como alias. El árbol y los diálogos de jerarquía pasan a
  la pestaña Producer; la barra de beat, el formato y el editor, a LyriCraft. **Mismo comportamiento que hoy**, salvo que
  están en dos pestañas.
- **Hecho cuando:** el tema seleccionado es compartido; cambiar de pestaña con cambios sin guardar los vuelca
  (`flush_pending`); hay un único `page.on_resized`, un único `file_picker.on_result` y una única función de limpieza
  registrada; la tarjeta del Hub dice «ControlRoom». Pruebas con `fake_flet` del estado compartido y del volcado al
  cambiar de pestaña. Comprobado que `/lyricraft` sigue abriendo el módulo.
- **JSON:** no.

## 3. `feat(lyricraft): selector compacto de tema`

- **Qué:** sustituir en LyriCraft el árbol y el botón «Álbumes y temas» del móvil por un selector «Álbum › Carpeta ›
  Tema». Sin tema seleccionado, el editor y la barra de beat quedan desactivados (como hoy).
- **Hecho cuando:** se puede llegar a cualquier tema de cualquier álbum, incluidos los de subcarpetas; el selector no
  desborda a 360 px (sin `expand=True` dentro de `Row(wrap=True)`); al cambiar de tema se guarda lo pendiente. Pruebas
  con `fake_flet` de la lista de opciones (álbum vacío, carpeta vacía, sin proyectos).
- **JSON:** no.

## 4. `feat(producer): ficha del proyecto con estado, fecha objetivo y notas`

- **Qué:** panel de ficha en Producer para el proyecto seleccionado. `status` sigue siendo texto libre. Comprobar
  antes en Flet 0.25.0 cómo se usa `ft.DatePicker`; si no es fiable, campo de texto validado `AAAA-MM-DD`.
- **Hecho cuando:** los tres campos se editan y se guardan con `ds.save_data()`; una fecha no válida no se guarda y
  avisa; `""` borra la fecha. Pruebas de la validación de fecha y del guardado.
- **JSON:** usa las claves de la tarea 1. Sin cambios nuevos.

## 5. `feat(producer): equipo del proyecto con rol por proyecto`

- **Qué:** en la ficha, lista de contactos de Roster con su rol en el proyecto; añadir (elegir contacto + escribir
  rol), editar rol y quitar. En `modules/roster.py`, al borrar un contacto, quitarlo también de `team` en todos los
  proyectos y avisarlo en el texto de confirmación.
- **Hecho cuando:** no se puede añadir dos veces el mismo contacto a un proyecto; los `contact_id` que no existen se
  ignoran al mostrar; borrar un contacto en Roster lo quita de bolos y proyectos. Pruebas de las tres cosas.
- **JSON:** usa `team` de la tarea 1. Sin cambios nuevos.

## 6. `feat(producer): eliminar álbum y carpeta`

- **Qué:** en Producer, eliminar el álbum seleccionado y eliminar una carpeta (con sus temas), con `confirm_dialog` y el
  aviso de que los archivos del disco no se borran. Si el reproductor está sonando un archivo de ese álbum, se para (como
  ya hace «Mover»).
- **Cambios al implementarla (decididos con el usuario el 2026-11-14):** un menú «⋮» con «Eliminar» en cada fila del árbol
  (álbum, carpeta o tema), en lugar de actuar sobre lo seleccionado: en Producer, tocar un tema abre LyriCraft y las
  carpetas y álbumes no se pueden seleccionar, así que solo se podía borrar lo recién creado. Borrar una carpeta **no** borra sus
  temas: pasan a la raíz del álbum. El reproductor **no** se para: el disco no cambia, a diferencia de «Mover».
- **Hecho cuando:** tras borrar, la selección queda en un elemento válido o vacía sin errores de índice; se borra el
  `ds.STATE["project_id"]` si apuntaba al álbum borrado. Pruebas de índices en los casos límite (último álbum, carpeta
  con el tema seleccionado).
- **JSON:** no.

## 7. `refactor(hub): el Hub solo lista proyectos y abre Producer`

- **Qué:** quitar de `modules/hub.py` el campo «Nuevo proyecto» (`add_project`) y el botón de eliminar. «Abrir» va a
  `/controlroom` con el proyecto seleccionado en la pestaña Producer. Mensaje de lista vacía: «Crea tu primer proyecto en
  ControlRoom».
- **Hecho cuando:** el Hub no escribe en `data["projects"]`; abrir un proyecto antiguo (`"module": "LyriCraft"`) lleva a
  ControlRoom › Producer con él seleccionado.
- **JSON:** no.

---

## 8. `feat(lyricraft): cargar y reproducir la mezcla de un tema`

- **Pedida por el usuario el 2026-12-23**, fuera del MVP. Junto al beat, cada tema guarda su última mezcla (con la voz).
- **Hecho el 2026-12-23** (ADR 0026): «Cargar Mezcla» y «Play Mezcla» en LyriCraft; mover el tema mueve su mezcla y la
  sincronización la copia como los beats. De paso, cargar un archivo ya no pierde la letra sin guardar.
- **Probado** con Flet simulado y, la pantalla y «Play Mezcla», con Flet 0.25.0 web a 1200 y 390 px. En el móvil las
  herramientas abiertas se desplazan para dejar sitio a la letra. El usuario lo probó en PC el 2026-12-24
  («suena perfecto»). Falta en el móvil.
- **JSON:** clave nueva `mix_path`, sin migración.

## 9. `feat(lyricraft): sonido en el metrónomo`

- **Pedida por el usuario el 2026-12-23**, junto con poner la mezcla encima del metrónomo.
- **Hecho el 2026-12-24** (ADR 0027): suena a la vez que el beat o la mezcla y se puede silenciar. Cambiar el BPM en
  marcha cambia el sonido; un número a medio escribir (menos de 20) se ignora.
- **Oído por el usuario en PC el 2026-12-24** («suena perfecto»). Falta en el `.exe` y en el móvil (con un APK nuevo).
- **JSON:** no; el silencio se recuerda en la sesión.

---

## Después del MVP (sin orden ni PR asignado)

- `feat(lyricraft)`: historial de mezclas con nota y fecha, si hace falta (descartado de momento en el ADR 0026).
- `feat(producer)`: lista fija de estados, con correspondencia para el `"Activo"` heredado.
- `feat(producer)`: samples usados por tema (origen, titular de derechos, estado de liberación).
- `feat(stagepass)`: enlazar bolos a un proyecto. Requiere diseño de StagePass.
- `feat(balance)`: gastos del disco. Requiere diseño propio; probablemente cambia `finances` y **exige migración**.
- `feat(composer)`: decidir primero si es pestaña o campos del tema.

**Versión:** las tareas 2, 3 y 7 cambian la forma de usar la app y las 4–6 añaden funciones. Al terminar el MVP procede
subir de minor (0.3.0 → 0.4.0) en una sola release, no una por PR.
