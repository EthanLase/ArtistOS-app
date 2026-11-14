# 0003. Ficha de proyecto y equipo con rol por proyecto, sin migración

- **Estado:** aceptada
- **Fecha:** 2026-11-14
- **Diseño relacionado:** [docs/modulos/controlroom.md](../modulos/controlroom.md)

## Contexto

Producer representa al productor que trabaja con el manager: no basta con el árbol de álbumes. Hace falta saber en qué
estado está un proyecto, para cuándo se quiere sacar y quién trabaja en él. Una misma persona puede hacer cosas distintas
en cada proyecto (mezcla en un disco, portada en otro), mientras que en Roster cada contacto tiene un único rol general.

Los bolos ya enlazan contactos con `contacts_linked: [id, ...]`, sin rol.

## Decisión

Cada proyecto gana tres claves, con valor por defecto puesto en `data_store._normalize`:

- `target_date`: texto ISO `"AAAA-MM-DD"` o `""`.
- `notes`: texto, `""`.
- `team`: lista de `{"contact_id": str, "role": str}`, `[]`.

Además, `_normalize` garantiza un `id` en cada tema (en la raíz y en las subcarpetas).

**`schema_version` se queda en 1:** solo se añaden claves con valor por defecto, que es justo el caso en el que el
proyecto no sube versión. Al borrar un contacto, Roster lo quita también de `team`; Producer ignora los `contact_id` que
no existan.

## Alternativas descartadas

- **Solo estructura, sin ficha:** Producer sería LyriCraft cortado en dos, sin aportar nada para la gestión.
- **Ficha + gastos del disco en Balance:** hoy cada expediente de `finances` está atado 1:1 a un bolo (`event_id`), y
  `finance_totals` saca los ingresos del caché del bolo. Cambiarlo toca el cálculo del dinero y probablemente exige
  migración; merece su propio diseño.
- **Rol global de Roster** (`contacts_linked: [ids]` como en los bolos): no refleja que una persona haga cosas distintas
  en cada proyecto.
- **Llamar `contacts_linked` a la lista con rol:** el mismo nombre con dos formas distintas en el JSON es una trampa
  para quien escriba código después.

## Consecuencias

- Un JSON antiguo abre igual; uno nuevo abierto en una versión antigua conserva las claves extra.
- Hay una tercera forma de enlazar contactos (bolos sin rol, proyectos con rol). Si algún día los bolos necesitan rol,
  convendrá unificar, y eso sí será una migración.
- Roster pasa a conocer los proyectos (para limpiar `team`), igual que ya conoce los bolos.
- Las fechas en ISO y los enlaces por `id` sirven tal cual para la sincronización con Drive y la vista web.
