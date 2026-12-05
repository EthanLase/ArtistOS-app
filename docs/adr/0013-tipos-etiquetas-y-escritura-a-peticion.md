# 0013. Tipos editables y etiquetas; los archivos solo se escriben a petición

- **Estado:** aceptada (tipos y etiquetas en el catálogo desde la tarea 12, parte 1; la escritura a petición, en la 14)
- **Fecha:** 2026-11-27
- **Código relacionado:** `write_genre` y `write_analysis` en `modules/laselecta.py`

## Contexto

En la misma biblioteca habrá beats para escribir, temas propios, música para pinchar y samples, que no se usan igual.
Además, hoy la app modifica archivos sin preguntar: escribe el género al editarlo (en cualquier formato que admita
etiquetas) y, en los MP3, el BPM y la tonalidad al analizar.

## Decisión

- Cada ficha tiene un **tipo** (qué es) y las **etiquetas** que se quiera (cómo encontrarla). La misma ficha sirve para
  todos los tipos.
- Tipos propuestos: Beat, Tema propio, Música para pinchar y Sample. Se pueden añadir y renombrar; los iniciales llevan
  una marca interna para que la app los reconozca con cualquier nombre.
- Cada carpeta puede tener un **tipo por defecto**; un reescaneo no deshace cambios hechos a mano.
- Los cambios se guardan **en el catálogo**. En los archivos solo con **«Escribir en los archivos»**, que antes enseña
  qué archivos y campos cambian y avisa de los formatos no admitidos. Tipos y etiquetas propios no se escriben.

## Alternativas descartadas

- **Sin tipos, solo etiquetas:** la app no sabría qué es un beat.
- **Tipos fijos con campos propios:** no todo el mundo encaja y cada tipo añade trabajo.
- **Solo catálogo, sin escribir nunca:** los programas de DJ no recibirían los datos.
- **Escritura automática:** un análisis equivocado o una edición en bloque podría cambiar muchos archivos.

## Consecuencias

- Hay que explicar la diferencia entre tipo y etiqueta.
- La ficha y las etiquetas del archivo pueden no coincidir, y la interfaz tiene que dejarlo claro.
- Cambia el comportamiento actual: editar el género o analizar dejará de tocar el MP3. Hasta la tarea 14, que trae el
  botón, la app sigue como hoy.

## Anotación (2026-12-05, tarea 12 de LaSelecta, parte 1)

- **El tipo por defecto de la carpeta no se copia en las fichas:** una ficha solo guarda tipo si se eligió a mano
  (también «sin tipo» a propósito); si no, tiene el de su carpeta. Así un reescaneo no puede deshacer nada y cambiar
  el tipo de una carpeta mueve solo las fichas que no se tocaron. Descartado copiarlo al escanear: habría que
  distinguir después lo copiado de lo elegido y decidir qué hacer con las fichas ya escaneadas.
- **Los tipos iniciales no se borran**, solo se renombran (y vuelven a su nombre con uno vacío): la app los necesita,
  p. ej. «Beat» para ControlRoom (tarea 15).
- **Borrar un tipo propio en uso:** las fichas que lo tenían a mano vuelven al tipo de su carpeta; las carpetas que lo
  tenían por defecto se quedan sin, y sus fichas también. Antes se enseña cuántas fichas y carpetas lo usan.
