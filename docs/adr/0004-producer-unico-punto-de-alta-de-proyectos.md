# 0004. Producer es el único sitio que crea y borra proyectos

- **Estado:** aceptada
- **Fecha:** 2026-11-14
- **Diseño relacionado:** [docs/modulos/controlroom.md](../modulos/controlroom.md)

## Contexto

Hoy se crean proyectos en dos sitios con código duplicado: el Hub (`add_project`, campo de texto) y LyriCraft
(`add_album`, diálogo). El Hub además es el único que los borra. Con Producer, sería un tercer sitio.

## Decisión

Producer es el único que crea y borra proyectos (y que gana «eliminar álbum» y «eliminar carpeta»). El Hub solo lista
los proyectos, y «Abrir» lleva a ControlRoom › Producer con el proyecto seleccionado (`ds.STATE["project_id"]`).

## Alternativas descartadas

- **Mantener un «+ Álbum» rápido en el Hub** que llame a la función de Producer: cómodo, pero son dos puntos de entrada a
  la interfaz que mantener y probar.
- **No tocar el Hub en el MVP:** el menor riesgo inmediato, pero deja la duplicación justo cuando se añaden campos
  nuevos al proyecto, que habría que rellenar en dos sitios.

## Consecuencias

- Crear un proyecto exige un toque más (entrar en ControlRoom).
- Los valores por defecto de un proyecto nuevo (`target_date`, `notes`, `team`…) se ponen en un solo sitio.
- Borrar desde el Hub desaparece: el aviso «los archivos del disco no se borran» pasa a Producer.
