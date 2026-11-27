# 0015. En la primera versión, cada dispositivo tiene su propia biblioteca

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-27
- **Código relacionado:** `data_store.LOCAL_KEYS`, [ADR 0010](0010-sincronizacion-pc-movil-por-red-local.md)

## Contexto

La sincronización no incluye LaSelecta; solo viajan los beats enlazados a temas. La idea que más atrae para el futuro es
ver en el móvil **toda la biblioteca del PC sin descargarla**, saber qué hay ya en el móvil y elegir qué tracklists
llevarse.

## Decisión

- En la primera versión el PC y el móvil tienen **catálogos independientes**.
- Se deja preparado el paso siguiente: cada ficha tiene un **id único entre instalaciones** y guarda **cuándo cambió**.

## Alternativas descartadas

- **El PC manda y el móvil consulta:** es el paso futuro; hacerlo ya obliga a enviar el catálogo, marcar qué audio está
  disponible y gestionar copias antes de tener una buena biblioteca.
- **Sincronización en los dos sentidos:** cambios simultáneos, borrados y carpetas distintas. Lo más complejo.

## Consecuencias

- Los tipos, etiquetas, tracklists y licencias del PC no se ven en el móvil.
- Un tema sincronizado puede apuntar a una ficha que no existe en el otro dispositivo, y hay que tolerarlo (ADR 0016).
- Los ids y las fechas no bastan por sí solos: la sincronización del catálogo habrá que diseñarla.
