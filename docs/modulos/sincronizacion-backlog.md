# Sincronización PC ↔ móvil: backlog

Tareas en el orden en que deben hacerse. Cada una es **un PR** desde su propia rama. La decisión y sus motivos están en
el [ADR 0010](../adr/0010-sincronizacion-pc-movil-por-red-local.md).

Reglas que valen para todas (CLAUDE.md, sección 9): resumen de archivos y decisiones antes de escribir código; cambios
mínimos; lógica probada con `modules/fake_flet.py` (cada suite en su proceso); `ruff check .` limpio; decir qué **no** se ha
comprobado en Flet real ni en Android; nunca usar el `artist_os_data.json` real.

**Solo la tarea 4 sube `schema_version`** (de 1 a 2). Las propuestas de implementación de cada tarea son un punto de
partida: se confirman con el usuario en el resumen previo de esa tarea.

---

## 1. `spike(sync): comprobar la conexión del móvil al PC`

- **Qué:** prototipo mínimo, en una rama que **no se fusiona**: el PC escucha en la red local con la librería estándar
  (`http.server`) y responde un texto fijo; el móvil lo pide con `urllib` desde una pantalla provisional. El APK se
  construye lanzando a mano el workflow de Release desde esa rama (deja el APK como artefacto, sin publicar nada).
- **Hecho cuando:** el usuario ve en el móvil real la respuesta del PC, o queda anotado por qué no funciona (permiso de
  red del APK, cortafuegos de Windows, aislamiento de la wifi). Resultado apuntado en el ADR 0010 y en CLAUDE.md.
- **Si falla:** se revisa el ADR antes de seguir. Las tareas 2 a 5 siguen valiendo con cualquier canal.
- **JSON:** no.
- **Hecha el 2026-11-16: funciona en los dos sentidos** (rama `spike/sync-conexion`, sin fusionar; APK de la
  ejecución 43923630454, instalado como «ArtistOS Spike» junto a la app). El PC recibió peticiones del móvil y el
  móvil del PC. Lo que se aprendió:
  - La IP del PC cambió a mitad de la prueba (`192.168.1.50` → `192.168.1.20`) y la dirección mostrada quedó
    obsoleta: el móvil daba «No route to host» con la antigua.
  - Con la VPN del PC activa, la IP que da la ruta de salida es la de la VPN, y `gethostbyname_ex` no es fiable para
    listar las de la wifi.
  - En Windows, `http.server` deja escuchar dos veces en el mismo puerto si no se desactiva `allow_reuse_address`.
  - Aprovechable para la tarea 6: `modules/sync_net.py` y sus pruebas, que están en esa rama.

## 2. `feat(data_store): preferencias del dispositivo`

- **Qué:** una lista única de las claves que no salen del dispositivo (`theme_mode`, `player`, `laselecta`) y dos
  funciones: obtener los datos que viajan y aplicar unos datos recibidos conservando las claves locales. Propuesta: no
  partir el archivo en dos, solo excluir esas claves al enviar.
- **Hecho cuando:** pruebas en `modules/test_data_store.py`: lo que viaja no lleva claves locales; aplicar datos
  recibidos no cambia tema, volumen ni carpetas; una clave desconocida de una versión futura se conserva.
- **JSON:** no.
- **Hecha el 2026-11-16:** `LOCAL_KEYS`, `shared_data()` y `apply_shared()` en `data_store.py`, con 13 pruebas.
  `apply_shared` no guarda en disco, rechaza otro `schema_version` y deja todo como estaba si lo recibido está mal
  formado. Solo lógica: nada la usa todavía desde la interfaz.

## 3. `feat(hub): exportar e importar los datos`

- **Qué:** en el Hub, «Exportar» escribe un archivo con los datos que viajan y su `schema_version`; «Importar» lo lee,
  guarda antes una copia del JSON actual y **sustituye** los datos (sin fusionar), previa confirmación.
- **Hecho cuando:** pruebas de ida y vuelta (exportar, importar, datos iguales); importar un archivo de otro
  `schema_version` o mal formado se rechaza sin tocar nada; la copia previa existe. Comprobar en Android el selector
  de archivos para guardar y abrir.
- **JSON:** no.
- **Hecha el 2026-11-16:** `export_shared`, `read_export`, `import_shared` y `shared_summary` en `data_store.py` y dos
  botones («Exportar datos», «Importar datos») al final del Hub, con 9 pruebas de `data_store` y 10 del Hub.
  - El archivo lleva un sobre (`formato`, `exportado`, `datos`): sin él se rechaza, para que un JSON cualquiera con
    el número de versión correcto no vacíe los datos. Un archivo de otra versión de esquema también se rechaza.
  - Importar enseña cuántos proyectos, temas, bolos y contactos hay y cuántos llegan, y pide confirmación. Antes
    de sustituir guarda `artist_os_data.json.import-AAAAMMDD-HHMMSS.bak` (ya ignorado por git). Si falla algo,
    memoria y disco quedan como estaban.
  - **Android: solo se puede importar.** `FilePicker.save_file` de Flet 0.25.0 no admite el contenido del archivo
    (en móvil lo exige), así que el botón «Exportar datos» sale desactivado. **Sin verificar** en Android real:
    que el selector de «Importar» abra un archivo de Drive o de Descargas.
  - Comprobado con los controles de Flet 0.25.0 reales, sin ventana, recorriendo exportar e importar; ahí apareció un
    fallo que el Flet simulado no veía (`OutlinedButton` no admite `color`).

## 4. `feat(data_store): fechas de modificación, marcas de borrado e id de carpeta`

- **Qué:** migración de 1 a 2. Cada registro (proyecto, carpeta, tema, bolo, expediente, gasto, contacto) lleva
  `updated_at`; las carpetas, `id`; lo borrado deja una marca `{id, deleted_at}`. Los `id` que hoy asigna `_normalize`
  al cargar quedan guardados. Propuesta: que `save_data()` detecte qué registros han cambiado o desaparecido
  comparando con lo cargado, para no tocar cada módulo.
- **Hecho cuando:** pruebas de la migración (archivo de versión 1 con y sin `id`; copia `.v1.bak`), de que guardar sin
  cambios no mueve ninguna fecha, de que editar un tema solo mueve la suya y de que borrar deja marca. Los módulos
  siguen funcionando sin cambios y las suites existentes pasan.
- **Hecha el 2026-11-16:** `SCHEMA_VERSION = 2`, `_migrate_1_to_2`, `_ensure_ids`, `_track_changes` y la «foto» de
  lo último guardado, en `data_store.py`, con 25 pruebas nuevas (73 en total). Ningún módulo cambia.
  Detalle en `CLAUDE.md`, sección 2. Decisiones que se apartan de lo escrito arriba:
  - **No se pone `updated_at` a nada al migrar:** un registro sin fecha cuenta como el más antiguo posible. Si cada
    dispositivo migrara por su cuenta con la fecha de ese momento, el mismo registro tendría fechas distintas en los
    dos y la tarea 5 vería conflictos que no existen.
  - **Los ids de las carpetas antiguas son deterministas** (hash de proyecto y nombre), por la misma razón.
  - **La migración reescribe el archivo al cargarlo** (con la copia `.v1.bak` antes) para que los ids asignados
    queden guardados. Un archivo que ya es v2 no se reescribe al cargar.
  - **Los gastos también reciben `id`** (no lo tenían) para poder seguirlos uno a uno.
  - **Cada registro cuenta solo lo suyo y su padre:** editar la letra de un tema no cambia la fecha del proyecto,
    y mover un tema de carpeta sí cuenta como cambiarlo.
  - **Las marcas de borrado no caducan.** Limpiarlas es un riesgo (un dispositivo sin sincronizar mucho tiempo
    resucitaría lo borrado): pendiente de decidir, en «Después».
  - **Con una app en esquema 1 y otra en 2 no se aceptan datos** (exportar/importar ni, después, sincronizar): hay
    que actualizar las dos. Al publicar esta versión conviene subir el número de versión de la app.
- **JSON:** sí, **sube `schema_version` a 2**.

## 5. `feat(sync): comparar y fusionar`

- **Qué:** módulo nuevo sin red ni interfaz. Dados los datos de los dos lados y lo que cada uno recuerda de la última
  sincronización, devuelve qué copiar en cada sentido y la lista de conflictos. Los expedientes de finanzas se
  emparejan por `event_id`, no por `id`.
- **Hecho cuando:** pruebas con dos dispositivos simulados: solo cambió uno; cambiaron registros distintos en los dos;
  el mismo tema en los dos (conflicto con las dos letras, nada pisado); borrado en uno y editado en el otro; borrado
  que no reaparece; `schema_version` distinto (se rechaza); dos expedientes del mismo bolo; primera sincronización con
  un lado vacío.
- **JSON:** guarda el recuerdo de la última sincronización como clave local (no viaja).
- **Hecha el 2026-11-16:** `modules/sync_merge.py` y `modules/test_sync_merge.py` (50 pruebas, añadidas al CI),
  más `"sync"` en `LOCAL_KEYS`. Decisiones que cierran huecos del enunciado:
  - **Fusión a tres bandas con una base** (`{clave: huella}` de la última sincronización) en lugar de comparar
    fechas: dice qué lado cambió cada registro sin depender de que los relojes del PC y del móvil coincidan.
    `updated_at` queda como pista para el usuario (`Conflict.newer`) y para decidir con las marcas de borrado
    cuando no hay base.
  - **No guarda nada ella sola:** `merge()` devuelve el resultado y la base nueva; guardar la base (clave local
    `sync`) es cosa de la tarea 6, y **solo cuando los dos dispositivos hayan aplicado el resultado**. Si uno la
    guarda y el otro no, la siguiente fusión atribuiría al segundo cambios que no hizo y podría deshacer lo
    sincronizado: en ese caso hay que tratarlo como «sin base» (todo lo distinto es conflicto).
  - **Dos versiones de un tema:** además de elegir una, se pueden conservar las dos (la otra pasa a ser un tema
    nuevo «… (otra versión)»), como pedía el ADR.
  - **Un borrado contra una edición** es conflicto en los dos sentidos; borrar un álbum no tocado borra también
    sus carpetas y temas. Un tema nuevo dentro de un álbum que el otro lado borró **recupera el álbum** (con una
    nota) en vez de perder el tema.
  - El título y el ingreso de un expediente no cuentan al comparar: son copias de datos del bolo que se quedan
    viejas sin que nadie las edite y habrían dado conflictos falsos.
  - Con la maquinaria de `data_store` (dos instalaciones que cargan su JSON, se fusionan y aplican el resultado)
    la siguiente fusión no ve cambios. **Sin probar** con datos reales ni con los dos dispositivos.

## 6. `feat(sync): transporte por red local y emparejado`

- **Qué:** el PC sirve los datos y recibe cambios por HTTP con la librería estándar, solo mientras la pantalla está
  abierta y solo a quien presenta el código de emparejado; el móvil hace de cliente. Sin dependencias nuevas.
  Debe seguir la regla de la tarea 5: guardar la base nueva (clave local `sync`) solo cuando los dos lados hayan
  confirmado que aplicaron el resultado.
  **Sin IP escritas a mano** (ver el resultado de la tarea 1): los dispositivos se buscan en la red en cada
  sincronización. Propuesta a confirmar: el que escucha se anuncia por difusión UDP en la red local y el otro lo
  encuentra y lo valida con el código; la dirección nunca se guarda.
- **Hecho cuando:** pruebas contra `localhost`: sin código o con código incorrecto se rechaza; ida y vuelta completa
  de una fusión; el servidor se para al salir de la vista (`register_cleanup`); un corte a mitad no deja el JSON a
  medias (copia previa y escritura atómica).
- **JSON:** el emparejado se guarda como clave local.
- **Hecha el 2026-11-16:** `modules/sync_net.py` (red), `modules/sync_session.py` (protocolo) y sus pruebas
  (`test_sync_net` 27, `test_sync_session` 27, añadidas al CI), todo por 127.0.0.1. Sin interfaz: la pantalla es
  la tarea 7. Diseño:
  - **Papeles:** quien espera enseña un **código de 6 cifras**; quien busca lo presenta, recibe un token de sesión
    y pide `/data`, manda `/commit` y `/confirm`. Cualquiera de los dos dispositivos puede esperar o buscar.
  - **Sin IP escritas:** quien busca manda un aviso UDP a la red local y quien espera responde (`discover`). Si
    ese aviso no llega, queda escribir la dirección que enseña quien espera. **Verificado el 2026-11-16 con un
    móvil Android y un PC Windows reales:** el móvil encontró al PC solo, con la wifi del PC como red «Privada».
    Con «Pública» el cortafuegos de Windows bloqueaba todo (ni el aviso ni la conexión, aunque se escribiera la IP) y
    sin ningún mensaje: ahora la pantalla del PC lo avisa. La IP escrita sigue valiendo como alternativa.
  - **Seguridad:** solo direcciones de red local (el cliente se niega a conectar con otras y no sigue
    redirecciones); 5 códigos erróneos bloquean la sesión; un solo dispositivo emparejado a la vez; sin token no
    se puede pedir ni mandar nada; tope de 64 MB por mensaje y 30 s por petición; errores internos sin detalles;
    nada secreto en el log. **Sin cifrar**, como se decidió: una wifi doméstica, no redes públicas.
  - **Un corte a mitad no estropea nada:** quien espera comprueba que sus datos no cambiaron desde que los mandó
    (si no, 409) y aplica con copia previa y escritura atómica (`ds.import_shared`). La base se guarda en cada
    lado solo después de aplicar, y quien espera la guarda al recibir `confirm`. Si se pierde un paso, los ids de
    sincronización no coinciden, se ignora la base y, como los datos ya son iguales, no hay conflictos. Se
    probó: confirmación perdida, fallo de disco al aplicar en el cliente, el servidor cae a mitad, y datos que
    cambian en cualquiera de los dos lados mientras el usuario decide.
  - **Copias de seguridad:** cada sincronización que cambia algo deja una copia `.import-…bak`; solo se guardan
    las 5 últimas (`IMPORT_BACKUPS_KEPT`).
  - **Para la tarea 7:** registrar `HostSession.stop` con `register_cleanup` al salir de la pantalla; enseñar el
    código y la IP; avisar de que no se use en redes públicas; y refrescar la lista del Hub tras aplicar.

## 7. `feat(hub): pantalla «Sincronizar»`

- **Qué:** entrada en el Hub. Muestra el código en el PC o lo pide en el móvil, enseña el resumen de diferencias (al
  estilo de Gig Sync), resuelve los conflictos uno a uno y aplica. Incluye los botones de exportar e importar de la
  tarea 3.
- **Hecho cuando:** pruebas con `fake_flet` de los estados (sin emparejar, sin cambios, con cambios, con conflictos,
  error de red, versiones distintas). No desborda a 360 px. **Visto por el usuario** con el PC y el móvil reales.
- **JSON:** no.

- **Hecha el 2026-11-16, pendiente de que el usuario la vea:** `modules/sync_ui.py` (ruta `/sync`) y
  `modules/test_sync_ui.py` (33 pruebas, añadidas al CI), más el botón «Sincronizar con otro dispositivo» en el Hub.
  - **Pantallas:** menú (esperar o buscar) → esperar (código en grande, IP y puerto, estado) o buscar
    (dispositivos encontrados, dirección escrita como alternativa, código) → vista previa (qué recibe cada
    dispositivo, lista plegable de cambios y una tarjeta por conflicto con las dos versiones) → resultado.
  - **Conflictos:** «Sincronizar» no se activa hasta elegir una opción en todos; las opciones cambian con el tipo
    (cambiado en los dos lados, borrado contra editado) y, solo para temas, se pueden guardar las dos versiones.
    Hasta pulsar el botón no se cambia nada en ningún dispositivo.
  - **Errores explicados:** código incorrecto, demasiados intentos, otro dispositivo apagado o en otra wifi, versión
    de datos distinta, datos cambiados mientras se decidía (se puede reintentar con los mismos campos).
  - **Exportar e importar** se quedan donde estaban, en la sección «Datos» del Hub, junto al botón nuevo (no se
    han movido para no tocar lo que ya funciona).
  - **Comprobado:** las 33 pruebas contra un servidor de verdad en 127.0.0.1 y la instalación real de
    `data_store` en una carpeta temporal; y un recorrido completo con los controles de Flet 0.25.0 reales, sin
    ventana (menú, búsqueda, conexión, conflicto con «guardar las dos» y resultado).
  - **Visto por el usuario el 2026-11-16 en el PC y en un móvil Android real** (APK de prueba «ArtistOS Spike»):
    se conectan y sincronizan, y el móvil encuentra al PC sin escribir la IP. El primer intento falló porque la
    wifi del PC estaba como red «Pública» (el cortafuegos de Windows solo dejaba entrar a Python en redes
    «Privadas»); al pasarla a «Privada» funcionó. Por eso la pantalla de espera del PC avisa ahora de ello.
    **una VPN estaba conectada** y el usuario confirmó que funciona con la VPN puesta: no hace falta
    desconectarla.
  - **Todavía sin comprobar:** la pantalla de conflictos con datos reales de los dos lados y la sincronización
    en el sentido móvil → PC con datos del móvil. Ver la pantalla en el navegador no fue posible: el modo web
    necesita `flet-web`, que no compila con Python 3.15.

## 8. `feat(sync): audio de los proyectos`

- **Qué:** tras sincronizar los datos, comparar los archivos de audio enlazados a los temas (ruta relativa a
  `MUSIC_DIR` y hash) y copiar los que falten, con progreso y cancelación.
- **Hecho cuando:** pruebas con carpetas temporales: falta en un lado; mismo nombre y contenido distinto (no se pisa:
  se avisa); copia interrumpida que no deja archivos a medias; rutas que intentan salir de `MUSIC_DIR` se rechazan.
  Comprobado en el móvil que el beat copiado suena en LyriCraft.
- **JSON:** no.
- **Hecha el 2026-11-17, pendiente de probar con un beat real:** `modules/sync_files.py` (disco),
  `/files`, `/file/get` y `/file/put` en `sync_net`, `copy_files` en `sync_session` y el bloque «Beats» de la pantalla,
  con `test_sync_files` (25) y `test_sync_beats` (28), ya en el CI.
  - **Qué se copia:** solo el campo `beat_path` de cada tema (el audio), no `daw_path` (son proyectos de DAW enteros,
    con carpetas de muestras: sería otra tarea). Solo extensiones de audio, 1 GiB por archivo como máximo.
  - **Las rutas, a prueba de malicia:** el servidor trata al otro dispositivo como no fiable. Rechaza (400) rutas con
    `..`, absolutas, con unidad, con nombres que Windows prohíbe o sin extensión de audio, y un enlace simbólico no
    puede sacarlas de la carpeta de proyectos. Sin permiso de la sesión no se sube ni se baja nada (401).
  - **No se pisa nada:** si ya existe un archivo con ese nombre y es distinto, no se toca y se avisa («mismo nombre,
    contenido distinto»). Un archivo se escribe a un temporal, se comprueba su tamaño y su SHA-256 y solo entonces se
    renombra: una copia cortada, dañada o cancelada no deja nada a medias, ni en el que recibe ni en el que manda.
  - **Cómo se usa:** tras sincronizar los datos, la pantalla compara los beats en los dos lados, enseña cuántos hay
    que traer y mandar y cuánto ocupan, y ofrece «Copiar beats» con progreso y «Cancelar». Va en los dos sentidos.
    El dispositivo que espera avisa de que está recibiendo y no debe cerrarse hasta que termine.
  - **Un fallo no lo arruina todo:** un archivo que falla no para a los demás; un corte de red o de disco sí.
    Sin espacio (con 64 MB de colchón), no se empieza a descargar.
  - Se probó rompiendo la lógica a propósito (sin validar rutas, pisando archivos, aceptando cualquier extensión,
    sin comprobar el permiso): las pruebas fallan (47, 4, 13 y 1).
  - **Visto por el usuario el 2026-11-17 con beats reales entre el PC y un móvil Android:** se copian y suenan. Una
    prueba involuntaria muy útil: al **bloquearse la pantalla del móvil** a mitad de una copia de más de un minuto,
    Android cortó la red; la pantalla dio error **diciendo qué tema no se había copiado**, lo ya copiado se quedó y
    al repetir se copió el resto, sin conflictos ni archivos a medias. Es justo el comportamiento previsto.
  - **Sin comprobar:** el enlace simbólico (esa prueba se salta en Windows sin permisos; en el CI de Linux sí corre).
  - **Mejora posible:** evitar ese corte manteniendo la pantalla encendida durante la copia (Flet 0.25 no trae
    «wake lock»; haría falta un plugin de Flutter) o reanudar las copias parciales en vez de empezar el archivo.

---

## Después

- Elegir por álbum qué audio se lleva al móvil, si el espacio resulta ser un problema.
- Limpiar las marcas de borrado antiguas (hoy no caducan nunca): decidir cuánto tiempo guardarlas.
- Exportar desde Android (hoy desactivado): copiar al portapapeles, o un plugin de Flutter para compartir archivos.
- Llevar las tracklists al móvil: hoy son locales (viven en `laselecta` y apuntan a la biblioteca, que no viaja).
- Un servidor siempre disponible con la misma lógica de fusión, si alguna vez hace falta sincronizar fuera de casa.
