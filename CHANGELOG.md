# Changelog

Historial de versiones de ArtistOS. Se genera con git-cliff a partir de los commits: no editar a mano.


## 0.11.0 - 2026-12-23

### Funciones nuevas

- **player:** el reproductor usa el audio nativo en Android (b272b11)
- pantalla «Cargando…» antes de importar las pantallas (2b5ac0e)
- medir cuánto tarda cada tramo del arranque (4ac3e0b)
- **build:** logo y aviso mientras Flet descomprime la app en el primer arranque (8ed49b6)
- **ci:** instalador de Windows con Inno Setup en cada Release (8665314)
- **laselecta:** botones de la Biblioteca plegados en el móvil y «repetir uno» que no se para (f0dd6cd)

### Correcciones

- **sync:** la pantalla del móvil no se apaga mientras se sincroniza (1c15700)
- **ci:** repartir solo el instalador de Windows, sin el .zip (c107a57)
- declarar los tipos de GetProcessTimes para medir el arranque en Windows (6c60840)
- **ci:** opciones de ISCC con «-» para que el bash de Git no las convierta en rutas (e8f7700)
- **ci:** instalar unzip antes de Flutter en el build de Windows (20ccb66)

### Build y CI

- **android:** extensión artistos_audio y plantilla de arranque parcheada (8413ea9)

### Pruebas

- **laselecta:** la prueba del escaneo al abrir espera a que acabe (45db8b7)

### Documentación

- **movil:** la tarea 5 queda probada por el usuario (cb22276)
- el instalador, probado con la descarga completa (0a39a75)
- tarea 3b probada por el usuario en el móvil y en PC (2e9072e)
- la espera del primer arranque se vio en el .exe, no en el móvil (3d1167e)
- ADR 0024, reproductor nativo en Android, y tareas para llevarlo al reproductor (1d060ad)
- instalador probado en PC con una VPN; tarea 9 resuelta (33d1d7a)
- **release:** anota la 0.10.0 publicada (996867b)

## 0.10.0 - 2026-12-13

### Funciones nuevas

- **tracklist:** importar M3U y M3U8 (0932f9a)
- **tracklist:** duplicar una tracklist (6129556)
- **tracklist:** reordenar arrastrando (01bdcc7)
- **library:** fuentes de samples (f7670cf)
- **library:** origen y licencia en la ficha (1df8a75)
- **library:** usar un beat en un tema (a5e509e)

### Correcciones

- **data_store:** el .exe busca la música en Documentos como VS Code (641be90)

### Documentación

- **tracklist:** la tarea 20, probada en PC (91553e3)
- **tracklist:** la tarea 19, probada en PC (678e13e)
- **tracklist:** la tarea 18, probada en PC (099e8a4)
- Claude mueve la copia local del usuario al abrir y fusionar PR (772a873)
- **library:** la tarea 15, probada y fusionada (1fa487a)
- **estado:** sin referencia a una sección que no habla de firmar (86fea88)
- **estado:** pista de una VPN en el fallo del primer arranque (eaca93e)
- **release:** aviso del primer arranque en Windows y tarea para investigarlo (09c3fa9)
- **release:** anota la 0.9.0 publicada (f9d0e33)

### Mantenimiento

- **laselecta:** el tipo Beat se lee una vez por carga, no en cada fila (63726c9)

## 0.9.0 - 2026-12-06

### Funciones nuevas

- **library:** ficha y escritura a petición (73be039)
- **library:** selección múltiple (d420e09)
- **library:** filtros en columnas y ordenar por tipo (c381d90)
- **library:** tipos y etiquetas en pantalla, con sus filtros (2d14048)
- **library:** tipos y etiquetas en el catálogo y sus filtros (906afda)
- **library:** lista con búsqueda y filtros (b5fe72f)

### Correcciones

- **player:** un solo aviso por sesión para que la barra no se congele (c183c07)

### Pruebas

- **live_lists:** esperar a que acabe el escaneo antes de cada prueba (f4ace67)

### Documentación

- **library:** la tarea 14, probada y fusionada (792d71d)
- **release:** anota la 0.8.0 publicada (5a28527)

## 0.8.0 - 2026-12-04

### Funciones nuevas

- **laselecta:** la app pasa a usar el catálogo (f4fd3fb)
- **catalog:** tracklists en el catálogo e importación única del JSON (2884222)
- **catalog:** relocalizar archivos movidos o renombrados por su huella (fce47ec)
- **catalog:** carpetas, escaneo y huella (e5336e9)
- **catalog:** copia de seguridad, exportación e importación (a492bc2)
- **catalog:** base SQLite con esquema versionado (5b930ea)
- **laselecta:** elegir la carpeta de la biblioteca en Android (87c177e)
- **laselecta:** Descargas, la última pestaña; se abre en Biblioteca (8172319)
- **gigsync:** listas para Serato y M3U8 en el USB (0c2d3bd)

### Correcciones

- **catalog:** el escaneo cuenta como en marcha hasta acabar su aviso final (b34ba3a)
- **player:** la duración de la barra se pregunta al audio tras cambiar de tema (677aace)
- **player:** un tema que se queda en 0:00 tras saltar vuelve a sonar (3a10181)
- **player:** un solo audio por sesión; cada tema cambia su src (1fe26b3)
- **player:** saltar temas muy deprisa ya no crea un audio por salto (7668cad)
- **laselecta:** salir de la vista justo al arrancar un escaneo lo cancela (2761c63)
- **laselecta:** un escaneo por vista, sin perder el de una descarga (1651317)
- **laselecta:** una descarga durante un escaneo se ve al terminar (5d9b593)
- **ui:** en Windows, las carpetas se abren con el Explorador (5beac85)
- **downloads:** una canción que falla ya no corta la lista (2195c07)
- **downloads:** volver a enseñar cómo va la descarga (04dd147)
- **downloads:** no dar por completa una lista que se queda en un vídeo (d38099c)
- **downloads:** «Cancelar» funciona y vuelve «Carpeta de salida» (84ed733)
- **serato:** exportar sin pisar listas, una parte por disco (44308c1)
- **laselecta:** las listas aguantan repintados a la vez (e3e439d)
- **sync:** leer el mensaje antes de contestar un rechazo (1824b76)

### Pruebas

- **laselecta:** sin permiso, se mira solo la carpeta de la prueba (e00c496)
- **catalog:** la ruta de un archivo que falta se compara tal cual, también en Linux (4b9bf98)
- **catalog:** la prueba de etiquetas editadas no depende de mutagen (6f4e9d1)
- **laselecta:** quitar una carrera con el escaneo al abrir (1d6f615)

### Documentación

- **catalog:** el autor prueba Ajustes en el PC (2168d31)
- **catalog:** el autor confirma la regla de las subcarpetas (07d34e8)
- **laselecta:** la tarea 7, probada por el autor en PC (a52f76b)
- **laselecta:** anota la prueba en el móvil de elegir carpeta en Android (a5c042c)
- **claude:** CLAUDE.md corto, skills y hooks del proyecto (0d7925b)
- **downloads:** anota la prueba en PC de la lista que sigue tras un fallo (3b383c5)
- **downloads:** anota la prueba en PC del avance de la descarga (68070b9)
- **downloads:** anota la prueba en PC de la lista que se queda en un vídeo (4c73d34)
- **downloads:** anota la prueba en PC de «Cancelar» y la carpeta (b605e54)
- **downloads:** anota la prueba en PC de la tarea 5 (9be39ad)
- **gigsync:** anota la prueba con USB y en otro ordenador (a2f1543)
- **serato:** anota la prueba en PC del reemplazo con copia (c933274)
- **laselecta:** resultados de la tarea 4 y fallo del buscador (ed08c76)
- 0.7.0 publicada y prueba de carpeta en Android en la tarea 4 (97356ff)

### Mantenimiento

- **git:** no versionar los permisos locales de Claude Code (b7400b8)
- **downloads:** el descargador, en su propio módulo (f592d74)

## 0.7.0 - 2026-11-28

### Funciones nuevas

- **laselecta:** elegir el archivo desde la revisión de «Buscar todos» (07b86df)
- **laselecta:** buscar originales que faltan, de uno en uno o todos a la vez (484fa33)
- **usb:** copia verificada en un módulo propio (e783927)
- **i18n:** base de traducción y «Desconocido» fuera de los datos (5b206ce)
- **hub:** recuadro y reacción al pasar el ratón en mosaicos y botones de icono (7c02955)
- **tema:** añadir las tipografías de cada modo (OFL) (a2c0b03)
- **tema:** logotipo por modo, mosaicos sólidos y tipografías por modo (cableado) (6d8d5bc)
- **tema:** identidad visual en los tres modos (Sesión, Cursor, Cinta) (8b0eefb)
- **hub:** sincronizar, exportar e importar pasan a la cabecera, junto a Ajustes (bb96bf2)
- **branding:** icono y pantalla de arranque con el logo Clips (5d9703e)
- **ajustes:** volver a la pantalla de la que venías, no siempre al Hub (26e0f94)

### Correcciones

- **laselecta:** Gig Sync usa la copia verificada (7ff43fb)
- **hub:** los mosaicos de módulo vuelven a verse (botón con estilo en vez de Container animado) (904b97b)

### Build y CI

- **release:** el lanzamiento manual sube a una Release en borrador (9e964cc)
- **release:** con un tag, los archivos van directos a la Release (ea002a5)

### Pruebas

- **sync:** esperar de verdad a que el servidor termine una recepción cortada (7428422)

### Documentación

- **laselecta:** diseño de la biblioteca maestra, ADR 0011-0019 y backlog (ff27412)
- poner al día la documentación de la identidad visual (7472984)
- anotar lo comprobado en PC de la identidad visual (c1335ca)
- apuntar las ideas aparcadas de rimas y multidioma (0063e7d)
- release v0.6.0 publicada y el reintento del APK (3226910)

## 0.6.0 - 2026-11-16

### Funciones nuevas

- **sync:** copiar los beats de los temas entre dispositivos (16f25d0)
- **hub:** pantalla Sincronizar (35b44e6)
- **sync:** transporte por red local, emparejado y protocolo (df283de)
- **sync:** comparar y fusionar los datos de dos dispositivos (9b1f7e5)
- **data_store:** esquema 2 con fechas de modificación y marcas de borrado (8859dea)
- **hub:** exportar e importar los datos (d937a93)
- **data_store:** claves del dispositivo y datos que viajan (e4d165a)

### Correcciones

- **sync:** avisar en el PC de la red Privada y anotar la prueba real (92486dc)

### Pruebas

- **sync:** la prueba de conexión fallida no depende del puerto 8765 (4dff0c3)

### Documentación

- **sync:** probada la copia de beats con dispositivos reales (8336fcd)
- **sync:** con la VPN conectada también funciona (dacb176)
- **sync:** completar lo anotado de la tarea 5 (df88822)
- **sync:** resultado del prototipo de conexión PC ↔ móvil (37e64ff)
- **adr:** 0010 sincronización PC ↔ móvil por red local (46cd472)
- **adr:** 0009 Spotify con candidatos de YouTube (0d6ff97)
- **adr:** decisiones del reproductor y del análisis pasan a docs/adr (21f0127)
- README del portfolio (5018edf)
- la 0.5.0 funciona en el móvil (fc3ff02)

## 0.5.0 - 2026-11-15

### Funciones nuevas

- **laselecta:** candidatos de YouTube para enlaces de Spotify (3afc920)
- **lyricraft:** modo «Solo letra» y reproductor estrecho reorganizado (1a69258)
- **lyricraft:** herramientas en un panel plegable (44001eb)

### Correcciones

- **test:** f-string sin marcadores en test_spotify_match (7ceca3c)
- **player:** no tapar el import time con variables locales (38f2c06)

### Documentación

- teclado en LyriCraft y reproductor en vertical, pendientes (e5fc600)
- cómo se trabaja ahora con los PR (4732abc)
- próximos pasos tras la prueba de la 0.4.0 (7b96bd0)

## 0.4.0 - 2026-11-15

### Funciones nuevas

- **producer:** eliminar desde el menú «⋮» de cada fila del árbol (834ab23)
- **producer:** eliminar álbum y carpeta (514c8cb)
- **producer:** equipo del proyecto con rol por proyecto (aaa1a43)
- **producer:** ficha del proyecto con estado, fecha objetivo y notas (4c841a9)
- **lyricraft:** selector de tema en lista lateral y desplegable en móvil (28c993a)
- **data_store:** valores por defecto de la ficha de proyecto e id de tema (43fceee)

### Correcciones

- **producer:** elegir el álbum de destino al crear temas y carpetas (20df15a)

### Documentación

- **controlroom:** diseño del módulo, backlog y primeros ADR (efe42f3)
- añade la licencia MIT (f92f6c0)
- anota la release v0.3.0 con los builds adjuntos (36bcf79)

### Mantenimiento

- **hub:** el Hub solo lista proyectos y abre Producer (dedd252)
- **controlroom:** contenedor con pestañas Producer y LyriCraft (83f90a4)

## 0.3.0 - 2026-11-14

### Funciones nuevas

- **data_store:** añade schema_version al JSON y pruebas de la capa de datos (bf9b857)
- **applog:** registra en un archivo los errores que antes se tragaban (e2910d8)

### Build y CI

- fija el build de Windows a windows-2022 (74ae455)
- añade el build de la app de Windows al workflow de release (546fe60)
- añade el build del APK de Android al workflow de release (a131bdd)

### Documentación

- anota el build de Windows y la prueba del APK en un móvil real (c7ef512)
- marca el build del APK como verificado en CI (c90652d)

## 0.2.1 - 2026-11-13

### Funciones nuevas

- **player:** volumen con silencio y modos de repetición; feat(laselecta): análisis de BPM/tonalidad/duración (2a806ad)

### Correcciones

- **laselecta:** quita el listener del reproductor al salir de la vista (692f223)

### Build y CI

- añade versión única en pyproject.toml y release automática por tag (d26f39f)
- quita spotdl de las dependencias de escritorio (d2ac674)
- fija dependencias con lockfiles y añade instalación desde cero al CI (93ff77a)
- añade GitHub Actions con ruff y las dos suites en Ubuntu y Windows (cf9c9ab)

### Documentación

- **branding:** añade la exploración de identidad visual y los logos finalistas (dbe53d8)
- marca el CI como verificado y actualiza la hoja de ruta (3f3217b)
- anota el arreglo del listener de LaSelecta (4a33500)
- aclara que el CI aún no se ha visto pasar en GitHub (f6c0995)
- añade objetivo de portfolio DevOps y hoja de ruta a CLAUDE.md (2b40642)
- añade CLAUDE.md; test: aísla las pruebas del JSON real (8d8b7a2)

### Mantenimiento

- **datos:** deja de versionar artist_os_data.json y añade semilla de ejemplo (114e3f2)

### Otros cambios

- Versión asociada: v0.1.2 (Nueva funcionalidad de sincronización de directos por Tracklist en LaSelecta). (966d8a1)
- Actualización dereproductor unificado (9f9bb33)
- v0.1.0: Actualización de módulos y estructura base. primera consolidacion de modulos (8a89612)
