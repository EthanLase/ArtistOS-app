# ArtistOS

[![CI](https://github.com/EthanLase/ArtistOS-app/actions/workflows/ci.yml/badge.svg)](https://github.com/EthanLase/ArtistOS-app/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)
[![Flet](https://img.shields.io/badge/Flet-0.25.0-02569B.svg)](https://flet.dev)
[![Python](https://img.shields.io/badge/Python-3.15-3776AB.svg)](pyproject.toml)

**Suite de gestión y producción para un artista musical**, hecha con [Flet](https://flet.dev) y Python.
Un único código que corre en **escritorio (Windows)** y empaquetado como **APK de Android**.

> **English summary.** ArtistOS is a personal management and production suite for a hip-hop artist
> (lyrics, beat library, gigs, finances and contacts), built with Flet and Python from a single codebase
> that ships as a Windows desktop app and an Android APK. It is also a DevOps portfolio project:
> everything is built, tested and released from GitHub Actions (lint, tests on Ubuntu and Windows,
> hash-pinned lockfiles, tag-driven releases with a generated changelog, APK and Windows builds).

## Módulos

| Módulo | Para qué |
|---|---|
| **ControlRoom** | Creación musical con dos pestañas: **Producer** (álbumes → carpetas → temas, ficha del proyecto con estado, fecha objetivo, notas y equipo) y **LyriCraft** (editor de letras, beat, última mezcla del tema, metrónomo con sonido, abrir el DAW y modo «Solo letra» para escribir con el teclado abierto). |
| **LaSelecta** | Biblioteca de beats, análisis de BPM y tonalidad, descargas de YouTube y SoundCloud, tracklists exportables a M3U8, CSV y Serato (los archivos movidos se buscan por su nombre, todos a la vez o de uno en uno, y se confirman antes de guardar) y copia comprobada a un USB, que en Windows puede dejar allí las listas para Serato y en M3U8. Un enlace de Spotify no se descarga: se buscan versiones en YouTube y eliges tú (ver [Limitaciones](#limitaciones-conocidas)). |
| **StagePass** | Bolos próximos y pasados, con caché, gastos y equipo. |
| **Balance** | Finanzas vinculadas a los bolos: solo suman los confirmados, y lo pendiente va aparte. |
| **Roster** | CRM de contactos; los contactos se pueden vincular a bolos y a proyectos. |

Un **reproductor global** sigue sonando al cambiar de módulo (volumen, silencio y repetición de cola o de un tema). La app tiene tres modos de tema con colores y tipografía propios (Oscuro, grafito y cian; Clásico, claro con violeta; y Vintage, crema y ciruela), y las pantallas de cada módulo se tiñen con su color ([identidad visual](docs/branding/)).

| PC | Móvil |
|---|---|
| ![Inicio en PC, con la barra lateral, los módulos, los proyectos y los próximos bolos](docs/img/inicio-pc.png) | ![Biblioteca de LaSelecta en el móvil, con la barra inferior](docs/img/laselecta-movil.png) |

<sub>Capturas de la versión web de Flet con datos inventados.</sub>

## Arquitectura

```mermaid
flowchart TD
    main["main.py<br/>enrutador: un módulo cada vez"] --> hub["Inicio (hub)"]
    main --> modules["Módulos<br/>ControlRoom · LaSelecta · StagePass · Balance · Roster"]
    main --> shell["shell<br/>barra lateral (PC) o inferior (móvil)"]
    main --> player["Player global<br/>un ft.Audio por reproducción"]
    modules --> ui["ui_helpers · theme_manager"]
    modules --> store["data_store<br/>única capa de datos"]
    hub --> store
    player --> store
    store --> json[("artist_os_data.json<br/>schema_version + migraciones")]
    main -. "errores" .-> log["applog<br/>logs/artistos.log rotativo"]
    modules -. "errores" .-> log
    store -. "errores" .-> log
```

Reglas que sostienen el diseño:

- **Un solo punto de acceso a los datos.** Ningún módulo abre el JSON por su cuenta: todos usan `data_store.get_data()` y `save_data()`. La escritura es atómica, las rutas de archivos se guardan relativas y el JSON lleva `schema_version` con migraciones y copia de seguridad previa.
- **Los módulos no se llaman entre sí.** Las pestañas de ControlRoom se comunican solo a través de un estado compartido (`ControlRoomState`).
- **Se pueden probar sin abrir una ventana.** `modules/fake_flet.py` simula Flet y las suites no leen ni escriben los datos reales.
- **Los errores no se tragan.** `applog` anota cada excepción capturada con su traza, en `logs/artistos.log` (rota a 512 KB).

Las decisiones de diseño están en [docs/adr](docs/adr/) y el diseño de ControlRoom en [docs/modulos/controlroom.md](docs/modulos/controlroom.md). El rediseño de LaSelecta, programado solo en parte (traducción y copia a USB), está en [docs/modulos/laselecta.md](docs/modulos/laselecta.md).

## Empezar

Requiere Python 3.15 (el que usa el CI) en Windows. Desde la raíz del proyecto:

```bash
python -m venv venv
```
```bash
venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
```
```bash
venv\Scripts\python.exe main.py
```

`requirements.txt` trae lo mínimo (Flet y `mutagen`). `requirements-desktop.txt` añade `yt-dlp`, `numpy` y `librosa` para las descargas y el análisis de LaSelecta, que en Android no están.

Para instalar **exactamente** lo que prueba el CI, con versiones y hashes fijados:

```bash
venv\Scripts\python.exe -m pip install --require-hashes -r requirements-desktop.lock.txt
```

### Pruebas

Cada suite se ejecuta en su propio proceso, porque algunas sustituyen módulos en `sys.modules`:

```bash
venv\Scripts\python.exe -m unittest modules.test_player
```

Las demás son `test_laselecta_analysis`, `test_applog`, `test_controlroom`, `test_metronome`, `test_roster`, `test_hub`, `test_data_store`, `test_spotify_match`, `test_sync_merge`, `test_sync_net`, `test_sync_session`, `test_sync_ui`, `test_sync_files`, `test_sync_beats`, `test_settings`, `test_i18n`, `test_tracklists`, `test_serato`, `test_gig_lists`, `test_relocate`, `test_usb_copy`, `test_gig_sync`, `test_downloads`, `test_media_access`, `test_catalog`, `test_fingerprint`, `test_library_scan`, `test_legacy_import`, `test_library_list`, `test_tag_writer`, `test_beat_use`, `test_library_samples` y `test_m3u_import`. Solo necesitan la librería estándar (las pruebas que leen etiquetas reales con mutagen se saltan si no está instalado).

`test_live_lists` es aparte: **necesita el Flet real** (con las dependencias instaladas), porque comprueba qué pasa cuando varios hilos repintan una lista, y eso el Flet simulado no lo reproduce. También comprueba que el botón de exportar a Serato esté bien conectado.

## Ingeniería: CI y releases

Todo cambio entra por **rama y pull request**; `main` no recibe commits directos.

| Qué | Cómo |
|---|---|
| **CI** ([ci.yml](.github/workflows/ci.yml)) | En cada push a `main` y en cada PR: `ruff check`, comprobación de versión y changelog, las 33 suites en Ubuntu y Windows, y una **instalación desde cero** desde el lockfile (`pip check`, importación de todos los módulos y pruebas de las listas en pantalla, con el Flet real). |
| **Dependencias** | `requirements*.lock.txt` fijan versión y hash de cada paquete, generados con `uv pip compile --universal`. No se editan a mano. |
| **Versión** | Un único sitio: `project.version` en [pyproject.toml](pyproject.toml). El CI falla si no es `X.Y.Z` o si [CHANGELOG.md](CHANGELOG.md) no tiene su sección. |
| **Changelog** | Generado con [git-cliff](https://git-cliff.org) a partir de commits convencionales (`feat(...)`, `fix(...)`). |
| **Release** ([release.yml](.github/workflows/release.yml)) | Al subir un tag `vX.Y.Z`: comprueba que coincide con `pyproject.toml` y que está en `main`, publica la Release con las notas y construye el instalador `ArtistOS-vX.Y.Z-windows-setup.exe` (Inno Setup) y `ArtistOS-vX.Y.Z.apk` con `flet build`. También se puede lanzar a mano para obtener el APK y la app de Windows de prueba sin publicar nada: los sube a una Release en borrador, que se borra después de probar. No usa artefactos de Actions, que tienen cuota de almacenamiento. |
| **Datos privados** | `artist_os_data.json` y `logs/` están fuera de git y de los paquetes (`artist_os_data.example.json` es la plantilla con datos ficticios). |

El APK va firmado con una clave fija guardada en los secretos del repositorio, y el workflow comprueba la firma antes de publicarlo ([ADR 0028](docs/adr/0028-clave-fija-para-firmar-el-apk.md)). El instalador de Windows no está firmado.

## Limitaciones conocidas

- **Spotify:** su audio lleva DRM y `yt-dlp` no lo soporta, así que la app **no lo descarga ni intenta saltarse el cifrado**. En su lugar lee la ficha pública de la canción (título, artista, duración), busca versiones en YouTube, las puntúa por duración, canal y título, y te deja elegir. Solo recomienda una si coincide en duración y título.
- **Android:** las descargas y el análisis de BPM no funcionan (el APK no lleva `yt-dlp`, `ffmpeg` ni `librosa`); el resto de la app sí.
- **Windows:** `yt-dlp` suele necesitar `ffmpeg`, que no va incluido; sin él se guarda en el formato original.
- **Windows, primer arranque:** el `.exe` no está firmado. Con el `.zip` de la 0.10.0 y anteriores, la app falló varias veces al abrirla recién extraída («no se encontró python312.dll») y se abrió al reintentar. La causa no está confirmada; después de la 0.10.0 solo se reparte el instalador ([ADR 0023](docs/adr/0023-instalador-de-windows-con-inno-setup.md) y [0025](docs/adr/0025-dejar-de-publicar-el-zip-de-windows.md)). Reintentarlo no requiere desactivar ninguna protección.
- **Sincronización PC ↔ móvil:** funciona por la wifi, sin servidor ni cuentas, y **sin cifrar**: solo para una red de casa. En Windows la wifi debe estar como red «Privada»; en «Pública» el cortafuegos bloquea la conexión sin avisar. Los beats y las mezclas de los temas se copian aparte, a petición, en los dos sentidos; si el móvil se bloquea a mitad de una copia, se avisa de qué tema falta y se repite.
- **Serato:** una lista creada por ArtistOS se ha abierto en Serato DJ Lite, y las que deja Gig Sync en un USB las ha reconocido Serato también en otro ordenador. Sin probar con un disco que nunca haya usado Serato; con canciones de varios discos, conviene comprobar el orden. El M3U8 no se ha probado en ningún programa.
- La app aún no se ha probado en macOS ni Linux.

## Estructura

```
main.py                 enrutador y arranque
modules/                un archivo por módulo, más data_store, player, applog y helpers
modules/test_*.py       pruebas (junto al código, con fake_flet.py)
assets/                 icono, pantalla de arranque y tipografías
docs/adr/               registros de decisiones de arquitectura
docs/modulos/           diseño y backlog de cada módulo
docs/branding/          identidad visual: colores, tipografías, logo y generador del icono
.github/workflows/      CI y releases
.github/scripts/        comprobaciones del CI (versión, importaciones)
```

## Licencia

El código es [MIT](LICENSE). Las tipografías de `assets/fonts/` no: se distribuyen con la SIL Open Font License, y el texto de cada una está en [assets/fonts/licenses](assets/fonts/licenses/).
