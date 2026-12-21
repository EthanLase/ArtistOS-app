# 0024. Reproductor nativo en Android con una extensión propia y una plantilla de arranque parcheada

- **Estado:** aceptada
- **Fecha:** 2026-12-15
- **Tareas:** tarea 3 de [docs/modulos/movil-backlog.md](../modulos/movil-backlog.md)

## Contexto

En el APK, con la app en segundo plano, la música sigue pero no pasa al siguiente tema hasta volver a la app, y el
usuario quiere el reproductor en la zona de notificaciones, como Spotify o YouTube (2026-12-14).

La causa del primer problema está en `flet_audio` (Flet 0.25): el `src` nuevo se aplica en el `build()` del control, y
Flutter no dibuja con la app en segundo plano. El aviso «completed» llega a Python, pero el tema nuevo se queda esperando.
Flet 0.25 no tiene ningún control que ponga la notificación.

Para la notificación, `audio_service` necesita un servicio en el `AndroidManifest.xml` y que la Activity principal sea
`AudioServiceActivity`. La plantilla de arranque de Flet 0.25 (`flet-build-template`) no deja cambiar ninguna de las dos
cosas desde `pyproject.toml`: solo permisos, `uses-feature` y `meta-data`.

## Decisión

- **Una extensión propia de Flet**, `flutter_ext/artistos_audio`, con `just_audio` y `just_audio_background`. La cola
  entera pasa al lado nativo y todo va por métodos (`subscribeMethods`), que no dependen de `build()`. Versiones de la
  época de Flutter 3.24.5 (la del build): `just_audio` 0.9.42, `just_audio_background` 0.0.1-beta.13, `audio_service`
  0.18.15 y `audio_session` 0.1.21.
- **La plantilla de arranque de Flet 0.25.0 con un parche**, no una copia: `packaging/flet-build-template-0.25.0.patch`
  y `.github/scripts/prepare_build_template.sh`, que la clona por su tag, aplica el parche y la deja fuera del proyecto
  para `flet build apk --template`. El parche cambia solo `MainActivity.kt` y el manifiesto.
- **Solo en Android.** El `.exe` sigue con `ft.Audio`: allí no hay problema de segundo plano, y el audio de Windows ya
  dio cierres que costó arreglar (un solo `ft.Audio` por sesión, ver CLAUDE.md).
- La API pública de `modules/player.py` no cambia: el reproductor elige por dentro qué audio usa.

## Alternativas descartadas

- **Seguir con `ft.Audio` y cambiar de tema desde Python:** es justo lo que no funciona en segundo plano.
- **Una copia completa de la plantilla en el repo:** cientos de archivos que no son nuestros y que habría que
  comparar a mano al actualizar Flet. Con el parche, el cambio se lee en un solo archivo y falla en voz alta si la
  plantilla cambia por debajo.
- **`audio_service` a pelo, sin `just_audio_background`:** más código propio (el manejador de la cola y de los botones
  de la notificación) para lo mismo.
- **Actualizar Flet a una versión que traiga algo parecido:** cambia todo lo demás de la app (ADR y pruebas hechas
  sobre la 0.25) para resolver una sola cosa.

## Consecuencias

- **El mismo parche sirve al `.exe` (tarea 4 del backlog del móvil, 2026-12-21):** sustituye la pantalla vacía del arranque (`BlankScreen`) por logo y aviso, y el build de Windows también usa `--template`. Un solo parche para las dos plataformas, no dos.

- **Probado por el usuario en su móvil el 2026-12-15** con el APK del spike (rama `spike/audio-nativo`, que no se
  fusiona): la notificación sale con título y botones, pasa de tema con la pantalla bloqueada, y los botones de la
  notificación y la repetición funcionan.
- El APK lleva unos 1,5 MB más.
- Al actualizar Flet hay que rehacer el parche y revisar las versiones de los paquetes. `prepare_build_template.sh`
  falla si el parche ya no aplica.
- La extensión se incluye también en el build de Windows (las dependencias de Flutter son para todos), pero allí no se
  inicia: `ensureInitialized` solo arranca `just_audio_background` en Android e iOS.
- El servicio en primer plano solo vive mientras suena la música: no sirve, por sí solo, para que la sincronización
  siga con la pantalla apagada (tarea 5 del backlog).
