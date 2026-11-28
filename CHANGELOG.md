# Changelog

Historial de versiones de ArtistOS. Se genera con git-cliff a partir de los commits: no editar a mano.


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
