# CI, builds y releases: detalle

> Movido sin cambios desde la sección 3 de CLAUDE.md el 2026-12-04.

Entorno: Windows, `venv/` en la raíz con Python 3.15 y Flet 0.25.0. Comandos desde la raíz del proyecto.

```bash
# Dependencias base (flet==0.25.0, mutagen)
venv\Scripts\python.exe -m pip install -r requirements.txt
# Extras de escritorio para LaSelecta (flet-desktop, yt-dlp, numpy, librosa); incluye las base
venv\Scripts\python.exe -m pip install -r requirements-desktop.txt

# Ejecutar en escritorio
venv\Scripts\python.exe main.py

# Pruebas (cada suite en su propio proceso: la segunda sustituye módulos en sys.modules)
venv\Scripts\python.exe -m unittest modules.test_player
venv\Scripts\python.exe -m unittest modules.test_laselecta_analysis
venv\Scripts\python.exe -m unittest modules.test_applog
venv\Scripts\python.exe -m unittest modules.test_controlroom
venv\Scripts\python.exe -m unittest modules.test_roster
venv\Scripts\python.exe -m unittest modules.test_hub
venv\Scripts\python.exe -m unittest modules.test_data_store
venv\Scripts\python.exe -m unittest modules.test_spotify_match
venv\Scripts\python.exe -m unittest modules.test_sync_merge
venv\Scripts\python.exe -m unittest modules.test_sync_net
venv\Scripts\python.exe -m unittest modules.test_sync_session
venv\Scripts\python.exe -m unittest modules.test_sync_ui
venv\Scripts\python.exe -m unittest modules.test_sync_files
venv\Scripts\python.exe -m unittest modules.test_sync_beats
venv\Scripts\python.exe -m unittest modules.test_settings
venv\Scripts\python.exe -m unittest modules.test_i18n
venv\Scripts\python.exe -m unittest modules.test_tracklists
venv\Scripts\python.exe -m unittest modules.test_serato
venv\Scripts\python.exe -m unittest modules.test_gig_lists
venv\Scripts\python.exe -m unittest modules.test_relocate
venv\Scripts\python.exe -m unittest modules.test_usb_copy
venv\Scripts\python.exe -m unittest modules.test_gig_sync
venv\Scripts\python.exe -m unittest modules.test_downloads
venv\Scripts\python.exe -m unittest modules.test_media_access
venv\Scripts\python.exe -m unittest modules.test_catalog
venv\Scripts\python.exe -m unittest modules.test_fingerprint
venv\Scripts\python.exe -m unittest modules.test_library_scan
venv\Scripts\python.exe -m unittest modules.test_legacy_import
venv\Scripts\python.exe -m unittest modules.test_library_list
venv\Scripts\python.exe -m unittest modules.test_tag_writer
venv\Scripts\python.exe -m unittest modules.test_beat_use
venv\Scripts\python.exe -m unittest modules.test_library_samples
venv\Scripts\python.exe -m unittest modules.test_m3u_import
# Con el Flet real (necesita las dependencias instaladas):
venv\Scripts\python.exe -m unittest modules.test_live_lists
```

- **Lockfiles (desde 2026-11-12):** `requirements.lock.txt` y `requirements-desktop.lock.txt` fijan versión exacta y hash de todo (11 y 37 paquetes), para Python 3.15 y cualquier sistema. **No se editan a mano.** Los `requirements*.txt` siguen siendo la lista que se mantiene a mano; `requirements.txt` no se toca de formato porque es lo que leería `flet build`.
  - Instalar exactamente lo fijado: `python -m pip install --require-hashes -r requirements-desktop.lock.txt`.
  - Regenerar tras cambiar un `requirements*.txt` (necesita `uv`, que no está en el `venv`: `pip install uv` en un entorno aparte): `uv pip compile requirements-desktop.txt --universal --python-version 3.15 --generate-hashes -o requirements-desktop.lock.txt`, y lo mismo con `requirements.txt` → `requirements.lock.txt`. Añadir `--upgrade` para subir versiones.
  - **`modules/test_live_lists.py` (2026-11-29) es la única suite con el Flet real:** construye LaSelecta sobre una `ft.Page` con conexión simulada y fuerza el cruce entre hilos en sus listas. Corre en el CI dentro de «Instalación desde cero», porque las demás no instalan nada y `fake_flet` no reproduce ese fallo. **Una lista nueva de LaSelecta que se repinte desde hilos debe tener ahí su prueba.**
  - El CI tiene un trabajo «Instalación desde cero» (Ubuntu y Windows): instala el lockfile de escritorio, ejecuta `pip check` y `.github/scripts/smoke_imports.py`, que importa `main` y todos los módulos **con el Flet 0.25.0 real**. Comprobado en local en Windows; solo importa, no construye vistas ni abre ventana.
  - **`venv` del usuario:** el 2026-11-29 tenía `flet` 0.25.0, `mutagen` 1.48.1 y `librosa` 1.0.1; el resto no se ha comparado con el lockfile. Sincronizarlo es decisión del usuario.
  - `spotdl` se quitó de los requirements el 2026-11-12 (decisión del usuario): ningún módulo lo importaba y arrastraba unos 40 paquetes. Las descargas de las tres plataformas pasan por `yt_dlp`; **no se ha comprobado** si los enlaces de Spotify funcionan realmente así.
- Las pruebas viven en `modules/` (no hay carpeta `tests/`). `modules/fake_flet.py` simula `flet`; `test_laselecta_analysis.py` además simula `musickeys`, `theme_manager` y `ui_helpers` (las tracklists son las reales desde el 2026-11-28).
- Las pruebas apuntan `FLET_APP_STORAGE_DATA` a una carpeta temporal y anulan la siembra (`ds.BUNDLED_FILE = ds.DATA_FILE`), así que **ni escriben ni leen el `artist_os_data.json` real**. Mantén ese comportamiento. Resultado a 2026-11-12: 26/26 y 9/9.
- **CI (GitHub Actions, `.github/workflows/ci.yml`, desde 2026-11-12):** en cada push a `main` y en cada PR lanza `ruff check .` y las dos suites en Ubuntu y Windows con Python 3.15. Las suites **no instalan nada**: comprobado en un venv vacío que pasan solo con la librería estándar. Para repetir el lint en local: `python -m pip install ruff==0.17.5` y `python -m ruff check .` (ruff no está en el `venv` del proyecto). **Visto pasar en GitHub el 2026-11-12** en los PR #1 y #2 (los tres checks en verde, según confirmó el usuario). **Desde el 2026-11-13 `gh` está instalado y autenticado en esta máquina:** Claude puede leer PR, Actions y Releases con `gh pr view`, `gh run view`, etc., sin depender de que el usuario lo confirme.
  - `ruff.toml` solo activa `E9` y `F` (sintaxis y pyflakes). **No se usa `ruff format`**: reescribiría todos los módulos.
  - `ruff.toml` lleva una lista `per-file-ignores` con la deuda que había al montar el CI (4 imports sin usar y 4 variables sin usar). Una de ellas es un fallo real: en `laselecta.py`, `remove_listener = player.add_listener(refresh_play_icons)` nunca se llama ni se registra en `register_cleanup`, así que cada visita a LaSelecta dejaba un listener más en el reproductor global. Corregido en `522e786` (PR #2) con una prueba; la suite de LaSelecta tiene ahora 9 pruebas.
- **Releases (desde 2026-11-13, opción elegida por el usuario: tag manual + git-cliff; descartado release-please):**
  - `pyproject.toml` solo tiene `[project]` con nombre, versión y descripción. **No añadir `dependencies`**: comprobado en el código de flet-cli 0.25.0 que `flet build` usa `project.dependencies` si existe y solo en su defecto `requirements.txt`; `project.version` lo toma como versión visible de la app.
  - `cliff.toml` configura git-cliff (2.14.2, no está en el `venv`: `pip install git-cliff==2.14.2` en un entorno aparte). `CHANGELOG.md` se genera, no se edita a mano.
  - **Para publicar una versión:** (1) en una rama, subir `version` en `pyproject.toml`; (2) `git-cliff --tag vX.Y.Z -o CHANGELOG.md`; (3) commit `chore(release): vX.Y.Z`, PR y fusionar; (4) en `main` actualizado: `git tag vX.Y.Z` y `git push origin vX.Y.Z`. El tag lo crea y lo sube **el usuario**.
  - `.github/workflows/release.yml` se dispara con el tag: comprueba que coincide con `pyproject.toml` y que está en `main`, genera las notas con git-cliff y crea la Release con `gh`. **Visto funcionar el 2026-11-13** con el tag `v0.2.1` (workflow en verde y Release creada, según confirmó el usuario; Claude lo vio después con `gh`).
  - El trabajo de lint del CI ejecuta `.github/scripts/check_version.py`: falla si la versión no es X.Y.Z o si `CHANGELOG.md` no tiene su sección.
  - `flet build` no está disponible en el `venv`: hace falta el paquete `flet-cli` (0.25.0), además de Flutter y el SDK de Android.
- **Release `v0.6.0` publicada el 2026-11-17** (tag subido por el usuario; ejecución 43982908075): la Release se creó con el `.zip` de Windows (≈148 MB) y el APK (≈67 MB). **El trabajo del APK falló a la primera** con «Could not find com.squareup:javawriter:2.5.0 / org.ow2.asm:asm:9.1» (Gradle no pudo bajar dependencias estándar de Google Maven y Maven Central, a la vez): un fallo pasajero de red del runner, porque los dos builds manuales de APK de unas horas antes, con la misma configuración, habían ido bien. **Se resolvió con `gh run rerun <id> --failed`**, que repite solo el trabajo fallido (y el paso final adjunta el APK a la Release que ya existía). Si vuelve a pasar, reintentar primero; solo si se repite con las mismas dependencias, mirar si Maven tiene una incidencia.
- **Build del APK (desde 2026-11-13, solo en CI; visto pasar ese día en lanzamiento manual, ejecución 43477362785, unos 8 min, APK de ≈66 MB; con tag, visto adjuntar el APK a la Release el 2026-11-14 con `v0.3.0`, ejecución 43588373870):** trabajo `apk` de `.github/workflows/release.yml`. Se lanza al subir un tag (adjunta `ArtistOS-vX.Y.Z.apk` a la Release) o a mano desde Actions → Release → Run workflow (sube el APK y el `.zip` de Windows a una **Release en borrador** `prueba-<sha>-<ejecución>-<intento>`, sin publicar nada). **No publicar ese borrador**; se borra a mano después de probar (`gh release delete <etiqueta> --yes`), nada lo borra solo. **Desde el 2026-11-28 el workflow no guarda artefactos.** **Motivo:** las compilaciones manuales de la 0.7.0 (ejecuciones 46149440573 y 46152248613) compilaron las dos apps y fallaron al guardarlas con «Artifact storage quota has been hit», la segunda con 0 artefactos guardados (antes se habían borrado 22, ≈2,1 GB, con permiso del usuario; las Releases 0.3.0–0.6.0 conservan sus archivos). Según la documentación de GitHub Actions, esa cuota mide lo acumulado en el ciclo de facturación: borrar no descuenta lo ya consumido. **Sin comprobar** si los archivos de una Release cuentan en alguna cuota de facturación (la documentación de Releases solo dice que no hay límite de tamaño total). **Visto el 2026-11-28:** el borrador (ejecución 46159155799: subió el APK y el `.zip` y **no creó ningún tag**) y la publicación por tag de la 0.7.0 (ejecución 46169506690, en verde, con los dos archivos en la Release). El borrador de esa prueba, `prueba-e07dba2-18-1`, se borró ese día con permiso del usuario. Usa Java 17, Flutter 3.24.5, Python 3.12 y `flet build apk`.
- **Plantilla de arranque parcheada y extensión propia (desde la tarea 3a del backlog del móvil, ADR 0024):** antes de `flet build apk`, `.github/scripts/prepare_build_template.sh` clona `flet-build-template` por su tag `0.25.0` en `$RUNNER_TEMP`, le aplica `packaging/flet-build-template-0.25.0.patch` (servicio de `audio_service` en el manifiesto y `MainActivity` como `AudioServiceActivity`) y el build usa `--template` con esa carpeta. La extensión `flutter_ext/artistos_audio` entra por `[tool.flet.flutter.dependencies]` con una ruta relativa a `build/flutter`; **en tablas normales de TOML, nunca en línea**: flet-cli lee con `toml`, que devuelve las tablas en línea como un tipo propio, y `yaml.dump` lo escribe con una etiqueta de Python que rompe el `pubspec.yaml` (`Invalid tag for mapping`, visto en el spike). El trabajo `flutter_ext` de `ci.yml` pasa `dart analyze --fatal-infos` a la extensión y comprueba que el parche aplica. Windows sigue con la plantilla de siempre.
  - Comprobado en el código de flet-cli 0.25.0: exige Flutter ≥ 3.24.0, empaqueta **toda la carpeta del proyecto** salvo `build` y lo listado en `tool.flet.app.exclude`, y deja el resultado en `build/apk/`. Sin almacén de claves el APK va firmado con la clave de depuración (instalable, no publicable en Google Play).
  - **Confirmado por el build en verde:** Flutter 3.24.5 es compatible con la plantilla de Flet 0.25.0 y `flet_audio` (declarado en `tool.flet.flutter.dependencies` porque el reproductor usa `ft.Audio`) se resuelve.
  - **Probado por el usuario en un móvil real el 2026-11-13:** el APK se instala y la app arranca sin semilla de datos. El usuario vio cosas que no funcionan (entre ellas las descargas de LaSelecta, que en Android no tienen `yt-dlp`) y otras que no pudo probar; **la lista detallada no está recogida todavía**.
  - **Probado por el usuario con la 0.4.0 el 2026-11-15 (APK en el móvil y `.exe` en PC):** las dos arrancan y casi todo va fluido. Fallos vistos: (1) en LyriCraft la letra se queda sin sitio con el reproductor o el teclado (arreglado con las herramientas plegables); (2) en el reproductor estrecho la barra de la canción es pequeña y el volumen ocupa la segunda fila: el usuario quiere lo contrario; (3) las descargas de LaSelecta no van en Android (el APK no lleva `yt-dlp` ni hay `ffmpeg`); (4) Spotify no va en PC: `yt-dlp` responde «[DRM] … will NOT be supported»; (5) un cierre forzoso en Android («ArtistOS se cerró forzosamente»), causa sin investigar.
  - **Probado por el usuario con la 0.5.0 en el móvil el 2026-11-15:** «todo ha ido perfecto, funciona bien» (incluye «Solo letra» y el reproductor estrecho; sin detalle por función). El cierre forzoso no se ha vuelto a ver, pero tampoco se dijo expresamente que no ocurriera.
  - **Probado por el usuario el 2026-11-28 con los paquetes de prueba de la 0.7.0** (compilados desde la rama del PR #58, con el mismo código de la app; **los publicados por el tag no consta que se hayan abierto**). El `.exe` falló al primer intento con «no se encontró python312.dll»: la huella del `.zip` coincidía con la de GitHub, los 569 archivos estaban extraídos con su tamaño y la DLL estaba en la carpeta (la pide `serious_python_windows_plugin.dll`); al reintentar se abrió, **causa sin determinar**. Dijo que el resto funciona, incluida la sincronización PC ↔ móvil, **sin detallar** qué pantallas probó ni si instaló el APK de prueba. En el `.exe` tenía casi todos sus datos y **no las tracklists** (son locales de cada instalación). En el móvil, Biblioteca no deja elegir carpeta: el botón está oculto a propósito fuera del escritorio; se añadió esa prueba a la tarea 4 de LaSelecta.
  - **Probado por el usuario el 2026-12-06 con los paquetes publicados de la 0.9.0:** el `.exe` dio varios avisos al abrirlo mientras el `.zip` seguía descomprimiéndose («no se encontró python312.dll», «flutter_windows.dll», `0xc0000022`); con todo extraído, el primer intento volvió a fallar y el segundo arrancó (tarea 9 de la sección 5 de `estado.md`). Desde la 0.9.0 las notas de cada Release llevan ese aviso (`.github/notas-problemas-conocidos.md`). El APK, pendiente de que lo pruebe en el móvil.
  - **Instalador de Windows (2026-12-14, ADR 0023):** tras `flet build windows`, el trabajo compila `packaging/windows/artistos.iss` con Inno Setup 6 (`ISCC.exe` de la imagen `windows-2022`; si faltase, `choco install innosetup`) y sube `ArtistOS-vX.Y.Z-windows-setup.exe` junto al `.zip`. Se instala por usuario, sin administrador. Las opciones de `ISCC.exe` van con `-D`, no con `/D`: el bash de Git convierte `/DAppVersion=…` en una ruta y el compilador sale con código 1 sin decir por qué (primer build del PR 104). **Visto en verde** en el build de prueba del PR 104 (2026-12-14), y **probado por el usuario** en su PC con una VPN activo: arrancó a la primera. Si al abrirlo sale `PathAccessException … flet\app`, hay otra copia de ArtistOS abierta.
  - **En otro ordenador** (dicho el 2026-11-29): por ahora solo vieron ControlRoom (creación de álbumes y todo lo de LyriCraft). **No dijo si hubo fallos ni con qué paquete:** no darlo por «funciona». La exportación a Serato desde Tracklist no se ha probado allí. Sin aclarar si es el «otro ordenador» en el que Serato reconoció las listas de Gig Sync (§2, `gig_lists.py`): no relacionar las dos pruebas sin preguntarle.
  - **Sigue sin verificar:** qué lleva dentro el APK (no se ha abierto); las descargas de LaSelecta en Android (no hay `yt-dlp` ni `ffmpeg`); y qué versión de Python lleva la app en Android (se cree 3.12; el código se prueba en 3.15).
  - **Build de Windows (desde 2026-11-13, trabajo `windows` del mismo workflow; visto pasar en lanzamiento manual, ejecución 43521931470, unos 11 min):** `flet build windows` en `windows-2022`. Con tag adjunta `ArtistOS-vX.Y.Z-windows.zip` a la Release (visto funcionar el 2026-11-14 con `v0.3.0`: `.zip` de ≈148 MB); a mano adjunta el `.zip` a la Release en borrador (la carpeta ocupaba ≈150 MB comprimida y 183 MB en disco, con `artistos.exe`).
    - **`windows-2022` y no `windows-latest`:** con `windows-latest` Flutter 3.24.5 falla con «could not find any instance of Visual Studio» (comprobado en la ejecución 43520668609).
    - **`unzip` antes de Flutter (2026-12-13):** el trabajo de Windows de la `v0.10.0` (ejecución 49148822249) falló dos veces en `subosito/flutter-action` con «unzip: command not found». Ni la acción ni el código habían cambiado: el 2026-12-06 Flutter salió de la caché de Actions, que caduca a los 7 días sin usarse; sin ella la acción descarga el SDK y lo descomprime con `unzip`, que el Git Bash de `windows-2022` no trae. Desde entonces el trabajo instala `unzip` con Chocolatey (`choco install unzip -y --no-progress`) antes de la acción. La Release `v0.10.0` se publicó primero solo con el APK.
    - **Dependencias:** `flet build` solo lee `requirements.txt`, así que el trabajo le añade al vuelo los extras de `requirements-desktop.txt` menos `flet-desktop`. Van **sin fijar versión** (el lockfile es para Python 3.15 y la app lleva 3.12). Comprobado abriendo el paquete: lleva `librosa`, `numpy`, `yt_dlp` y `mutagen`.
    - **Comprobado abriendo el paquete:** las exclusiones de `pyproject.toml` funcionan (no hay `docs`, `CLAUDE.md`, `CHANGELOG.md`, `.github` ni datos reales). **Sí viajan y sobran:** pruebas, `fake_flet.py`, los `.patch`, lockfiles, `ruff.toml`, `cliff.toml`, `.gitignore`, `ArtistOS.code-workspace` y `artist_os_data.example.json`.
    - **Visto funcionar por el usuario el 2026-11-15** (`artistos.exe` de la 0.4.0). **Sin verificar:** dónde guarda los datos ni si el análisis y las descargas funcionan dentro del paquete (`yt-dlp` suele necesitar `ffmpeg`, que no va incluido).
  - Identificador de la app: `io.github.ethanlase.artistos` (`tool.flet.org` + `project.name`). **No cambiarlo** una vez instalada en un móvil.
  - **Construir en CI es la forma segura:** el clon limpio no contiene `venv/` ni `artist_os_data.json`. En un build local, las exclusiones de `pyproject.toml` son la única barrera; no se han probado.
- El código depende de `FLET_APP_STORAGE_DATA` para el almacenamiento escribible en Android.
