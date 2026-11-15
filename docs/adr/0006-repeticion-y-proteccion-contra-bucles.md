# 0006. Repetición de cola o de un tema, y protección contra bucles

- **Estado:** aceptada
- **Fecha:** 2026-11-12
- **Código relacionado:** `modules/player.py` (`_on_completed`, `_start`, `_wrap`), `modules/test_player.py`

## Contexto

El reproductor necesita tres modos: sin repetición, repetir la cola y repetir un tema, con un único botón que los
recorre. Un archivo roto «termina» al instante, y en modo repetición eso puede encadenar arranques sin fin.

## Decisión

- **Repetir un tema es crear un `ft.Audio` nuevo** con `_start(track)`.
- **Solo el avance automático respeta la repetición.** `next()` y `prev()` manuales se comportan igual en los tres
  modos, como antes de existir la repetición. `next(auto=True)` delega en `_on_completed`.
- **Anti-bucle:** al llegar al final de la cola se hace una única pasada de vuelta al principio (`_wrap`), y un guard
  para el reproductor si los temas terminan en menos de 1 s más de `len(queue) + 1` veces seguidas en modo repetición.
- `_on_state` ignora los eventos de un audio ya sustituido (`e.control is not self.ctl`); es lo que evita que un audio
  viejo dispare avances.

## Alternativas descartadas

- **`ReleaseMode.LOOP` de Flet:** no es fiable entre plataformas y se salta `add_listener`, por lo que los listeners
  (por ejemplo, los iconos de reproducción de LaSelecta) no se enterarían de cada repetición.
- **Que los botones manuales también respeten la repetición:** cambia un comportamiento que el usuario ya conoce, sin
  que lo haya pedido.

## Consecuencias

- Cada repetición de un tema crea un audio nuevo; es un coste pequeño a cambio de un comportamiento idéntico en
  escritorio y Android.
- El guard puede parar el reproductor con una cola válida de temas muy cortos (menos de 1 s) en modo repetición. Se
  acepta: protege contra un bucle sin fin, que es peor.
- Las pruebas usan `fake_flet`: el comportamiento real de `ft.Audio` (por ejemplo, que llegue el evento `"completed"`)
  depende de Flet y de la plataforma, y no lo cubren.
