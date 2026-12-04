---
name: nuevo-modulo
description: Diseñar un módulo nuevo de ArtistOS, o el rediseño de uno existente, con el proceso de preguntas de una en una que termina con «CERRAR». Úsala cuando el usuario quiera diseñar, rediseñar o pensar un módulo (StagePass, Balance, Roster, Rimas…).
---

# Diseñar un módulo

Es el proceso que se siguió con ControlRoom y con el rediseño de LaSelecta. No se escribe código en esta fase.

1. **Contexto:** lee `docs/estado.md`, el código actual del módulo si existe, su parte en `docs/notas-arquitectura.md` y los ADR relacionados. Resume en pocas líneas qué hay hoy.
2. **Preguntas de una en una.** Cada pregunta lleva 2 a 4 opciones, con una **recomendada** y su porqué. Ten en cuenta Flet 0.25.0, PC y Android, la paleta del módulo, la sincronización (`LOCAL_KEYS`, esquema) y la traducción. Espera la respuesta antes de la siguiente pregunta. Si una opción depende de la API de Flet, compruébala antes de ofrecerla.
3. Lleva la cuenta de lo decidido y enséñala cuando el usuario la pida.
4. **Cuando el usuario diga «CERRAR»**, en una rama `docs/modulo-NOMBRE`:
   - `docs/modulos/NOMBRE.md`: diseño, pantallas, datos y lo que queda fuera.
   - Un ADR por cada decisión con alternativas descartadas (`docs/adr/NNNN-...`, formato del 0001).
   - `docs/modulos/NOMBRE-backlog.md`: tareas numeradas, cada una un PR con commit convencional, «Qué», «Hecho cuando» y «JSON» (cambio de esquema o no), y la definición de terminado de `laselecta-backlog.md`.
   - Actualiza `docs/estado.md` con los próximos pasos.
5. Abre el PR de documentación y explica el orden de las tareas propuesto.

Las ideas aparcadas (por ejemplo, la pestaña «Rimas») no se empiezan sin que el usuario lo pida.
