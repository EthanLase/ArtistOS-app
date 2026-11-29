# 0022. Gig Sync puede dejar en el destino las listas para Serato y otros programas

- **Estado:** aceptada e implementada; probada por el autor con un USB, también en otro ordenador (ver «Lo probado»)
- **Fecha:** 2026-11-29
- **Código relacionado:** `modules/gig_lists.py` (las listas, sin interfaz), `modules/gig_sync.py` (la casilla y los
  avisos), `modules/test_gig_lists.py` y `modules/test_gig_sync.py`

## Contexto

Gig Sync copiaba la música al USB sin ninguna lista: en el programa de DJ había que volver a montar la tracklist. El
diseño lo dejaba para «Después»; el autor preguntó si podía dejar también la lista para Serato y lo adelantó, tras
arreglar la exportación desde Tracklist ([ADR 0021](0021-exportar-a-serato-sin-pisar-listas.md)).

## Decisión

- **Una casilla**, desmarcada al principio y recordada en cada equipo: «Crear también las listas para Serato y otros
  programas».
- **Serato:** `ArtistOS - <tracklist>.crate` en `_Serato_\Subcrates` de la **raíz del disco**, aunque el destino sea una
  carpeta. El prefijo evita que Serato la junte con una lista del mismo nombre que haya en otro disco.
- **Otros programas:** un M3U8 con rutas relativas en `ArtistOS-listas`, dentro del destino.
- Las dos apuntan a **las copias**, con su nombre final (también «tema (2)») y en el orden de la tracklist.
- **Solo al sincronizar.** «Comprobar» no escribe nada. Si la copia se cancela o se detiene (disco desconectado o
  lleno), las listas no se tocan. Si solo falla algún tema, las listas salen sin él y se dice cuántos faltan.
- **Solo en Windows** y en un disco que no sea el del sistema ni una ruta de red; si no, la casilla sale desactivada con
  el motivo.
- **Solo se actualiza una lista que ArtistOS escribió para esa misma tracklist y que sigue igual:** en Serato, las
  mismas canciones en el mismo orden; en el M3U8, el mismo archivo byte a byte. Si no, se crea «(2)» y la otra se
  queda como está. Si ya hay una idéntica a la que se iba a escribir, no se escribe nada.
- Al actualizar un `.crate` **no se pregunta, pero antes se copia** en `_Serato_\ArtistOS-copias`: así no se pierden las
  columnas que Serato le haya añadido. El M3U8 no se copia: solo se actualiza si está exactamente como se escribió.
- Lo escrito se apunta en `ArtistOS-listas\registro.json` (nombre, tracklist y huella; sin rutas). Va **aparte del
  registro de copias** (`.artistos-usb.json`) porque la versión 0.7.0, al reescribir ese, borraría los datos nuevos. Sin
  registro, dañado o de una versión más nueva, no se pisa nada.

## Lo probado

El autor dijo el 2026-11-29 que las pruebas con el USB habían ido bien y que, incluso en otro ordenador, Serato
reconocía las tracklists. No detalló los pasos, la edición ni la versión de Serato, ni si revisó el orden o reprodujo
las canciones. No consta por separado que probara la actualización con su copia, la creación de «(2)» ni la casilla
desactivada.

## Alternativas descartadas

- **Preguntar antes de actualizar, como en Tracklist:** aquí se reemplaza solo lo que escribió ArtistOS sin cambios, y
  preguntaría en casi cada sincronización.
- **Reconocer las suyas por el prefijo:** una lista suya retocada en Serato se perdería.
- **Siempre «(2)»:** acumularía listas.
- **Dos casillas, una por formato:** más interfaz sin un caso que la pida. El M3U8 no molesta si no se usa.
- **Un CSV:** de momento no; no lo importa ningún programa de DJ de los que se manejan aquí.

## Consecuencias

- **Sin comprobar:** un disco que nunca haya usado Serato; que algún programa lea el M3U8; macOS.
- Una carpeta de red con letra de unidad asignada no se distingue de un disco: la casilla quedaría activada.
- Si se renombra una tracklist, aparecen listas nuevas y las anteriores se quedan.
- No se toca la base de datos de Serato. Si Serato está abierto puede reescribir sus listas: la pantalla pide cerrarlo.
- En el destino aparecen la carpeta `ArtistOS-listas` y, en la raíz del disco, `_Serato_` si no existía.
- Las copias de `ArtistOS-copias` no se borran solas.
