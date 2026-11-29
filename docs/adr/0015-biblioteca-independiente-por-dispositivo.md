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

## Anotación (2026-11-29): elegir carpetas en Android entra en la primera versión

El diseño lo dejaba fuera hasta probarlo. Con el resultado de la tarea 4, el autor decide que **entra en la primera
versión, como tarea propia después de la 10** (la «10 bis» del [backlog](../modulos/laselecta-backlog.md)).

**Lo comprobado,** en un solo móvil con Android 16 y solo leyendo:

- El selector de carpetas de Flet 0.25.0 devuelve una ruta real, y Python puede listar y leer sus audios.
- **Sin permiso se ven las subcarpetas, pero ningún audio, y no hay ningún error.**
- Con `READ_MEDIA_AUDIO` se leyeron 12 de los 14 audios de la carpeta: faltaban los dos `.webm`. Al añadir
  `READ_MEDIA_VIDEO`, los 14.
- Al cerrar y abrir la app, la carpeta guardada se leyó sin volver a elegirla. En esa comprobación estaba concedido,
  además, el acceso a todos los archivos.
- Los permisos se piden con `flet_permission_handler`, declarado en `pyproject.toml`; compiló en el APK y en Windows.

**Decisión:**

- Pedir `READ_MEDIA_AUDIO` y `READ_MEDIA_VIDEO`. **No pedir `MANAGE_EXTERNAL_STORAGE`.**
- Sin el segundo permiso, avisar de que los `.webm` pueden no aparecer.
- **Comprobar los permisos antes de marcar nada como «no encontrado».** Una carpeta que parece vacía puede ser solo una
  carpeta sin permiso.

**Alternativas descartadas:**

- **Pedir el acceso a todos los archivos:** es mucho más amplio de lo que hizo falta para leer.
- **Dejarlo para después de la primera versión:** el autor lo echa en falta y la prueba salió bien.
- **Meterlo en las tareas 8 a 10:** añade dependencia, permisos y estados propios a las tareas más grandes.

**Sin probar:** escribir en la carpeta, versiones de Android anteriores a la 13, otros móviles, tarjetas SD o USB y
reabrir la app solo con esos dos permisos.
