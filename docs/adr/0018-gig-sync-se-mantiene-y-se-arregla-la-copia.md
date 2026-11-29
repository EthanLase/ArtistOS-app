# 0018. Gig Sync se mantiene; se rehace su forma de copiar

- **Estado:** aceptada e implementada (tareas 2 y 3), probada por el autor con un USB real. El 2026-11-28 se cambió la regla
  de no sobrescribir: ver más abajo
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/usb_copy.py` (la copia), `modules/gig_sync.py` (la pantalla) y sus pruebas

## Contexto

Gig Sync copia una tracklist a un USB o disco. Leyendo el código: decide por el **nombre** del archivo (una copia vieja
o a medias sale como actualizada y no se repite); copia todo a la raíz del destino (dos temas con el mismo nombre de
archivo chocan); salta sin avisar los originales que faltan; y no muestra progreso, no se puede cancelar ni impide lanzar otra
copia a la vez. Hoy casi no se usa, porque no hay bolos.

## Decisión

- **La pantalla se queda como está** y se arregla la copia: comprobar el contenido, no sobrescribir un archivo distinto,
  resolver los nombres repetidos de forma que repetir la copia los reconozca, informar de lo copiado, lo fallido y lo no
  encontrado, con progreso, cancelar y una sola copia a la vez.
- La lógica va en un **módulo propio, sin interfaz y con pruebas**, que servirá igual si la función cambia de sitio.
- Va al principio del backlog: un «verde» falso puede descubrirse en pleno bolo.

### Registro en el destino (2026-11-28)

Al concretar la tarea 2, el autor planteó que quiere **una sola copia de cada tema** en el USB aunque esté en varias
tracklists. Copiando a la raíz y comparando el contenido ya era así, salvo en un caso: si el archivo cambia en el PC (al
editar el género o analizar), la copia anterior ya no es igual y con «no sobrescribir un archivo distinto» habría quedado
`tema.mp3` y `tema (2).mp3`. El nombre y el contenido no bastan para distinguir «versión nueva» de «otro tema».

**Decisión:** el destino lleva un registro (`.artistos-usb.json`) con las copias que hizo ArtistOS. La regla pasa a ser:
**solo se sobrescribe una copia que conste en el registro, que siga exactamente como se dejó y cuyo contenido no necesite
otro original.** Todo lo demás se conserva y la versión nueva entra como «tema (2)».

- Un archivo que ya estaba en el destino no se adopta, aunque sea idéntico: no se puede saber quién lo puso. Incluye las
  copias hechas por el Gig Sync anterior.
- Del original se guarda un hash de su ruta, no la ruta, que puede llevar el nombre del usuario. No es cifrado.
- Hasta que exista el catálogo, un original se reconoce por su ruta: si se mueve **y** cambia, parece nuevo.
- Sin registro (borrado o dañado) se sigue copiando bien, sin actualizar.
- El registro sigue anotando las copias que ningún original usa en ese momento, porque su contenido evita duplicados.

### La pantalla (2026-11-28)

- **«Comprobar»**, además de «Sincronizar»: compara sin escribir, para revisar el USB antes de un bolo, sobre todo tras
  expulsarlo y volver a conectarlo (que es cuando la lectura ya no puede venir de la memoria del sistema).
- Lo comprobado no se recuerda: al volver a la pestaña, el USB puede ser otro.
- Salir de LaSelecta cancela. Seguir en segundo plano pediría un aviso y un estado fuera de la pantalla.
- Si no cabe todo, no se empieza.
- Un original que falta se dice que falta, aunque haya otro archivo con el mismo nombre en `Proyectos/`.

## Alternativas descartadas

- **Sin registro, siempre «tema (2)»:** más simple, pero acumula versiones del mismo tema.
- **Solo avisar de que el nombre está ocupado:** la versión nueva no llegaría al USB sin resolverlo a mano.
- **Una carpeta por tracklist:** duplicaría los temas compartidos.

- **Convertirlo en un botón «Copiar a USB» de cada tracklist** (fue la primera recomendación): al compararlo bien, las
  correcciones importantes caben en las dos opciones; esta solo ganaba en orden de la interfaz, y obligaba a rehacer una
  pantalla sin bolos que digan qué hace falta.
- **Ampliar la pestaña** para preparar bolos (estado de varios discos, etc.): el mayor coste, sin uso que lo guíe.

## Consecuencias

- Sigue habiendo una pestaña y un selector de tracklist aparte.
- Comprobar el contenido es más lento que mirar el nombre, sobre todo en un USB lento: la pantalla tiene que distinguir
  «sin comprobar» de «copiado».
- Dejar la lista en el destino es una función nueva y queda para después. **Adelantada el 2026-11-29:**
  [ADR 0022](0022-listas-de-gig-sync.md).
- Probado con un USB real en PC; no consta una desconexión a mitad de copia, que solo está simulada.
- Releer lo copiado puede leerlo de la memoria del sistema: no garantiza que el USB lo haya guardado.
- En el destino aparece un archivo más, el registro.
