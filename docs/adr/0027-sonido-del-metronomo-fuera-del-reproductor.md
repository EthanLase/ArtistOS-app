# 0027. El sonido del metrónomo va fuera del reproductor

- **Estado:** aceptada al fusionar su PR
- **Fecha:** 2026-12-24
- **Código relacionado:** `modules/metronome_sound.py`, `modules/lyricraft.py` (`MetronomeController`),
  `flutter_ext/artistos_audio`

## Contexto

El metrónomo de LyriCraft solo encendía una luz. El autor quiere oírlo, y tiene sentido oírlo con el beat o la mezcla
sonando. Hay tres límites: en Windows, crear y quitar `ft.Audio` cerraba la app, por eso hay uno por sesión y es del
reproductor; en Android, `just_audio_background` admite un solo reproductor (ADR 0024); y un hilo de Python que lance
cada clic se retrasa, y en un metrónomo se oye.

## Decisión

- **Un WAV con los clics ya colocados** para ese tempo, de unos 2 minutos y un número entero de pulsos, en bucle. El
  ritmo lo marca el audio. Se genera con la librería estándar y se borra al parar.
- **Windows:** `winsound`, de la librería estándar, que suena aparte del reproductor.
- **Android:** `audioplayers` dentro de `artistos_audio`, en la versión que ya trae `flet_audio`, y **sin pedir el foco
  de audio**: pedirlo pausaría el beat.
- Suena por defecto; un botón deja solo la luz y se recuerda en la sesión. Todos los clics son iguales.

## Alternativas descartadas

- **Un segundo `ft.Audio`:** en Android pide el foco y corta el beat, y en Windows vuelve a la zona que dio cierres.
- **Un clic por pulso desde Python:** el ritmo se tambalea.
- **Mezclar el clic con el beat en un archivo:** obliga a decodificar el beat y a recalcular al cambiar de tempo.

## Consecuencias

- El volumen del clic no depende del deslizador del reproductor: se ajusta con el del sistema.
- El metrónomo no se alinea con el beat: empieza cuando se pulsa.
- La luz y el sonido pueden ir algo desfasados, y cada 2 minutos puede notarse la costura del bucle.
- Android necesita un APK nuevo. En Linux y macOS no suena; queda la luz.
