# 0012. La biblioteca es un catálogo: los archivos no se mueven y se reconocen por su huella

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/laselecta.py` (lo que hay hoy). Diseño en [laselecta.md](../modulos/laselecta.md)

## Contexto

LaSelecta muestra hoy una sola carpeta y la relee en cada visita: no hay fichas que duren. Se quiere que sea la
biblioteca maestra del artista, y cada persona ordena sus carpetas a su manera. Además, cuando un archivo de una
tracklist no aparece, no hay forma de volver a localizarlo.

## Decisión

- La app lleva un **catálogo**: el usuario añade las carpetas que quiera y los archivos **se quedan donde están**.
  Organizar es ordenar fichas.
- Cada archivo se identifica además por una **huella del audio**, que no cambia al editar sus etiquetas. Al reescanear,
  un archivo movido o renombrado que coincide sin dudas recupera su ficha.
- Con varias candidatas, la app **pregunta**. Siempre hay enlace manual.
- Las tracklists apuntan a la ficha, así que relocalizar una vez las arregla todas.

## Alternativas descartadas

- **Biblioteca gestionada** (la app copia o mueve la música a su carpeta): duplica espacio o rompe las rutas que usen
  otros programas.
- **Mixta** (catálogo con opción de copiar al importar): dos comportamientos que explicar, programar y probar. Se puede
  ampliar hacia ella más adelante.
- **Reconocer solo por la ruta:** reordenar una carpeta grande obligaría a enlazar a mano archivo por archivo.
- **Escribir un identificador dentro de cada archivo:** modifica la música, no sirve si no se puede escribir en ella y
  otro programa podría borrarlo.

## Consecuencias

- Convertir o volver a exportar un archivo da otro archivo: hay que enlazarlo a mano.
- El primer escaneo cuesta más. **No se ha medido.**
- Cómo se calcula la huella en cada formato **está sin probar**; se decide tras la prueba de la tarea 4, que anotará aquí
  el resultado.
