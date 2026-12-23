# 0010. Sincronización PC ↔ móvil: las dos apps se hablan por la red local

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-16
- **Código relacionado:** `modules/data_store.py` (lo que hay hoy). Tareas en
  [sincronizacion-backlog.md](../modulos/sincronizacion-backlog.md)

## Contexto

ArtistOS corre en PC (`.exe`) y en Android (APK) con el mismo código, pero cada instalación tiene su propio
`artist_os_data.json` y su propia carpeta de audio. Hoy no hay forma de llevar una letra escrita en el móvil al PC ni
un beat del PC al móvil; el usuario copia instrumentales a mano a través de una carpeta de Drive.

Lo que condiciona el diseño:

- **Uso alternado:** el usuario trabaja en un dispositivo cada vez. Que los dos hayan cambiado desde la última
  sincronización es un caso raro, no el normal.
- **En Android los datos están en almacenamiento privado** (`FLET_APP_STORAGE_DATA`). Ni Drive, ni Syncthing, ni el
  PC por cable USB pueden leer esa carpeta, así que el modelo de Gig Sync (comparar dos carpetas visibles desde el
  mismo programa) no sirve tal cual: las dos apps tienen que hablarse.
- **El JSON es un bloque único** sin fecha de modificación por registro ni rastro de lo borrado. Casi todo tiene `id`
  estable, salvo las carpetas de un álbum (`subfolders`, solo nombre). `get_finance` crea el expediente de un bolo al
  vuelo, así que dos dispositivos pueden crear dos para el mismo bolo.
- **Los proyectos apuntan a contactos** (`team: [{contact_id, role}]`) y el diálogo «Equipo» descarta al guardar los
  contactos que no existen: sincronizar proyectos sin contactos vaciaría los equipos.
- El JSON lleva datos personales (teléfonos, cachés). El usuario prefirió no pagar ni mantener un servidor.

## Decisión

- **Canal: red local.** En la pantalla «Sincronizar» el PC escucha en la wifi y muestra un código; el móvil se conecta
  con ese código. El emparejado se hace una vez y se recuerda. El PC solo escucha mientras esa pantalla está abierta.
- **Reserva: exportar e importar a mano** un archivo con los datos. Sirve cuando no hay wifi común y como copia de
  seguridad.
- **Qué viaja:** todos los datos (proyectos con sus letras, bolos, finanzas, contactos) y, después, el audio enlazado
  a los temas de los proyectos.
- **Qué no viaja:** las claves de `data_store.LOCAL_KEYS`: `theme_mode`, `player` y toda la sección `laselecta`
  (carpetas, caché de análisis y tracklists), además de la biblioteca de beats de LaSelecta.
- **Conflictos:**
  - Si solo cambió un lado desde la última sincronización, sus cambios se copian sin preguntar.
  - Si cambiaron los dos, se fusiona registro a registro por fecha de modificación.
  - Si el mismo registro cambió en los dos, no se pisa nada: se conservan las dos versiones y elige el usuario (en un
    tema, las dos letras).
- **Borrados:** lo que se borra deja una marca con su `id` y fecha, para que no reaparezca desde el otro dispositivo.
- **Versiones de la app:** si el `schema_version` de los dos lados no coincide, no se sincroniza ni se importa; se
  avisa de actualizar la app más antigua.
- **Red de seguridad:** copia local del JSON antes de cada sincronización o importación.
- **La pantalla va en el Hub**, no en ControlRoom: afecta a los datos de todos los módulos.
- **La lógica de comparar y fusionar es pura** (sin red ni interfaz), en su propio módulo, y se prueba en CI con dos
  «dispositivos» simulados. El transporte es una capa aparte.
- **Audio (fase posterior, prevista desde ahora):** cada archivo se identifica por su ruta relativa a `MUSIC_DIR` y su
  hash; se copia lo que falta, como en Gig Sync. No cambia el formato de los datos.

## Alternativas descartadas

- **Solo exportar/importar a mano:** depende de acordarse y no fusiona; se queda como reserva, no como vía principal.
- **Carpeta compartida (Drive, Syncthing):** en Android no llega al almacenamiento privado de la app; acabaría siendo
  exportar/importar con más pasos, y los conflictos serían de archivo entero.
- **Drive desde la app con la API de Google:** no exige estar en la misma wifi, pero obliga a registrar una aplicación
  en Google Cloud, a un inicio de sesión en PC y Android y a guardar credenciales. Más trabajo y dependencia de Google.
- **Backend propio en un VPS** (era la recomendación inicial): disponible desde cualquier red y la opción con más
  contenido DevOps (imagen, despliegue, copias), pero cuesta dinero, hay que mantenerlo y pone datos personales en un
  servidor de terceros. El usuario lo vio demasiado complejo para un solo usuario con uso alternado.
- **Servicio gestionado (Supabase, Firebase, bucket):** SDK de Python en Android sin comprobar, credenciales dentro del
  APK y acoplamiento al proveedor.
- **Cable USB:** Android se presenta como dispositivo MTP, sin ruta que Python pueda recorrer, y no enseña la carpeta
  privada de la app.
- **Sincronizar solo ControlRoom:** rompe la referencia de los equipos a los contactos y deja bolos y finanzas
  desfasados; partir el JSON por módulos es más código que mandarlo entero.

## Consecuencias

- Solo se sincroniza con los dos dispositivos en la misma wifi y las dos apps abiertas. Fuera de casa, queda el
  exportar/importar manual.
- **Sin cifrado:** el tráfico va por HTTP dentro de la red local, protegido solo por el código de emparejado. Se asume
  para una wifi doméstica; no usar en redes públicas. La primera vez Windows pedirá permiso de red para la app.
- **Comprobado el 2026-11-16 con un prototipo** (rama `spike/sync-conexion`, APK de la ejecución 43923630454, móvil
  real y PC en la misma wifi): el móvil llega a un puerto del PC y el PC a uno del móvil, con `http.server` y `urllib`
  de la librería estándar y sin permisos añadidos al APK. **Cualquiera de los dos puede escuchar.** Solo se probó una
  petición de texto corto, con la VPN del PC desconectada; con la VPN activa no se ha probado.
- **La dirección del PC no es fija ni fácil de averiguar.** Durante la prueba la wifi del PC pasó de `192.168.1.50` a
  `192.168.1.20` y la pantalla siguió enseñando la antigua; con la VPN activa, la ruta de salida apuntaba a la VPN.
  Por eso el emparejado **no puede basarse en una IP escrita a mano ni recordarla**: hace falta que los dispositivos
  se encuentren solos en cada sincronización (tarea 6).
- **Hecho el 2026-11-16 (tarea 4), con tres matices:** los registros sin `updated_at` cuentan como los más antiguos
  (la migración no inventa fechas, que serían distintas en cada dispositivo); los ids de las carpetas antiguas se
  calculan a partir del proyecto y del nombre, no al azar; y los gastos también reciben `id`. La app en esquema 1 y
  la de esquema 2 no se aceptan datos entre sí.
- **Hecho el 2026-11-16 (tarea 6):** el transporte es HTTP con un token que se obtiene presentando el código de
  6 cifras (5 fallos bloquean la sesión), y el encuentro es un aviso UDP a la red local con la dirección escrita
  a mano como alternativa. La base de la última sincronización se guarda en cada lado solo cuando los dos han
  aplicado el resultado. El tráfico sigue **sin cifrar**: quien espíe la wifi podría leer los datos y el código.
- **Comprobado el 2026-11-16 entre un PC Windows y un móvil Android reales:** el aviso de búsqueda llega y la
  sincronización funciona. **Condición:** en Windows la wifi tiene que ser una red «Privada»; en «Pública» el
  cortafuegos bloquea todo sin avisar (la app del PC lo recuerda en pantalla). Con la VPN (una VPN) conectada
  en el PC también funciona.
- **Hecho el 2026-11-17 (tarea 8): el audio viaja** con las reglas del ADR (identificado por ruta relativa y hash),
  sin cambiar el formato de los datos: solo `beat_path` (y `mix_path` desde el ADR 0026), solo audio, nunca se pisa lo que ya existe y una copia
  no deja archivos a medias. Se copia a petición, después de sincronizar los datos, con progreso y cancelar.
- Exige la **primera migración real de `schema_version`** (fechas de modificación, marcas de borrado, `id` en
  carpetas). Los `id` que `_normalize` asigna al cargar deben quedar guardados antes de la primera sincronización, o
  cada dispositivo generaría los suyos.
- La fusión por fecha depende de los relojes de los dos dispositivos. Con uso alternado el riesgo es bajo; un reloj
  muy desajustado puede dar por más nuevo el cambio equivocado, y por eso un registro cambiado en los dos lados
  nunca se resuelve solo.
- Como pieza de portfolio enseña menos operación que un servicio desplegado, pero la lógica de fusión queda aislada y
  probada; si algún día hace falta un servidor siempre disponible, es esa misma lógica detrás de otro transporte.
- **Exportar e importar a mano solo es de ida en un sentido en Android** (añadido el 2026-11-16, tarea 3): con
  Flet 0.25.0 el móvil puede importar un archivo pero no guardar uno, así que la reserva PC → móvil funciona y la
  inversa no. La sincronización por wifi sí irá en los dos sentidos.
- **Las tracklists se quedan en cada dispositivo** (corregido el 2026-11-16, al hacer la tarea 2): viven dentro de
  `laselecta` y apuntan a archivos de la biblioteca, que no viaja. La primera versión de este ADR decía que viajaban.
  Si algún día interesa llevarlas al móvil, habrá que sacarlas de esa sección y decidir qué se ve sin los archivos.
