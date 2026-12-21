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

## 3. `spike(player): servicio de audio nativo (segundo plano y notificación)`

- **Qué:** dos peticiones con la misma raíz:
  - Con la app en segundo plano, la música sigue pero **no pasa al siguiente tema** hasta volver a la app. Causa
    probable: `flet_audio` aplica un `src` nuevo en el `build()` del control, y Flutter no dibuja con la app en segundo
    plano; el aviso «completed» llega a Python, pero el cambio de tema se queda esperando.
  - Que el reproductor salga en la **zona de notificaciones** como el de Spotify o YouTube (con título y botones).
- **Por qué es grande:** Flet 0.25 no lo trae. Haría falta una extensión propia de Flutter (por ejemplo, sobre
  `audio_service`) metida en el `flet build apk`, con la cola en el lado nativo. Hay que comprobar antes que Flet 0.25
  permite extensiones propias en el build, y cómo encaja con el `ft.Audio` único del reproductor.
- **Hecho cuando:** un APK de prueba desde una rama `spike/` (que no se fusiona) enseña la notificación y pasa de
  tema con la pantalla bloqueada, o queda anotado por qué no se puede. Resultado en un ADR.
- **Estado:** sin empezar.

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
  simulada, sin errores. **Sin comprobar** en el `.exe` ni en el APK reales: que se vea y cuánto antes sale.
- **Paso 2b, plantilla propia (pendiente):** cambiar `BlankScreen` de `lib/main.dart` por logo y texto. Si la tarea 3
  acaba con una copia de `flet-build-template` 0.25.0 en el repo, se hace sobre esa misma copia, no en otra.
