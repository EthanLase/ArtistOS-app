# 0020. Un original que falta no se sustituye: lo confirma el usuario

- **Estado:** aceptada e implementada; el autor la probó en PC mientras se construía y la última versión le funciona (2026-11-28)
- **Fecha:** 2026-11-28
- **Código relacionado:** `modules/relocate.py` (búsqueda y diálogos), `modules/tracklists.py` (el cambio de ruta) y sus
  pruebas

## Contexto

Al probar Gig Sync con un USB real, el autor echó en falta poder decirle a la app dónde está un original que una
tracklist no encuentra. Además, las dos pantallas no se ponían de acuerdo: Tracklist usaba `ds.resolve_path`, que como
último recurso toma **cualquier archivo de `Proyectos/` con el mismo nombre** (y así lo reproducía y lo exportaba),
mientras Gig Sync lo daba por perdido (ADR 0018). El catálogo, que reconocerá los archivos movidos por su huella
(ADR 0012), todavía no existe.

## Decisión

- **«Buscar archivo»** en cada original que falta, en Tracklist y en Gig Sync, solo en escritorio.
- **Nada se guarda solo.** De uno en uno tampoco se elige solo, ni con un único candidato: se enseñan los archivos con
  el mismo nombre de `Proyectos/` y de la carpeta de la biblioteca, se puede elegir cualquier otro y siempre se confirma
  viendo la ruta antigua y la nueva.
- **«Buscar todos los que faltan»** (añadido el mismo día): al probar la primera versión, el autor la encontró lenta y
  poco útil con muchas canciones. Busca **en un solo recorrido** los originales que faltan en todas las tracklists y los
  enseña en una pantalla de revisión, con la opción de buscar también en otra carpeta (otro disco), que no cambia la de
  la biblioteca. **Viene marcado solo lo que no ofrece dudas:** una única coincidencia, que no dispute otro original
  con el mismo nombre y que no deje el archivo repetido en una lista. Lo demás lo decide el usuario. No cambia nada
  hasta «Aplicar», que es la confirmación, y lo que el usuario haya marcado o quitado se respeta al ampliar la búsqueda.
- **En la revisión, cada original tiene «Elegir archivo…»** (también los que no aparecen). Al probar «Buscar en otra
  carpeta…», el autor vio que el selector de carpetas de Windows no enseña los archivos, así que no podía saber si su
  tema estaba ahí; en Flet 0.25.0 ese selector solo admite el título y la carpeta inicial. El selector de archivos sí
  los enseña y deja elegir un tema renombrado. Lo elegido queda marcado y se aplica con el resto. Además, por cada
  carpeta añadida se dice cuántos originales aparecen en ella por su nombre, aunque sean cero.
- **Tracklist deja de buscar por nombre:** las dos pantallas usan la misma regla. Las rutas antiguas que contienen
  `/Proyectos/` se siguen reconociendo.
- La ruta cambia en **todas** las tracklists que usaban ese original.
- **Con el mismo nombre de archivo** (sin mirar mayúsculas), las entradas conservan sus datos y el análisis guardado pasa
  también a la ruta nueva. **Con otro nombre** no se hereda nada: los datos se leen del archivo elegido.
- Si el archivo elegido ya estaba en una de esas listas, se avisa antes. No se borra ninguna entrada.
- No se mueve, renombra ni modifica ningún archivo. No cambia `schema_version`: las tracklists son datos del dispositivo.

## Alternativas descartadas

- **Añadir el botón y dejar Tracklist como estaba:** no rompe nada de lo que hoy suena, pero Tracklist podría seguir
  reproduciendo o exportando otro tema y las dos pantallas seguirían sin coincidir.
- **Aceptar sin preguntar el único archivo con el mismo nombre:** el nombre no dice que sea la misma canción
  (`beat.mp3`, `intro.mp3`). En «Buscar todos» viene marcado, pero se ve y se confirma antes de guardar.
- **Cambiar el selector de carpetas por «elige una canción de la carpeta»:** enseña los archivos, pero no sirve cuando
  la carpeta de arriba solo tiene subcarpetas, y la canción que se pulsa no tiene por qué ser la que se busca.
- **Un explorador de carpetas propio dentro de la app:** mucho trabajo para repetir lo que ya hace el del sistema.
- **Solo de uno en uno** (la primera versión): con muchas canciones obliga a varios clics y a un recorrido de las
  carpetas por cada una.
- **Pasar `Proyectos/` a `Música\ArtistOS\`, junto a la biblioteca, para buscar ahí:** lo propuso el autor al probarlo.
  No cambia lo que se encuentra ni lo que se tarda, porque ya se buscaba en las dos carpetas. Como forma de ordenar se
  puede valorar aparte: hay que contemplar los proyectos existentes.
- **Esperar al catálogo** (tareas 8 a 10 del backlog de LaSelecta): reconocerá movidos y renombrados por su huella, pero
  hasta entonces habría que quitar el tema de cada lista y volver a añadirlo.

## Consecuencias

- Un tema que hasta ahora sonaba gracias a la búsqueda por nombre aparece como no encontrado hasta que se confirme.
- Con el mismo nombre, la app no puede saber si es el mismo audio: se conservan BPM y tonalidad que podrían no ser los
  suyos. Por eso se pide confirmación.
- «Buscar todos» solo encuentra por nombre: lo renombrado hay que elegirlo a mano, tema a tema, con las mismas reglas
  que de uno en uno (con otro nombre, los datos se leen del archivo).
- Con una biblioteca inventada de 5.000 archivos vacíos en 200 carpetas del disco del PC y 300 originales perdidos, la
  búsqueda conjunta tardó 0,16 s, y la pantalla se montó en 0,39 s **sin contar el dibujo en la ventana**. No dice nada
  de un disco externo, una unidad de red o la música real.
- El registro del USB reconoce por su contenido un original que solo se ha movido. Si además ha cambiado, entra como
  «tema (2)» (ADR 0018).
- Los beats de ControlRoom siguen usando `ds.resolve_path` con la búsqueda por nombre.
- En Android no está: no se ha comprobado que el selector dé una ruta que siga valiendo después.
- El catálogo tendrá su propio enlace manual (tarea 9); los diálogos pueden servirle, el cambio de ruta en el JSON no.
