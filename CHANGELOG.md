# Changelog

Historial de versiones de ArtistOS. Se genera con git-cliff a partir de los commits: no editar a mano.


## 0.11.0 - 2026-12-23

### Funciones nuevas

- **player:** el reproductor usa el audio nativo en Android (c75eda0)
- pantalla «Cargando…» antes de importar las pantallas (7980eee)
- medir cuánto tarda cada tramo del arranque (baf288a)
- **build:** logo y aviso mientras Flet descomprime la app en el primer arranque (9cf932d)
- **ci:** instalador de Windows con Inno Setup en cada Release (47d23e3)
- **laselecta:** botones de la Biblioteca plegados en el móvil y «repetir uno» que no se para (0c5f360)

### Correcciones

- **sync:** la pantalla del móvil no se apaga mientras se sincroniza (ffde29a)
- **ci:** repartir solo el instalador de Windows, sin el .zip (9ebddfe)
- declarar los tipos de GetProcessTimes para medir el arranque en Windows (cf9e8c7)
- **ci:** opciones de ISCC con «-» para que el bash de Git no las convierta en rutas (31f1f46)
- **ci:** instalar unzip antes de Flutter en el build de Windows (ab54ce0)

### Build y CI

- **android:** extensión artistos_audio y plantilla de arranque parcheada (0b708d1)

### Pruebas

- **laselecta:** la prueba del escaneo al abrir espera a que acabe (311cbd8)

### Documentación

- **movil:** la tarea 5 queda probada por el usuario (3113a4b)
- el instalador, probado con la descarga completa (83fd98e)
- tarea 3b probada por el usuario en el móvil y en PC (e3ba823)
- la espera del primer arranque se vio en el .exe, no en el móvil (da5fd1f)
- ADR 0024, reproductor nativo en Android, y tareas para llevarlo al reproductor (1b4923c)
- instalador probado en PC con una VPN; tarea 9 resuelta (3e716b7)
- **release:** anota la 0.10.0 publicada (fe7a045)

## 0.10.0 - 2026-12-13

### Funciones nuevas

- **tracklist:** importar M3U y M3U8 (c8cb004)
- **tracklist:** duplicar una tracklist (00e8b6f)
- **tracklist:** reordenar arrastrando (4524239)
- **library:** fuentes de samples (fe5f769)
- **library:** origen y licencia en la ficha (ba0a07c)
- **library:** usar un beat en un tema (68002ff)

### Correcciones

- **data_store:** el .exe busca la música en Documentos como VS Code (4e5c51f)

### Documentación

- **tracklist:** la tarea 20, probada en PC (31bbbf6)
- **tracklist:** la tarea 19, probada en PC (c44d589)
- **tracklist:** la tarea 18, probada en PC (a2ebfa3)
- Claude mueve la copia local del usuario al abrir y fusionar PR (f7df65c)
- **library:** la tarea 15, probada y fusionada (7fadee3)
- **estado:** sin referencia a una sección que no habla de firmar (3e04471)
- **estado:** pista de una VPN en el fallo del primer arranque (9d86829)
- **release:** aviso del primer arranque en Windows y tarea para investigarlo (6bee6a8)
- **release:** anota la 0.9.0 publicada (a1c81b5)

### Mantenimiento

- **laselecta:** el tipo Beat se lee una vez por carga, no en cada fila (b226ecd)

## 0.9.0 - 2026-12-06

### Funciones nuevas

- **library:** ficha y escritura a petición (ccb80ce)
- **library:** selección múltiple (3531cbe)
- **library:** filtros en columnas y ordenar por tipo (ab9350a)
- **library:** tipos y etiquetas en pantalla, con sus filtros (613a924)
- **library:** tipos y etiquetas en el catálogo y sus filtros (0ecff38)
- **library:** lista con búsqueda y filtros (6af7791)

### Correcciones

- **player:** un solo aviso por sesión para que la barra no se congele (a71fad0)

### Pruebas

- **live_lists:** esperar a que acabe el escaneo antes de cada prueba (d3e8aca)

### Documentación

- **library:** la tarea 14, probada y fusionada (3d7946d)
- **release:** anota la 0.8.0 publicada (5545914)

## 0.8.0 - 2026-12-04

### Funciones nuevas

- **laselecta:** la app pasa a usar el catálogo (344535c)
- **catalog:** tracklists en el catálogo e importación única del JSON (a6d8284)
- **catalog:** relocalizar archivos movidos o renombrados por su huella (ee0e2a4)
- **catalog:** carpetas, escaneo y huella (68e4997)
- **catalog:** copia de seguridad, exportación e importación (e04ff7c)
- **catalog:** base SQLite con esquema versionado (8d33a4d)
- **laselecta:** elegir la carpeta de la biblioteca en Android (5e11702)
- **laselecta:** Descargas, la última pestaña; se abre en Biblioteca (b8c7f2f)
- **gigsync:** listas para Serato y M3U8 en el USB (58be18a)

### Correcciones

- **catalog:** el escaneo cuenta como en marcha hasta acabar su aviso final (441ff6a)
- **player:** la duración de la barra se pregunta al audio tras cambiar de tema (71d78a5)
- **player:** un tema que se queda en 0:00 tras saltar vuelve a sonar (c37be0a)
- **player:** un solo audio por sesión; cada tema cambia su src (7b1d1de)
- **player:** saltar temas muy deprisa ya no crea un audio por salto (55322d2)
- **laselecta:** salir de la vista justo al arrancar un escaneo lo cancela (1a720b3)
- **laselecta:** un escaneo por vista, sin perder el de una descarga (cf0a7db)
- **laselecta:** una descarga durante un escaneo se ve al terminar (24c0e6c)
- **ui:** en Windows, las carpetas se abren con el Explorador (209a329)
- **downloads:** una canción que falla ya no corta la lista (cf0a67e)
- **downloads:** volver a enseñar cómo va la descarga (36f40ba)
- **downloads:** no dar por completa una lista que se queda en un vídeo (bf61668)
- **downloads:** «Cancelar» funciona y vuelve «Carpeta de salida» (aa4b15f)
- **serato:** exportar sin pisar listas, una parte por disco (43ffab0)
- **laselecta:** las listas aguantan repintados a la vez (c2f289f)
- **sync:** leer el mensaje antes de contestar un rechazo (71ed162)

### Pruebas

- **laselecta:** sin permiso, se mira solo la carpeta de la prueba (b5aac5e)
- **catalog:** la ruta de un archivo que falta se compara tal cual, también en Linux (12fab19)
- **catalog:** la prueba de etiquetas editadas no depende de mutagen (7dda594)
- **laselecta:** quitar una carrera con el escaneo al abrir (c4266bd)

### Documentación

- **catalog:** el autor prueba Ajustes en el PC (153cf43)
- **catalog:** el autor confirma la regla de las subcarpetas (f63108b)
- **laselecta:** la tarea 7, probada por el autor en PC (0785788)
- **laselecta:** anota la prueba en el móvil de elegir carpeta en Android (f93b03d)
- **claude:** CLAUDE.md corto, skills y hooks del proyecto (1c1f0a1)
- **downloads:** anota la prueba en PC de la lista que sigue tras un fallo (0d7a6d8)
- **downloads:** anota la prueba en PC del avance de la descarga (0a31b83)
- **downloads:** anota la prueba en PC de la lista que se queda en un vídeo (5e7a330)
- **downloads:** anota la prueba en PC de «Cancelar» y la carpeta (8a554df)
- **downloads:** anota la prueba en PC de la tarea 5 (ce8e11f)
- **gigsync:** anota la prueba con USB y en otro ordenador (55fab93)
- **serato:** anota la prueba en PC del reemplazo con copia (81b2e1b)
- **laselecta:** resultados de la tarea 4 y fallo del buscador (46d5422)
- 0.7.0 publicada y prueba de carpeta en Android en la tarea 4 (5089f01)

### Mantenimiento

- **git:** no versionar los permisos locales de Claude Code (12a9901)
- **downloads:** el descargador, en su propio módulo (f03637e)

## 0.7.0 - 2026-11-28

### Funciones nuevas

- **laselecta:** elegir el archivo desde la revisión de «Buscar todos» (4b8d264)
- **laselecta:** buscar originales que faltan, de uno en uno o todos a la vez (5406b7a)
- **usb:** copia verificada en un módulo propio (1147afe)
- **i18n:** base de traducción y «Desconocido» fuera de los datos (9fd4317)
- **hub:** recuadro y reacción al pasar el ratón en mosaicos y botones de icono (f7b3108)
- **tema:** añadir las tipografías de cada modo (OFL) (6706db7)
- **tema:** logotipo por modo, mosaicos sólidos y tipografías por modo (cableado) (a0be32b)
- **tema:** identidad visual en los tres modos (Sesión, Cursor, Cinta) (931c73c)
- **hub:** sincronizar, exportar e importar pasan a la cabecera, junto a Ajustes (e7fcbc7)
- **branding:** icono y pantalla de arranque con el logo Clips (2437a7e)
- **ajustes:** volver a la pantalla de la que venías, no siempre al Hub (072672d)

### Correcciones

- **laselecta:** Gig Sync usa la copia verificada (304dc14)
- **hub:** los mosaicos de módulo vuelven a verse (botón con estilo en vez de Container animado) (329617b)

### Build y CI

- **release:** el lanzamiento manual sube a una Release en borrador (6c055e5)
- **release:** con un tag, los archivos van directos a la Release (ba35bb2)

### Pruebas

- **sync:** esperar de verdad a que el servidor termine una recepción cortada (d9de6c4)

### Documentación

- **laselecta:** diseño de la biblioteca maestra, ADR 0011-0019 y backlog (8bf4ac2)
- poner al día la documentación de la identidad visual (924fc08)
- anotar lo comprobado en PC de la identidad visual (b3d3f30)
- apuntar las ideas aparcadas de rimas y multidioma (bc3ad8e)
- release v0.6.0 publicada y el reintento del APK (c30d2f3)

## 0.6.0 - 2026-11-16

### Funciones nuevas

- **sync:** copiar los beats de los temas entre dispositivos (9826eac)
- **hub:** pantalla Sincronizar (9883345)
- **sync:** transporte por red local, emparejado y protocolo (d3559cd)
- **sync:** comparar y fusionar los datos de dos dispositivos (b4bad2e)
- **data_store:** esquema 2 con fechas de modificación y marcas de borrado (8cc8aa2)
- **hub:** exportar e importar los datos (8016299)
- **data_store:** claves del dispositivo y datos que viajan (ee21ab8)

### Correcciones

- **sync:** avisar en el PC de la red Privada y anotar la prueba real (28c587c)

### Pruebas

- **sync:** la prueba de conexión fallida no depende del puerto 8765 (423cc8d)

### Documentación

- **sync:** probada la copia de beats con dispositivos reales (1c17c5f)
- **sync:** con la VPN conectada también funciona (f0e181f)
- **sync:** completar lo anotado de la tarea 5 (2a246c2)
- **sync:** resultado del prototipo de conexión PC ↔ móvil (f346182)
- **adr:** 0010 sincronización PC ↔ móvil por red local (67b5e09)
- **adr:** 0009 Spotify con candidatos de YouTube (eb64d69)
- **adr:** decisiones del reproductor y del análisis pasan a docs/adr (e9831e2)
- README del portfolio (cc865c6)
- la 0.5.0 funciona en el móvil (8144aac)

## 0.5.0 - 2026-11-15

### Funciones nuevas

- **laselecta:** candidatos de YouTube para enlaces de Spotify (900717d)
- **lyricraft:** modo «Solo letra» y reproductor estrecho reorganizado (b430d1d)
- **lyricraft:** herramientas en un panel plegable (358d5ae)

### Correcciones

- **test:** f-string sin marcadores en test_spotify_match (ba95e34)
- **player:** no tapar el import time con variables locales (f7f36fa)

### Documentación

- teclado en LyriCraft y reproductor en vertical, pendientes (745c392)
- cómo se trabaja ahora con los PR (f2ca0be)
- próximos pasos tras la prueba de la 0.4.0 (f850419)

## 0.4.0 - 2026-11-15

### Funciones nuevas

- **producer:** eliminar desde el menú «⋮» de cada fila del árbol (1982785)
- **producer:** eliminar álbum y carpeta (13683d9)
- **producer:** equipo del proyecto con rol por proyecto (cf074d5)
- **producer:** ficha del proyecto con estado, fecha objetivo y notas (c629ed5)
- **lyricraft:** selector de tema en lista lateral y desplegable en móvil (e33ffd3)
- **data_store:** valores por defecto de la ficha de proyecto e id de tema (d82f8ce)

### Correcciones

- **producer:** elegir el álbum de destino al crear temas y carpetas (57746dc)

### Documentación

- **controlroom:** diseño del módulo, backlog y primeros ADR (0e540dc)
- añade la licencia MIT (2f06994)
- anota la release v0.3.0 con los builds adjuntos (3644d58)

### Mantenimiento

- **hub:** el Hub solo lista proyectos y abre Producer (7e9a12c)
- **controlroom:** contenedor con pestañas Producer y LyriCraft (a2b16a7)

## 0.3.0 - 2026-11-14

### Funciones nuevas

- **data_store:** añade schema_version al JSON y pruebas de la capa de datos (ff57ec4)
- **applog:** registra en un archivo los errores que antes se tragaban (f3929fc)

### Build y CI

- fija el build de Windows a windows-2022 (ef2b8f3)
- añade el build de la app de Windows al workflow de release (6ae68f4)
- añade el build del APK de Android al workflow de release (b27228c)

### Documentación

- anota el build de Windows y la prueba del APK en un móvil real (6fd03c2)
- marca el build del APK como verificado en CI (a771df3)

## 0.2.1 - 2026-11-13

### Funciones nuevas

- **player:** volumen con silencio y modos de repetición; feat(laselecta): análisis de BPM/tonalidad/duración (202bdb6)

### Correcciones

- **laselecta:** quita el listener del reproductor al salir de la vista (522e786)

### Build y CI

- añade versión única en pyproject.toml y release automática por tag (d70f2d7)
- quita spotdl de las dependencias de escritorio (034f1f7)
- fija dependencias con lockfiles y añade instalación desde cero al CI (542313c)
- añade GitHub Actions con ruff y las dos suites en Ubuntu y Windows (6ce6d2c)

### Documentación

- **branding:** añade la exploración de identidad visual y los logos finalistas (9eddf26)
- marca el CI como verificado y actualiza la hoja de ruta (42fba64)
- anota el arreglo del listener de LaSelecta (551d935)
- aclara que el CI aún no se ha visto pasar en GitHub (c7f25f4)
- añade objetivo de portfolio DevOps y hoja de ruta a CLAUDE.md (fd5dcfc)
- añade CLAUDE.md; test: aísla las pruebas del JSON real (5be80cc)

### Mantenimiento

- **datos:** deja de versionar artist_os_data.json y añade semilla de ejemplo (d91e6a6)

### Otros cambios

- Versión asociada: v0.1.2 (Nueva funcionalidad de sincronización de directos por Tracklist en LaSelecta). (1821b15)
- Actualización dereproductor unificado (679edfb)
- v0.1.0: Actualización de módulos y estructura base. primera consolidacion de modulos (de1c676)
