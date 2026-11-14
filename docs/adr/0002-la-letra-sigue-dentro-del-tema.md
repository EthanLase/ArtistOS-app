# 0002. La letra sigue siendo un campo del tema

- **Estado:** aceptada
- **Fecha:** 2026-11-14
- **Diseño relacionado:** [docs/modulos/controlroom.md](../modulos/controlroom.md)

## Contexto

Al separar la estructura (Producer) de la escritura (LyriCraft) se planteó que LyriCraft dejara de crear temas y pasara a
crear «letras» que luego se asociarían a temas. Hoy la letra no existe por sí misma: es el campo `track["lyrics"]`, con su
formato (`font_size`, `text_color`, `alignment`) dentro del mismo tema.

El artista confirma cómo trabaja de verdad: una letra o acaba en un tema o no existe como tal al final del proyecto.

## Decisión

La letra **sigue dentro del tema**. LyriCraft no crea temas: **elige** uno con un selector compacto y edita su letra.
Producer es el único sitio donde se crean temas.

## Alternativas descartadas

- **Letra como entidad propia** (`data["lyrics"]` con `track_id` opcional): permitiría ideas sueltas y varias versiones
  por tema, pero exige una migración de esquema (1→2) que mueva cada `track["lyrics"]` y deja la barra de beat sin
  sentido para las letras sin tema. El caso de uso que la justificaría no existe.
- **Mixto** (letras nuevas aparte, antiguas en el tema): dos sitios donde buscar la misma información; la peor opción
  para la sincronización y la vista web.

## Consecuencias

- **Sin cambios en el JSON ni migración.**
- Para apuntar una idea suelta hay que crear un tema; es aceptable porque así acabaría de todos modos.
- No hay historial ni versiones de una letra. Si hiciera falta, sería otra decisión con su propia migración.
- La barra de beat y DAW siempre tiene un tema detrás, porque `beat_path` y `daw_path` también son del tema.
