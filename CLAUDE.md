# CLAUDE.md — ArtistOS

> Se carga en cada sesión: aquí solo va lo que hace falta **siempre**. El detalle vive en `docs/` y se lee cuando toca:
> - `docs/estado.md`: qué está hecho, qué falta, historial y hoja de ruta del portfolio. **Léelo al empezar una tarea.**
> - `docs/notas-arquitectura.md`: lo que no se deduce del código, módulo a módulo. **Lee la parte del módulo que vas a tocar.**
> - `docs/ci-y-releases.md`: lockfiles, CI, builds de APK y Windows, y lo probado en cada release.
> - `docs/modulos/*-backlog.md`: tareas en orden, con la definición de terminado. `docs/adr/`: decisiones.
>
> Lo marcado como «no verificado» no se ha ejecutado nunca en Flet real.

## 1. Qué es

**ArtistOS** es una suite de gestión y producción para un artista musical (rap/hip-hop, textos en español, bolos en España), hecha con **Flet 0.25.0** y **Python**. Un único código que corre en **escritorio (PC) y empaquetado como APK de Android**. Es un proyecto personal del usuario (desarrollador y artista a la vez), no un producto con terceros. **Desde el 2026-11-27 se contempla que la use más gente**, en español, francés e inglés (ADR 0011); Descargas se mantiene también en la versión pública (ADR 0019).

**Doble objetivo:** además de la app en sí, el repositorio es un **portfolio de DevOps**. El proceso (CI, releases, higiene del repo, documentación) importa tanto como las funciones. Ver la sección 11 de `docs/estado.md`.

Módulos y su paleta ("Pantone") fija:

| Módulo | Para qué | Color |
|---|---|---|
| LyriCraft | Letras, álbumes/temas, beat, metrónomo, abrir DAW | amarillos/ámbar |
| LaSelecta | Biblioteca de beats, descargas, BPM/tonalidad, tracklists | naranjas |
| StagePass | Bolos, caché, gastos | rojos |
| Balance | Finanzas vinculadas a los bolos | verdes |
| Roster | CRM de contactos | azules |

Hay un reproductor **global** que sigue sonando al cambiar de módulo.

## 2. Arquitectura en corto

- `main.py` enruta: pila `[vista vacía, Módulo]`, `run_cleanups` de la vista anterior (anula `page.on_resized`) y, **después** de construir la vista, `shell.decorate_view`, `player.decorate_view` y `shell.show_view`, en ese orden. No toques `page.views` a mano ni leas `view.route`: usa `page.route`.
- `modules/shell.py` pone la navegación (barra lateral desde 900 px, inferior por debajo; ADR 0029). Los módulos miden con `ui_helpers.content_width(page)`, no con `page.width`.
- `modules/data_store.py` es la **única** capa de datos: `get_data()` / `save_data()`, escritura atómica, rutas relativas (`to_stored_path` / `resolve_path`), `schema_version` con migraciones (esquema 2). Las claves del dispositivo van en `LOCAL_KEYS`.
- Los módulos no se llaman entre sí. `modules/player.py` es el reproductor global: no romper su API pública.
- Textos con `from modules import i18n` e `i18n.t("clave.literal")`; `test_i18n` falla si una clave no existe.
- Errores con `applog.get_logger(...)` (variable `_log`), nunca tragados en silencio.
- Pruebas junto al código (`modules/test_*.py`) con `fake_flet.py`; `test_live_lists` usa el Flet real.
- Detalle de cada módulo (sync, Gig Sync, Serato, relocate, descargas, tema…): `docs/notas-arquitectura.md`.

## 3. Comandos

Windows, `venv/` en la raíz con Python 3.15 y Flet 0.25.0. Desde la raíz:

```bash
venv\Scripts\python.exe -m pip install -r requirements-desktop.txt   # o --require-hashes -r requirements-desktop.lock.txt
venv\Scripts\python.exe main.py
venv\Scripts\python.exe -m unittest modules.test_NOMBRE               # cada suite en SU proceso, nunca todas juntas
python -m ruff check .                                                # ruff==0.17.5; no usar ruff format
```

La lista de suites es la de `.github/workflows/ci.yml`. Las pruebas no leen ni escriben `artist_os_data.json`: mantenerlo así. Lockfiles, git-cliff y builds: `docs/ci-y-releases.md`.

## 4. Decisiones

Cada decisión que descarta alternativas es un ADR en `docs/adr/NNNN-titulo-en-minusculas.md` (Estado, Fecha, Contexto, Decisión, Alternativas descartadas, Consecuencias; ver el 0001). No se anotan aquí.

## 5. Errores conocidos, limitaciones y cosas frágiles

- **No ampliar en el sitio una lista que está en pantalla** (Flet 0.25.0). Cada evento llega en un hilo distinto y el cambio de la lista ocurre fuera del cerrojo de `page.update()`: si otro hilo está calculando qué enviar, las filas nuevas quedan como enviadas **sin id** y desde ahí todo `update()` que incluya la lista da `AssertionError`. Para añadir filas: `lista.controls = lista.controls + nuevas` (lista nueva, no `append`/`extend`), con un cerrojo propio. Visto en el móvil con la app de pruebas. **Una prueba con la página simulada y los manejadores de uno en uno no lo detecta:** hace falta una `ft.Page` real con conexión simulada y varios hilos.
- **LaSelecta ya cumple esa regla (arreglado el 2026-11-29):** la Biblioteca se rompía al escribir seguido (reproducido sin ventana; nunca visto en la app real). En `laselecta.py`, lo que repinta listas lleva `@one_at_a_time` (un solo `RLock`, `lists_lock`, que protege además `lib_buttons` y `pl_buttons`); `DownloadsTab.log` usa el suyo; `GigSyncTab.render` tiene otro, porque su revisión lee el USB y una antigua podía quedar en pantalla; `relocate.py` solo sustituye. La lista de la Biblioteca (`library_view.py`, tarea 11) repinta y añade tandas con ese mismo `lists_lock`. **No llamar desde dentro de esos cerrojos a nada que espere a otro hilo.** Los demás módulos no se han revisado.
- **El `.exe` sin firmar** falló dos veces al primer arranque tras extraer el `.zip` (0.7.0: «no se encontró python312.dll»; Lab: `0xc0000022`) y se abrió al reintentar. En el segundo caso el `.zip` y la extracción estaban íntegros. Causa sin confirmar; **no proponer desactivar protecciones**.

- **Solo `modules/tag_writer.py` modifica los archivos de audio del usuario**, y solo cuando pulsa «Escribir en los archivos» y confirma la vista previa (tarea 14, ADR 0013). Editar la ficha y analizar guardan solo en el catálogo: no vuelvas a escribir etiquetas desde otro sitio. Para probarlo, copias de archivos, nunca música real.
- **Solo `modules/organize.py` mueve los archivos de audio del usuario**, y solo al confirmar la vista previa de «Ordenar carpetas del PC» (ADR 0031). Para probarlo, archivos inventados, nunca música real.
- **El Gig Sync de la 0.6.0 daba verdes falsos** (decidía por el nombre). Corregido en la 0.7.0 (tareas 2 y 3 de LaSelecta); quien siga en la 0.6.0 no debe fiarse del verde.
- **`ds.resolve_path` busca como último recurso por nombre de archivo** dentro de `Proyectos/`: puede devolver otro archivo que se llame igual. Desde el ADR 0020, Tracklist y Gig Sync no lo usan así; los beats de ControlRoom, sí.
- **No hay verificación real de nada de UI** (ver la sección 5 de `docs/estado.md`). Todo se probó con `modules/fake_flet.py`, que es un molde simulado, no el comportamiento de Flet.
- **`page.on_resized`:** `main.run_cleanups` lo anula en cada ruta; `Player._hook_resize` se encadena con el handler del módulo, así que `decorate_view` debe llamarse **después** de construir la vista (como hace `main.py`). No lo muevas.
- **Reglas de maquetación:** no poner hijos con `expand=True` dentro de `Row(wrap=True)`.
- **El reproductor usa un solo `ft.Audio` por sesión y cambia su `src`.** Crear uno por tema cerraba `flet.exe` en Windows tras unos pocos saltos (reproducido con Flet real el 2026-12-04). No vuelvas a crear y quitar audios. El metrónomo suena aparte (`metronome_sound.py`, ADR 0027).
- **Un solo SnackBar por sesión** (`ui_helpers.install_snack`, en `main.py`; `snack()` lo reutiliza). Flet 0.25 envuelve el navegador con cada SnackBar del overlay: uno nuevo con música sonando recoloca el árbol y `flet_audio` cancela los avisos del `ft.Audio` sin volver a crearlos (la barra se congela y no pasa al siguiente tema; el sonido sigue). Visto por el usuario el 2026-12-05; causa leída en el código de Flet, sin reproducir con Flet real. **No uses `page.open(ft.SnackBar(...))` ni añadas al overlay controles no visuales (SnackBar, Banner, FilePicker, Clipboard…) después de arrancar**: usa `snack(page, texto, duration=ms)`.
- **`_on_state` ignora eventos de audios sustituidos** (`e.control is not self.ctl`). Es lo que evita que un audio viejo dispare avances; no lo quites.
- **El análisis y los escaneos actualizan la UI desde hilos** (patrón ya existente; `_upd` traga excepciones). Al salir de la vista, el hilo del análisis se detiene en la siguiente pista (`state["alive"]`) y guarda lo hecho.
- **Finales de línea:** `laselecta.py` usa **CRLF**; `player.py` usa LF. Al editar por script, conserva cada formato o los parches dejarán de aplicar.
- `artist_os_data.json` de la raíz contiene **los datos reales de quien usa la app**. No lo reescribas ni lo uses para pruebas; `resolve_path` sabe resolver sus rutas heredadas. **Está en `.gitignore`**: nunca lo añadas con `git add -f`.
- **El JSON real también es la semilla de Android:** `data_store.get_data()` copia `BUNDLED_FILE` (el `artist_os_data.json` de la raíz) al almacenamiento de la app en la primera ejecución. Un APK construido desde este repo tal cual **llevaría dentro los datos reales del usuario**. Antes de publicar ningún APK hay que sustituir la semilla por una vacía o de ejemplo.
- **Finales de línea:** no hay `.gitattributes` y la máquina tiene `core.autocrlf=true`. En el índice de git todo está en LF; el CRLF de `laselecta.py` solo existe en la copia de trabajo. Un clon en Linux (CI) verá LF en todo.
- **Errores silenciados:** resuelto el 2026-11-14 con `modules/applog.py` (ver `docs/notas-arquitectura.md`). Los 31 sitios que tragaban una excepción (28 `except Exception` y 3 `except OSError` de `data_store`) siguen sin relanzarla, pero ahora la anotan con su traza. **Sin verificar:** que el archivo se cree en Android real y en el `.exe` de Windows; solo se ha probado en carpeta temporal en Windows. El log puede contener rutas del disco del usuario: `logs/` está en `.gitignore` y en las exclusiones de `flet build`. Quedan sin log los `except` que ya avisan al usuario con `snack`.
- El panel de `ft.Slider` (volumen) usa `divisions=20` (pasos del 5 %) y `label="{value}%"`.

## 6. Convenciones

- **Idioma:** todo en español (interfaz, comentarios, docstrings, respuestas). Identificadores en inglés o mixtos como ya aparecen.
- **Commits:** convencionales en español: `feat(laselecta): ...`, `fix(...)`, `docs(...)`, `chore(release): vX.Y.Z`.
- **Versionado:** semver informal; función nueva sin romper nada → minor. Decir al usuario si procede subir versión.
- **Paleta** por módulo (sección 1); la barra del reproductor recibe el `theme` del módulo. Iconos: `ft.Icons`.

## 7. Cómo prefiere el usuario que se trabaje

- **Antes de escribir código**, un resumen corto: qué archivos se tocan y qué decisiones de diseño se toman.
- **Cambios mínimos:** solo las partes modificadas; no reescribir archivos enteros. El comportamiento actual queda intacto.
- **Probar la lógica antes de entregar**, con `ft` simulado si no se puede ejecutar Flet, incluyendo casos límite.
- **Decir explícitamente qué NO se ha podido comprobar** (Android real, `ft.Audio` real, `.exe`…). Nada simulado se presenta como verificado.
- **Al final:** mensaje de commit sugerido y si procede subir versión.
- Si falta un archivo para hacerlo bien, **pedirlo** antes de adivinar.
- Siempre: compatible con Flet 0.25.0 (comprobar la API real antes de usarla), PC y Android, paleta por módulo, arquitectura modular estricta, uso seguro de `os`, `subprocess` y `threading`.
- Mantener ArtistOS aislado del resto de proyectos de la cuenta: configuración, skills e instrucciones solo dentro de este repositorio.
- **Rama + PR siempre**, nunca commits directos a `main`. Claude escribe el código, abre el PR y lo fusiona (`gh pr merge --merge --delete-branch`) **solo** con el CI en verde y el usuario confirmando que funciona en PC. Los tags de release los crea y sube el usuario. Explicar los pasos de GitHub.
- **Copia local del usuario (pedido el 2026-12-06):** el usuario no cambia de rama a mano. Claude, en su PC
  (`C:\Proyectos\ArtistOS`, con el git de Windows; nunca desde un Linux montado, que ve CRLF como cambios), al abrir un PR
  para probar: `git fetch --prune` y `git checkout` de la rama del PR; al fusionarlo: `git checkout main`,
  `git pull --ff-only` y `git branch -d` de las ramas locales ya fusionadas (nunca `-D`, nunca worktrees). **Si hay cambios
  reales sin commitear, no toca nada** y se lo dice. No lee ni toca `artist_os_data.json`.
- **No publicar un APK** construido desde la carpeta de trabajo: el `artist_os_data.json` real se empaquetaría como semilla.
- No añadir herramientas de escaparate (Kubernetes, Terraform…) sin un motivo real dentro del proyecto.
- Al acabar una tarea, actualizar `docs/estado.md` y el backlog del módulo en el mismo PR.
- Skills del proyecto en `.claude/skills/`: `tarea-backlog`, `release`, `nuevo-modulo`.
