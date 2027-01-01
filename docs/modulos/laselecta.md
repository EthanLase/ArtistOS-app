# LaSelecta: la biblioteca maestra

> Diseño cerrado el 2026-11-27. **Implementadas solo las tareas 1 a 3** (base de traducción y copia comprobada de
> Gig Sync): lo demás del rediseño no está en el código. Las tareas están en
> [laselecta-backlog.md](laselecta-backlog.md) y las decisiones, en los ADR 0011–0019 de [`docs/adr/`](../adr/).
>
> Lo que dice del código actual se comprobó **leyéndolo**, sin ejecutarlo.

## 1. Propósito

LaSelecta pasa de ser un explorador de una carpeta a ser **la biblioteca maestra del artista**: un catálogo donde reunir y
organizar toda su música (beats, temas propios, música para pinchar, samples), la tenga guardada como la tenga.

| Pestaña | Para qué | Cambio |
|---|---|---|
| **Biblioteca** | Encontrar y organizar la música | Rediseño: es el centro del módulo |
| **Géneros** | Agrupar por género, clasificar lo que no tiene y ordenar las carpetas del PC | Añadida el 2027-01-01 (ADR 0031) |
| **Tracklist** | Preparar listas | Se gestionan mejor |
| **Gig Sync** | Copiar una lista a un USB o disco | Se mantiene; se arregla la copia (ADR 0018) |
| **Descargas** | Traer música | Se mantiene sin funciones nuevas, aislada (ADR 0019); va la última |

Van en ese orden y LaSelecta se abre en Biblioteca (desde el 2026-11-30).

Paleta: la de LaSelecta (naranjas), sin cambios.

## 2. Usuario y punto de partida

Hoy el usuario es el propio artista. Se quiere que más adelante la pueda usar más gente, en español, francés e inglés
(ADR 0011), así que no se puede dar por hecho cómo ordena cada persona su música.

Uso real, de más a menos: Biblioteca, Descargas, Tracklist y Gig Sync (ahora sin conciertos).

**Qué falla hoy:**

- Solo hay una carpeta de biblioteca: «Cargar carpeta» sustituye a la anterior.
- No hay catálogo: los archivos se vuelven a leer en cada visita.
- La app modifica archivos sin preguntar: el género al editarlo (en el formato que sea, si admite etiquetas) y, al
  analizar, el BPM y la tonalidad en los MP3.
- Si un archivo de una tracklist no aparece, solo se puede mover la fila o quitarla.
- No hay relación con ControlRoom: desde la biblioteca no se puede usar un beat en un tema.
- **Gig Sync puede marcar en verde una copia mala** (ver §3).
- `"Desconocido"` es a la vez texto de pantalla, dato guardado en las tracklists y condición del código
  (**resuelto** en la tarea 1).
- En el móvil, la fila de búsqueda y orden no cabe a lo ancho.

## 3. Pantallas

### Biblioteca

**Lista y filtros.** En PC, panel de filtros a un lado (tipo, etiquetas, carpetas) y una fila por ficha, con columnas.

```
┌ Filtros ───────┬ [ Buscar...                     ]  [+ Añadir carpeta] ┐
│ TIPO           │ ▶  Título          Tipo         BPM  Tono  Etiquetas   │
│  ● Beat        │ ☑  Noche fría      Beat          92  Am    oscuro      │
│  ○ Tema propio │ ☑  Barrio v2       Beat          90  Cm    libre       │
│ ETIQUETAS      │ ☐  Intro directo   Tema propio  140  Gm    directo     │
│  □ oscuro      │ ☐  Maqueta 3       Tema propio   —   —     sin acabar  │
│ CARPETAS       ├────────────────────────────────────────────────────────┤
│  Mis beats     │ 2 seleccionados: [Etiquetar] [Tipo] [A tracklist]      │
└────────────────┴────────────────────────────────────────────────────────┘
```

- **Selección múltiple:** etiquetar, cambiar el tipo o añadir a una tracklist varias fichas a la vez.
- **Ficha:** se abre al pulsar una fila. Datos, tipo, etiquetas, origen y licencia, samples y en qué temas de ControlRoom
  se usa. Desde aquí, «Usar en un tema» y «Escribir en los archivos».
- **En móvil:** filas más sencillas y los filtros detrás de un botón.
- Nada de `expand=True` dentro de `Row(wrap=True)`.

Descartadas: tarjetas y colecciones (caben menos fichas y cuesta compararlas) y navegación por carpetas (deja tipos y
etiquetas en segundo plano y vuelve a ser un explorador). Las carpetas quedan como un filtro.

### Catálogo (ADR 0012 y 0014)

- Se añaden **las carpetas que se quiera**. Los archivos **no se mueven, ni se copian ni se renombran**: «organizar» es
  ordenar fichas. Desde el ADR 0031 hay una excepción pedida por el usuario: «Ordenar carpetas del PC», en Géneros.
- La app guarda una **huella del audio** de cada archivo (no de sus etiquetas). Al reescanear, si un archivo movido o
  renombrado coincide sin dudas, recupera su ficha.
- Si hay varias candidatas, **pregunta**. Siempre se puede localizar a mano.
- Un archivo convertido o vuelto a exportar es otro archivo: se enlaza a mano.
- Como las tracklists apuntan a la ficha, relocalizar una vez la arregla **en todas**.

### Tipos y etiquetas (ADR 0013)

- El **tipo** dice qué es el archivo; las **etiquetas**, cómo lo quieres encontrar.
- Tipos propuestos: Beat, Tema propio, Música para pinchar y Sample. Se pueden añadir y renombrar; la app sigue
  reconociendo los iniciales (sabe cuáles ofrecer como beat en ControlRoom).
- Cada carpeta puede tener un **tipo por defecto**. Un reescaneo no deshace lo que se cambió a mano.
- Todos los tipos comparten la misma ficha.
- Los cambios se guardan en el catálogo. En los archivos **solo con «Escribir en los archivos»**, que antes enseña qué
  archivos y campos van a cambiar y avisa de los formatos que no admita. Los tipos y las etiquetas propios no salen del
  catálogo.

### Beats en temas de ControlRoom (ADR 0016)

- «Usar en un tema» le da al tema una **copia** del archivo que **recuerda de qué ficha salió**.
- La ficha muestra en qué temas se ha usado.
- Los beats que ya están en temas siguen funcionando, sin origen conocido.
- Si cambia el original, la copia no se actualiza sola. «Sustituir la copia» a propósito queda para después.

### Origen, licencia y samples (ADR 0017)

| Dónde | Qué guarda |
|---|---|
| **La ficha** | De dónde viene, tipo de licencia, notas y justificante |
| **Fuente de sample** | Obra o pack, artista, de dónde se consiguió y, si es un pack, sus condiciones |
| **Cada uso de una fuente en una ficha** | Fragmento usado, estado del permiso y su justificante |

Una fuente se escribe **una vez** y se enlaza a las fichas que la usan; desde ella se ve dónde se ha usado. Se puede
filtrar por estado del permiso. **Todos los campos son opcionales.** Está pensado para beats, pero como la ficha es la
misma para todos los tipos, se puede usar en cualquiera.

**La app lleva un registro; no confirma que un permiso sea válido.**

### Tracklist

Se mantiene lo de hoy (crear, renombrar, borrar, añadir y quitar temas, subir y bajar, reproducir y exportar a M3U8, CSV
y Serato; la exportación a Serato guarda una parte en cada disco y no reemplaza una lista sin preguntar,
[ADR 0021](../adr/0021-exportar-a-serato-sin-pisar-listas.md)) y se añade:

- **Reordenar arrastrando.** Flet 0.25.0 no tiene `ReorderableListView` (comprobado en el `venv`); sí `Draggable` y
  `DragTarget`, probados en PC y móvil (tarea 4). Se arrastra **solo desde un asa**: arrastrando la fila entera, se movía
  sin querer. Los botones de subir y bajar **se quedan**.
- **Duplicar** una tracklist.
- **Importar M3U y M3U8.** Un M3U no lleva huella: lo que no coincida por la ruta se propone por los datos disponibles
  (nombre, duración) y **lo confirma el usuario**.
- **Añadir en bloque desde la biblioteca**, con sus filtros. «Añadir temas» ya permite hoy marcar varios (muestra hasta
  250).
- **Volver a localizar** lo que falte (lo da el catálogo).

### Gig Sync (ADR 0018)

La pantalla se queda como está. Cambia cómo copia. Fallos del código de la 0.6.0:

1. Da un archivo por copiado si existe otro **con el mismo nombre**: una copia vieja o a medias sale en verde y no se
   repite.
2. Copia todo a la raíz del destino: dos temas con el mismo nombre de archivo chocan, se copia uno y los dos salen en
   verde.
3. Si falta un original, lo salta sin contarlo como error.
4. No deja la lista en el destino.
5. Mientras copia no muestra progreso ni se puede cancelar, y nada impide lanzar otra copia a la vez. (La pantalla no
   tiene por qué quedarse bloqueada: Flet 0.25.0 ejecuta estos manejadores en un hilo aparte.)

Se arreglan 1, 2, 3 y 5: comprobar el contenido, no sobrescribir un archivo distinto, resolver nombres repetidos, avisar
de lo que se copió, lo que falló y lo que no se encontró, y mostrar progreso, con cancelar y una sola copia a la vez. El punto 4 era una función nueva y
quedó para después; **se adelantó el 2026-11-29** (ver abajo). La lógica va en un módulo propio, sin interfaz.

**Listas en el destino** ([ADR 0022](../adr/0022-listas-de-gig-sync.md)): con una casilla, desmarcada al principio,
«Sincronizar» deja además una lista para Serato en la raíz del disco y un M3U8 en `ArtistOS-listas`, las dos apuntando a
las copias. Solo en Windows y fuera del disco del sistema. Solo se actualiza lo que escribió ArtistOS para esa tracklist
y sigue igual; si no, se crea «(2)». Está en `modules/gig_lists.py`.

**Cada tema, una sola copia:** aunque esté en varias tracklists. Para que un tema que cambia no deje dos, el destino
lleva un registro de las copias que hizo ArtistOS: esas, si nadie las ha modificado, se **actualizan**. Lo demás nunca se
sobrescribe: la versión nueva entra como «tema (2)». La lógica está en `modules/usb_copy.py` (tarea 2) y la pantalla,
en `modules/gig_sync.py` (tarea 3), con un botón «Comprobar» que compara sin escribir nada.

**Probado por el autor en PC con un USB real** (2026-11-28; sin anotar el formato del USB). En la versión 0.6.0, anterior
a este cambio, el verde **no es de fiar**.

## 4. Datos

### Dónde se guardan hoy

| Qué | Desde el código | `.exe` de Windows | Android |
|---|---|---|---|
| `artist_os_data.json` | Raíz del proyecto | Carpeta de datos de la app (`FLET_APP_STORAGE_DATA`) | Almacenamiento privado |
| `Proyectos/` | `~/Documents/ArtistOS/Proyectos` | Dentro de la carpeta de datos | Almacenamiento privado |
| Descargas, por defecto | `~/Music/ArtistOS/LaSelecta` | Igual | Almacenamiento privado |

El código y el `.exe` usan **juegos de datos distintos**. En la tarea 4, el `.exe` de la app de pruebas definió
`FLET_APP_STORAGE_DATA`, en `Documentos\flet\artistoslab`; con el de ArtistOS no se ha comprobado. Ajustes deberá
enseñar dónde están los datos y, en PC, abrir esa carpeta.

### El catálogo (ADR 0014)

- Un archivo **SQLite** (`artist_os_catalog.db`) en la carpeta de datos (`ds.BASE_DIR`). **Un solo módulo** lo abre.
- Versión de esquema propia (`PRAGMA user_version`), migraciones en orden y **copia de seguridad antes de migrar**, como
  ya hace el JSON.
- **Copia de seguridad y exportación e importación** del catálogo. Lo escrito a mano (tipos, etiquetas, licencias,
  samples) **no se recupera reescaneando**. La exportación del Hub solo cubre el JSON.
- **Nunca se versiona ni se empaqueta:** al ejecutar desde el código, `ds.BASE_DIR` es la raíz del proyecto, así que el
  catálogo cae dentro del repositorio y lleva rutas del disco del usuario. `.gitignore` y las exclusiones de
  `flet build` tienen que cubrirlo, con sus copias, desde el primer PR que lo cree.

Forma orientativa (los nombres se fijan al implementarla):

| Tabla | Contenido |
|---|---|
| Fichas | id, ruta, huella, tamaño y fecha del archivo, título, artista, álbum, género, BPM, tonalidad, duración, tipo, origen y licencia, si falta, fecha de cambio |
| Carpetas | ruta y tipo por defecto |
| Tipos y etiquetas | nombre; en los tipos iniciales, una marca interna que no cambia al renombrar |
| Tracklists y entradas | lista, ficha y posición |
| Fuentes y usos de samples | ver §3 |

Reglas:

- El **id** de una ficha es estable y único entre instalaciones (UUID completo), y cada ficha guarda cuándo cambió: es lo
  que prepara que el móvil pueda leer la biblioteca del PC.
- Un reescaneo **nunca borra fichas**. Lo que no aparece (también un disco externo desconectado) queda como «no
  encontrado». Borrar es un acto explícito, con confirmación.
- Un reescaneo no pisa con las etiquetas del archivo lo que el usuario cambió a mano.

### Lo que ya existe

La sección `laselecta` del JSON guarda ajustes, resultados de análisis (`analysis`) y tracklists (`playlists`).

- Las **tracklists** y el **análisis** se importan al catálogo una sola vez.
- Los **géneros** hoy están en las etiquetas de los archivos y entran al escanear. `custom_genres` y `DEFAULT_GENRES` no
  se usan en ninguna parte del código.
- Los datos antiguos del JSON **no se borran ni se modifican**: quedan sin uso, como vuelta atrás.
- **`SCHEMA_VERSION` del JSON no sube** por esto: `laselecta` es una clave local (no viaja), y subirlo impediría
  sincronizar con un dispositivo que tuviera la versión anterior.
- Un `"Desconocido"` guardado en una tracklist antigua se trata como artista vacío.
- Las pruebas usan datos inventados. **Nunca el `artist_os_data.json` real ni música real.**

### En ControlRoom

Un tema gana `beat_origin` (id de la ficha, o `""`). Es una clave nueva con valor por defecto: no sube `SCHEMA_VERSION`.
Viaja al sincronizar, pero el catálogo no: **en el otro dispositivo ese id puede no existir** y hay que tolerarlo. Cargar
otro beat desde LyriCraft vacía `beat_origin`.

## 5. Relaciones con otros módulos

| Módulo | Relación | Primera versión |
|---|---|---|
| **ControlRoom** | «Usar en un tema»; la ficha muestra dónde se usa | Sí |
| **Reproductor global** | Sin cambios en su API | Sí |
| **Sincronización** | El catálogo no viaja. Los beats de los temas, como hasta ahora | Sí |
| **Hub** | La exportación de datos sigue sin incluir el catálogo, que tiene la suya | Sí |
| **StagePass** | Tracklists vinculadas a un bolo | Después |
| **Composer** (ControlRoom) | Podrá leer los samples de los beats de un tema | Después |

## 6. Plataformas

- **PC:** todo.
- **Android:** biblioteca propia e independiente (ADR 0015), con lo que haya en las carpetas a las que llegue la app.
  Hoy «Cargar carpeta» solo existe en escritorio. **Elegir carpetas en Android entra en la primera versión**, como tarea
  propia después de la 10 (anotación del ADR 0015). El análisis sigue siendo solo de escritorio (`librosa`).
- La huella se calcula sin `librosa` y solo con la librería estándar (ADR 0012).

### Pruebas de riesgo (tarea 4, 2026-11-29)

Se hicieron con una app aparte, en un PC con Windows 11 y un móvil con Android 16. SQLite está en el ADR 0014, la huella
en el 0012 y las carpetas de Android en la anotación del 0015. El arrastre, en [Tracklist](#tracklist).

**Lista grande.** Los tiempos son los que tarda Python en crear las filas y enviarlas, **no en dibujarlas**.

| Filas | PC, todas de golpe | Móvil, todas de golpe |
|---|---|---|
| 500 | 135 ms | 0,3 a 0,4 s |
| 2000 | 0,6 s | 1,5 s |
| 5000 | 1,8 s | No consta un resultado válido |

- **Las listas grandes se cargan por tandas.** Con tandas de 100, la primera tardó 35 ms en PC (lista de 500) y de 68 a
  146 ms en el móvil. En el móvil se cargaron tandas al bajar hasta la fila 500 de una lista y hasta el final de otra de
  124; en PC, hasta el final de una de 182. Sin errores.
- **Regla:** para añadir filas a una lista que ya está en pantalla, **se sustituye por una lista nueva**
  (`lista.controls = lista.controls + nuevas`), nunca con `append` o `extend` sobre la misma, y con un cerrojo para que
  dos hilos no la cambien a la vez. Flet 0.25.0 atiende cada evento en un hilo distinto: si la lista cambia mientras
  calcula qué enviar, da por enviadas filas que no lo están, y desde ahí **las actualizaciones que la incluyen fallan**.
  La primera versión de la app de pruebas tenía este fallo.
- **La Biblioteca lo tenía** y está arreglado, igual que las demás listas de LaSelecta: ver el
  [backlog](laselecta-backlog.md). La pantalla nueva tiene que cumplir la regla, con sus pruebas en
  `modules/test_live_lists.py`.

## 7. Idiomas (ADR 0011)

Los textos nuevos o rehechos usan `t("clave")`, de momento solo con diccionario español. Reglas:

1. Un texto visible nunca es una condición ni un dato guardado por defecto.
2. Frases completas con huecos, sin unir trozos.
3. Plurales bien resueltos.
4. Margen en botones y filas.

El idioma elegido, cuando haya más de uno, será del dispositivo (`LOCAL_KEYS`).

## 8. Después

- Tracklists para bolos: vincularlas a StagePass, notas por tema, duración prevista, cambios de BPM y tonalidad.
- Ver desde el móvil **toda la biblioteca del PC sin descargarla**, saber qué hay en el móvil y elegir qué tracklists
  llevarse (falta decidir si con sus audios: sin ellos no sonarían sin conexión).
- Francés e inglés, y pasar el resto de módulos a `t()`.
- «Sustituir la copia» de un beat por la versión nueva.
- Probar que el equipo de destino lee el M3U8 que deja Gig Sync (ya se crea, ADR 0022).
- Rehacer Gig Sync (como botón «Copiar a USB» en cada tracklist, o ampliándolo) cuando haya bolos y se sepa qué hace
  falta.
- Importar listas de texto, CSV o formatos de programas de DJ.
- Samples en Composer.

## 9. Qué NO hará

- No mueve, copia ni renombra archivos por su cuenta. Las excepciones se piden a propósito: «Usar en un tema», Gig Sync
  y, desde el 2027-01-01, «Ordenar carpetas del PC» (ADR 0031), con vista previa, confirmación y deshacer.
- No escribe en los archivos sin que se pida (desde la tarea 14; hasta entonces sigue como hoy).
- No sincroniza el catálogo entre dispositivos en la primera versión.
- No certifica licencias ni permisos.
- No añade funciones a Descargas.

## 10. Preguntas abiertas y riesgos

**Se deciden al llegar a la tarea:**

- Valores de «estado del permiso» (los de «tipo de licencia» se decidieron en la tarea 16, ADR 0017; punto de
  partida para el permiso: autorizado, pendiente, cubierto por el pack y sin comprobar).
- Qué formatos admiten «Escribir en los archivos».
- Si la carpeta de datos puede quedarse en una carpeta que se sincronice con la nube (tarea 6, ADR 0014).

**Propuestas técnicas añadidas al redactar** (no se preguntaron una a una; se revisan con este documento): las
tracklists pasan al catálogo; los datos antiguos del JSON se conservan y `SCHEMA_VERSION` no sube; el nombre y la
versión del archivo del catálogo; los ids UUID; el reescaneo que nunca borra; `beat_origin`; y elegir carpetas en
Android fuera de la primera versión (esto último **cambió** tras la tarea 4: ver §6).

**Riesgos:**

- Si la huella no es fiable en algún formato, ahí quedará solo el enlace manual.
- El primer escaneo de una biblioteca grande puede ser lento: solo se ha medido la huella, no un escaneo completo.
- La lista grande tiene que cargarse por tandas, cumpliendo la regla de §6.
- `ds.resolve_path` busca como último recurso **por nombre de archivo** dentro de `Proyectos/`: puede devolver otro
  archivo que se llame igual. Las fichas del catálogo no deben usar ese atajo. Tracklist y Gig Sync ya no lo usan: lo
  que falta se enlaza con «Buscar archivo» o «Buscar todos», confirmando (ADR 0020).
- Durante la transición la app tiene que seguir funcionando al terminar cada tarea.
