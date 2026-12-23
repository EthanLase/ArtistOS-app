# ControlRoom

> Diseño conceptual cerrado el 2026-11-14. **Nada de esto está implementado todavía**: hoy el código sigue siendo
> `modules/lyricraft.py` (ruta `/lyricraft`). Las tareas para llegar aquí están en
> [controlroom-backlog.md](controlroom-backlog.md) y las decisiones, en los ADR 0001–0004 de [`docs/adr/`](../adr/).

## 1. Propósito

ControlRoom es el módulo de **creación musical** de ArtistOS: todo lo que pasa desde que existe un proyecto (álbum, EP,
single) hasta que sus temas están escritos y producidos. Sustituye al módulo LyriCraft actual, que pasa a ser uno de sus
submódulos.

| Submódulo | Para qué | Estado |
|---|---|---|
| **Producer** | Estructura del proyecto (álbum → carpeta → tema) y su ficha de gestión: estado, fecha objetivo, notas y equipo con rol en el proyecto. Es la vista del productor que trabaja con el manager. | MVP |
| **LyriCraft** | Escribir la letra de un tema, con el beat sonando, metrónomo y acceso al DAW. Es el LyriCraft de hoy sin el árbol ni la creación de elementos. | MVP |
| **Composer** | Utilidades para productores y músicos: anotar melodías, partituras, samples usados. | Después (ver §8) |

**Ensayo** (riders, planificación de ensayos, información previa al concierto) **no es parte de ControlRoom**: será un
submódulo de StagePass, porque depende del bolo y no del disco.

Paleta: la de LyriCraft (amarillos/ámbar). La clave de tema sigue siendo `"LyriCraft"` en `theme_manager` (ADR 0001).

## 2. Usuario y casos de uso

Usuario único: el artista, que es también quien gestiona sus proyectos. Trabaja en PC (escritura larga, DAW) y en
Android (apuntar o repasar letras fuera de casa).

1. **Crear un proyecto** («Álbum de ejemplo») en Producer, con carpetas («Singles», «Demos») y temas.
2. **Ficha del proyecto:** marcar el estado, poner una fecha objetivo de lanzamiento y apuntar notas para el manager.
3. **Equipo del proyecto:** vincular contactos de Roster con un rol propio en ese proyecto («Juan — mezcla»,
   «Ana — portada»), aunque en Roster tengan otro rol general.
4. **Escribir una letra:** en LyriCraft, elegir tema con el selector, cargar o reproducir su beat y escribir.
5. **Reorganizar:** renombrar, mover un tema o una carpeta a otro álbum (con sus archivos), borrar.
6. **Abrir en el DAW** el proyecto vinculado al tema, o su carpeta (solo escritorio).
7. **Exportar** una letra a TXT (en Android, además, se copia al portapapeles).

Caso límite asumido: **no hay letras sin tema.** Si una idea suelta merece guardarse, se crea un tema para ella (ADR 0002).

## 3. Pantallas

ControlRoom es una vista con `ft.Tabs`, como LaSelecta, en la ruta `/controlroom`. `/lyricraft` sigue existiendo como
alias, porque el Hub construye rutas con el campo `module` de cada proyecto, que vale `"LyriCraft"`.

**Producer**
- Árbol álbum → carpeta → tema (el actual de LyriCraft) con «+ Álbum», «+ Carpeta», «+ Tema», «Renombrar», «Mover» y
  «Eliminar». «Eliminar» está en el menú «⋮» de cada fila del árbol (álbum, carpeta o tema), sin seleccionar antes.
  «+ Tema» y «+ Carpeta» eligen en un desplegable el álbum (y la carpeta) de destino, y el «⋮» de álbumes y carpetas
  tiene atajos «Nuevo tema aquí» y «Nueva carpeta».
  Borrar una carpeta pasa sus temas a la raíz del álbum; borrar un tema o un álbum pierde sus letras, y el aviso
  dice cuántas. Los archivos del disco no se tocan.
- Ficha del proyecto seleccionado: estado, fecha objetivo, notas y equipo (lista de contacto + rol, con añadir/quitar).
- En móvil, el árbol sigue abriéndose en un panel inferior (`BottomSheet`), como ahora.

**LyriCraft**
- Arriba, un selector compacto de tema («Álbum › Carpeta › Tema») en lugar del árbol.
- Barra de beat: cargar beat, play/pausa (reproductor global), abrir con el reproductor del sistema*, abrir en DAW*,
  vincular DAW*.
- Barra de mezcla (2026-12-23, ADR 0026): cargar la última mezcla del tema (con la voz), play/pausa y abrir con el
  reproductor del sistema*.
- Metrónomo con sonido y luz (2026-12-24, ADR 0027), con un botón para dejar solo la luz.
- Barra de formato (título, tamaño, color, alineación) y editor de letra, con el indicador de guardado actual.
- Exportar TXT y guardar.

\* Solo escritorio: ya está oculto en Android hoy.

**Hub** (ADR 0004): deja de crear y borrar proyectos. Lista los proyectos y «Abrir» lleva a ControlRoom › Producer con el
proyecto seleccionado. La tarjeta de módulo «LyriCraft — Letras y DAWs» pasa a «ControlRoom».

## 4. Datos

Todo vive en `data["projects"]` y se accede solo con `data_store.get_data()` / `save_data()`.

**Estructura (sin cambios):** proyecto → `subfolders[]` (un solo nivel) → `tracks[]`, y también `tracks[]` en la raíz del
proyecto.

**Proyecto**

| Campo | Tipo | Obligatorio | Por defecto | Nuevo |
|---|---|---|---|---|
| `id` | texto `proj_xxxxxxxx` | sí | se genera | — |
| `name` | texto | sí | `"Sin título"` | — |
| `folder` | texto (carpeta en disco, estable aunque se renombre) | sí | `safe_name(name)` | — |
| `module` | texto | sí | `"LyriCraft"` (**no se cambia**, ADR 0001) | — |
| `status` | texto libre | sí | `"Activo"` | — |
| `subfolders` | lista de `{name, tracks}` | sí | `[]` | — |
| `tracks` | lista de temas | sí | `[]` | — |
| `target_date` | texto ISO `"AAAA-MM-DD"` o `""` | no | `""` | **sí** |
| `notes` | texto | no | `""` | **sí** |
| `team` | lista de `{contact_id, role}` | no | `[]` | **sí** |

**Tema** (sin campos nuevos; solo se garantiza el `id`)

| Campo | Tipo | Obligatorio | Por defecto |
|---|---|---|---|
| `id` | texto `track_xxxxxxxx` | sí (**ahora garantizado** por `_normalize`) | se genera |
| `title` | texto | sí | `"Tema Sin Título"` |
| `folder` | texto (carpeta en disco) | sí | `safe_name(title)` |
| `lyrics` | texto | no | `""` |
| `font_size` | entero 12–48 | no | `16` |
| `text_color` | texto (clave del mapa de colores) | no | `"Blanco"` |
| `alignment` | `"Izquierda" \| "Centro" \| "Derecha"` | no | `"Izquierda"` |
| `beat_path` | ruta relativa a `MUSIC_DIR` o `""` | no | `""` |
| `mix_path` | ruta relativa a `MUSIC_DIR` o `""` (la última mezcla, ADR 0026) | no | `""` (no se añade al cargar) |
| `daw_path` | ruta absoluta del sistema o `""` | no | `""` |

**Impacto en el esquema:** solo se **añaden** claves con valor por defecto en `_normalize`. **`schema_version` se queda
en 1 y no hay migración** (regla de la sección 2 de CLAUDE.md). Un JSON antiguo abre igual; uno escrito por la versión
nueva abre en la antigua (las claves de más se ignoran y se conservan).

Por qué `team` y no `contacts_linked`: en los bolos, `contacts_linked` es una lista de ids. Usar el mismo nombre con otra
forma sería una trampa (ADR 0003).

## 5. Relaciones con otros módulos

| Módulo | Relación | MVP |
|---|---|---|
| **Roster** | `team[].contact_id` apunta a `contacts[].id`. Al borrar un contacto, Roster lo quita también de `team` de todos los proyectos (como ya hace con los bolos). Producer ignora los `contact_id` que no existan. | Sí |
| **Hub** | Lista proyectos y abre Producer (`ds.STATE["project_id"]`). Ya no crea ni borra. | Sí |
| **Reproductor global** | LyriCraft reproduce el beat y la mezcla del tema con `player.play(..., source="LyriCraft")`. Cambiar de pestaña no corta la música. | Sí (ya existe) |
| **StagePass** | Enlazar bolos a un proyecto (gira de presentación). Hoy no existe el concepto «gira». | Después |
| **Balance** | Gastos del disco (estudio, mezcla, máster, portada). Hoy cada expediente de `finances` está atado a un bolo (`event_id`). | Después: necesita su propio diseño |
| **LaSelecta** | Ninguna directa. Posible solapamiento futuro: samples y biblioteca de beats. | No |

## 6. Plataformas y dependencias

- Nada del MVP depende de `librosa` ni de `yt-dlp`: **funciona igual en PC y Android**.
- Solo escritorio (ya hoy): abrir con el reproductor del sistema, abrir en DAW, vincular DAW (`open_with_system`).
- En Android, el selector de archivos devuelve una copia temporal: por eso el beat se **copia** a la carpeta del tema.
- La fecha objetivo usa un control de Flet 0.25.0 que hay que comprobar antes de usar (`ft.DatePicker` y cómo se abre
  en 0.25). Si da problemas, un campo de texto validado como `AAAA-MM-DD` es aceptable.
- **Google Drive y vista web de solo lectura:** el modelo sigue enlazando por `id` (nunca por índice) y las fechas van en
  ISO, así que se puede serializar y leer desde fuera sin conocer la app. Las rutas de beat son relativas a `MUSIC_DIR`;
  `daw_path` es absoluta y **no viaja** entre dispositivos.

## 7. MVP y después

**MVP**
1. Valores por defecto de `target_date`, `notes`, `team` e `id` de tema en `_normalize`.
2. Contenedor ControlRoom con pestañas Producer y LyriCraft; el árbol pasa a Producer sin cambiar su comportamiento.
3. Selector compacto de tema en LyriCraft.
4. Ficha del proyecto (estado, fecha, notas).
5. Equipo con rol por proyecto y limpieza desde Roster.
6. Eliminar álbum y carpeta en Producer; el Hub solo lista y enlaza.

**Después**
- Composer (ver §8).
- Lista fija de estados (Idea → Producción → Mezcla → Máster → Publicado) en lugar de texto libre.
- Bolos enlazados a un proyecto (StagePass) y gastos del disco (Balance).
- Samples usados por tema, con origen y estado de derechos.

## 8. Qué NO hará

- **No guarda letras sin tema** ni varias versiones de una letra (ADR 0002).
- **No gestiona ensayos, riders ni setlists**: eso es StagePass › Ensayo.
- **No graba audio** ni hace análisis de BPM/tonalidad (eso está en LaSelecta, solo escritorio).
- **No lleva gastos** en el MVP; los gastos siguen siendo de los bolos en Balance.
- **No renombra carpetas en disco** al renombrar un álbum o tema (`folder` es estable, como hoy).
- **Composer no existe en el MVP**, y puede que no exista como pestaña: varias de sus piezas encajan mejor como campos del
  tema. «Partituras»: Flet 0.25.0 no tiene visor de PDF (en escritorio se abriría con el sistema; en Android, solo como
  imagen). «Melodías»: si son texto, son un campo; si son audio, grabar en Android con Flet 0.25.0 no está comprobado.
  «Samples»: es un dato legal y de dinero; encaja en Producer.

## 9. Riesgos y preguntas abiertas

- **Estado compartido entre pestañas.** Producer y LyriCraft trabajan sobre el mismo tema seleccionado. Si hay una letra
  sin guardar y en Producer se renombra, mueve o borra ese tema, hay que volcarla antes (`flush_pending`). Es el punto más
  fácil de romper en el paso 2.
- **`file_picker.on_result` es único por vista** y `main.run_cleanups` lo anula. Si Producer y LyriCraft necesitan el
  selector de archivos, el contenedor debe repartir el resultado según quién lo pidió.
- **`page.on_resized`** también lo anula `run_cleanups` en cada ruta, y `Player._hook_resize` se encadena con el del
  módulo: el contenedor debe tener un único manejador que avise a las dos pestañas.
- **Alias `/lyricraft`:** desde la tarea 7 el Hub ya no construye la ruta con `module.lower()` y nadie navega al alias;
  se conserva en `main.py` porque no cuesta nada. Quitarlo sería un cambio aparte.
- **Nada de esto se ha visto en Flet real ni en Android.** `ft.Tabs` dentro de una vista con `BottomSheet` y el selector
  compacto a ~360 px están sin probar.
- Abiertas: ¿qué estados tendrá la lista fija? ¿El rol del equipo es texto libre o una lista sugerida? ¿Composer llega a
  ser pestaña o se reparte en campos del tema?
