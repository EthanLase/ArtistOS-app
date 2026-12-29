# App del móvil (APK): backlog

Mejoras que el usuario vio usando el APK de la 0.10.0 (2026-12-14), en el orden acordado con él. Cada tarea es un PR
desde su propia rama, salvo la 1 y la 2, que van juntas (decisión del usuario, 2026-12-14).

Reglas que valen para todas (CLAUDE.md, sección 7): resumen de archivos y decisiones antes de escribir código; cambios
mínimos; lógica probada con `modules/fake_flet.py` (cada suite en su proceso); `ruff check .` limpio; decir qué **no**
se ha comprobado en Flet real ni en Android; nunca usar el `artist_os_data.json` real.

---

## 1. `feat(laselecta): botones de la Biblioteca plegados tras «Acciones» en el móvil`

- **Qué:** en el móvil, los ocho botones de la Biblioteca ocupaban casi toda la pantalla y la lista se quedaba en una
  fila visible (capturas del usuario). En pantalla estrecha (`library_list.layout_for` = `narrow`) se pliegan tras un
  botón «Acciones» al lado de «Filtros», y al abrirlo salen debajo del buscador. En PC siguen a la vista, encima del
  buscador, como antes. «Analizar BPM y tonalidad» se oculta cuando no hay `librosa` (el APK no la lleva).
- **Cómo:** `LibraryView.set_actions(control)`, `_toggle_actions` y `_refresh_actions` en `library_view.py`; el orden
  de `top` cambia con el ancho (lista nueva, no en el sitio). `laselecta.py` le pasa su fila de botones.
- **Hecho cuando:** el usuario lo ve en el móvil con un APK de la rama, y en PC sigue igual.
- **Hecha el 2026-12-14:** pruebas en `test_laselecta_analysis` (pliegue, orden y vuelta al ancho de PC; botón oculto
  sin `librosa`). **Probada por el usuario en el móvil y en PC y fusionada** (PR #103).

## 2. `fix(player): «repetir uno» se quedaba parado`

- **Qué:** en el móvil, con «repetir uno» el tema acababa y la reproducción se bloqueaba. Causa probable (leída en el
  código de `flet_audio` y audioplayers, sin reproducir): con el modo por defecto del audio (`RELEASE`), Android suelta
  el archivo al acabar, y el `seek(0)` + `resume()` de repetir el mismo tema no vuelve a sonar.
- **Cómo:** `Player._release_mode()`: `LOOP` con «repetir uno» (el bucle lo hace el propio audio, también con la app
  en segundo plano) y `STOP` en los demás modos (conserva el archivo al acabar). Se aplica al crear el audio, en cada
  tema y al cambiar de modo (`cycle_repeat`).
- **Hecho cuando:** el usuario ve en el móvil que «repetir uno» repite el tema, también con la pantalla bloqueada, y
  que en PC los tres modos siguen funcionando.
- **Hecha el 2026-12-14:** tres pruebas nuevas en `test_player`. **Probada por el usuario en el móvil y en el `.exe`
  y fusionada** (PR #103, con la 1). La causa sigue sin reproducir aparte: se sabe que el arreglo funciona.

## 3. Reproductor nativo en Android (segundo plano y notificación)

- **Qué:** dos peticiones con la misma raíz: con la app en segundo plano la música sigue pero **no pasa al siguiente
  tema**, y el usuario quiere el reproductor en la **zona de notificaciones**, como Spotify o YouTube.
- **Decisión:** [ADR 0024](../adr/0024-reproductor-nativo-en-android.md): extensión propia `artistos_audio` (just_audio
  y just_audio_background) y la plantilla de arranque de Flet 0.25.0 con un parche.
- **Spike hecho el 2026-12-14 y probado por el usuario en su móvil el 2026-12-15:** «todo funciona increíble» (sale la
  notificación, pasa de tema con la pantalla bloqueada, botones y repetición). Rama `spike/audio-nativo`, que **no se
  fusiona**: tiene una pantalla de prueba en Ajustes.
- Lo que queda, en este orden, un PR cada una:

### 3a. `build(android): extensión artistos_audio y plantilla parcheada en main`

- **Qué:** traer del spike `flutter_ext/artistos_audio`, `packaging/flet-build-template-0.25.0.patch`,
  `.github/scripts/prepare_build_template.sh`, los permisos y la dependencia de `pyproject.toml` (en tablas normales:
  las tablas en línea rompen el `pubspec.yaml`, visto en el spike) y el paso de `release.yml`. Sin pantalla de prueba y
  sin usarlo aún. Un trabajo nuevo en el CI con Flutter 3.24.5 que pase `dart analyze` a la extensión.
- **Hecho cuando:** el CI y el build del APK y de Windows están en verde, y el APK lleva el servicio (se comprueba en
  su manifiesto).
- **Hecha el 2026-12-15** (PR #108): el build la incluye; la usa la 3b.

### 3b. `feat(player): el reproductor usa el audio nativo en Android`

- **Qué:** `modules/player.py` elige el audio: `NativeAudio` en Android, `ft.Audio` en el resto. Con el nativo, la cola
  entera se manda al empezar a reproducir; `next`, `prev`, la repetición y el salto de temas que faltan los hace el lado
  nativo, y los avisos (tema, estado, posición, duración) actualizan la barra. La API pública no cambia.
- **Hecho cuando:** pruebas con `fake_flet` de los dos caminos, y el usuario lo ve en el móvil: notificación, paso de
  tema con la pantalla bloqueada y la barra al día al volver a la app. En PC, todo igual.
- **Estado (2026-12-16):** implementada. `modules/native_audio.py` (el control de Python; `install` lo pone en el
  overlay al arrancar, solo en Android) y `Player` con `_start_native` y `_on_native_event`. La extensión gana el
  método `stop`, que quita la notificación. Pruebas: 11 nuevas en `test_player` (`NativeAudioTests`) y la suite
  `test_native_audio`. **Probada por el usuario en el móvil y en PC el 2026-12-21** con el APK y el `.exe` del borrador de prueba de su PR (#109): «todo funciona correctamente».

### 3c. `feat(player): detalles de la notificación`

- **Qué:** lo que salga al usar 3b (carátula si el archivo la trae, texto del artista, qué pasa al cerrar la app).
- **Hecho cuando:** lo decide el usuario al probar 3b.
- **Carátula hecha el 2026-12-27 (falta que la pruebe el usuario):** el usuario dijo «sigue» sin detallar, y se
  empezó por la carátula. `modules/cover_art.py` copia la imagen que trae el audio (ID3, MP4, FLAC u Ogg; prefiere la
  portada) a `cache/covers` de la app, con un nombre sacado de la ruta, el tamaño y la fecha del audio. **No toca el
  audio.** El reproductor manda la cola con esas rutas (`art` → `artUri` de `MediaItem`); la del primer tema se
  extrae antes y las demás en un hilo, que se para si llega otra cola. La notificación carga la imagen al empezar
  cada tema: si aún no está o el tema no tiene carátula, sale sin imagen. La caché guarda las 300 últimas.
  El artista ya salía si el tema lo tiene. Queda sin decidir qué pasa al cerrar la app.
  **Sin comprobar:** en el APK real; solo `dart analyze` y pruebas con archivos fabricados (MP3 y FLAC).

## 4. `feat: pantalla de carga en el primer arranque`

- **Qué:** la primera vez que se abre (tras descomprimir o actualizar), la app tarda un rato con la pantalla vacía y
  parece que no funciona. Visto por el usuario en el **`.exe` de Windows**, no en el móvil (2026-12-14); va aquí porque
  salió en esta ronda, y la medida sirve para los dos. Está ligado al fallo de `python312.dll` del primer arranque,
  que se trata aparte.
- **Lo que se sabe:** antes de Python, la plantilla de arranque de Flet 0.25 descomprime la app (`extractAssetZip`) y
  enseña mientras tanto una pantalla vacía (`BlankScreen`) que no se puede configurar desde `pyproject.toml`. Después,
  Python importa todos los módulos antes de llamar a `main`.
- **Paso 1, medir (hecho el 2026-12-14):** `modules/startup_timing.py` anota la edad del proceso al empezar Python, al
  entrar en `main` y al enseñar el Hub. Lo escribe en el registro (`Arranque: …`) y en Ajustes, en «Dónde están tus
  datos» («Este arranque: …»). Falta que el usuario lo mire en el `.exe` en el primer arranque y en el segundo.
- **Paso 2, según lo medido:** si pesa lo de después de Python, un «Cargando…» propio antes de importar los módulos;
  si pesa lo de antes, una plantilla de arranque propia (`--template`) con logo y texto. El usuario eligió las dos
  (2026-12-14): primero la barata y la plantilla si la medida del `.exe` muestra que pesa la descompresión.
- **Paso 2a, «Cargando…» (hecho el 2026-12-14):** `main.py` solo importa arriba lo ligero (datos, tema, reproductor,
  avisos, permisos). `main` deja el overlay completo, enseña logo, rueda y «Cargando…» con los colores del modo
  (`show_loading`) y después importa las pantallas (`load_views`); las rutas las cargan si hace falta. Desde aquí el
  tramo «módulos» de «Este arranque» ya no incluye las pantallas: caen en «hasta el Hub». Prueba: `test_main_loading`
  (orden con `fake_flet`, en el CI); además se ejecutó `main` con la `ft.Page` real de Flet 0.25 y una conexión
  simulada, sin errores. **Visto por el usuario en el `.exe` el 2026-12-21:** sale, pero casi al final.
- **Lo medido en el `.exe` (2026-12-21):** primer arranque, antes de Python 35,5 s · módulos 5,2 s · hasta el Hub
  1,0 s · total 41,8 s; segundo arranque, 1,3 s en total. Lo que pesa es la descompresión de Flet.
- **Paso 2b, pantalla de arranque en la plantilla (hecho el 2026-12-21):** el mismo parche de la tarea 3a
  (`packaging/flet-build-template-0.25.0.patch`) sustituye `BlankScreen` por `BootScreen`: icono, rueda y «Preparando
  ArtistOS… / La primera vez tarda un poco más» (es/en/fr según el sistema) sobre el fondo de la marca. El build de
  Windows usa también `--template`; el script clona y aplica en LF para el runner de Windows. **Probado por el usuario
  en el `.exe` el 2026-12-21** («funciona perfecto»). Sin comprobar en el APK real.

## 5. `fix(sync): la copia de audios se corta con la pantalla apagada`

- **Qué:** al sincronizar los archivos de audio entre el PC y el móvil, si la pantalla del móvil se apaga, la
  transferencia se corta y da error (visto por el usuario, 2026-12-14).
- **Causa probable, sin comprobar:** con la pantalla apagada Android duerme la red y congela las apps sin servicio en
  primer plano. El servicio del reproductor nativo (tarea 3) solo vive mientras suena la música.
- **Propuesta:** lo más barato es que la pantalla no se apague mientras se copian archivos (el `wakelock_plus` que ya
  trae Flet); si no basta o no se puede usar desde Flet 0.25, un método en `artistos_audio` que mantenga despierto el
  proceso (WakeLock y WifiLock) durante la copia. Primero comprobar la causa con el registro del móvil.
- **Hecho cuando:** el usuario sincroniza beats con la pantalla apagada sin que se corte.
- **Hecho el 2026-12-22; el usuario lo probó con el APK `prueba-ffde29a` el 2026-12-23 («todo correcto») y se fusionó (PR #111):** se fue por lo barato, sin leer antes el registro del móvil.
  `artistos_audio` trae `wakelock_plus` 1.2.8 y un método `keep_awake`; `native_audio.keep_awake(page, on)` no hace
  nada fuera de Android. `sync_ui.build_sync_view` lo enciende al abrir la pantalla y `cleanup` lo apaga al salir, así
  que vale para los dos lados: el que copia y el que espera recibiendo. **Límite:** si el usuario apaga la pantalla con
  el botón, la red se puede cortar igual; para eso haría falta el WakeLock y WifiLock nativos de la propuesta.
  **Sin constancia** de que se probara apagando la pantalla con el botón.

## 6. `feat(laselecta): los beats sincronizados se ven en la Biblioteca del móvil`

- **Qué:** el usuario preguntó dónde quedan los beats al sincronizar y quiere encontrarlos desde la Biblioteca
  (2026-12-27). En Android, «Copiar beats» los deja en `ds.MUSIC_DIR` (`<almacenamiento de la app>/Proyectos/<álbum>/
  <tema>/`), una carpeta privada que no se ve desde el explorador de archivos y que la Biblioteca no escaneaba.
- **Hecho el 2026-12-27 (falta que lo pruebe el usuario):** `laselecta.add_synced_beats_folder(cfg)` añade
  `ds.MUSIC_DIR` como carpeta de la Biblioteca la primera vez que se abre LaSelecta en Android, y lo apunta en la clave
  local `laselecta.synced_beats_folder`: si el usuario la quita, no vuelve. En el PC no cambia nada.
  **Límite:** el escaneo de Android sigue pidiendo el permiso de audio aunque esta carpeta sea de la app.
- **Hecho cuando:** el usuario ve en la Biblioteca del móvil los beats que acaba de sincronizar.
