# 0017. Origen y licencia en la ficha; fuentes de samples reutilizables

- **Estado:** aceptada; la ficha implementada el 2026-12-06 (tarea 16 de LaSelecta) y las fuentes de samples el mismo día
  (tarea 17)
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/catalog.py`, `modules/library_sheet.py`, `modules/library_samples.py`. Enlaza con
  Composer ([controlroom.md](../modulos/controlroom.md))

## Contexto

Saber de dónde viene cada beat y con qué licencia es útil antes de publicar. A quien samplea le sirve además apuntar de
dónde sale cada sample, y una misma fuente (un disco, un pack) se usa en varios beats.

## Decisión

- La **ficha** guarda origen, tipo de licencia, notas y justificante.
- Una **fuente de sample** es un registro propio (obra o pack, artista, de dónde se consiguió, condiciones si es un
  pack) que se enlaza a las fichas que la usan.
- Cada **uso** guarda el fragmento, el estado del permiso y su justificante. El permiso va en el uso porque una
  autorización puede valer para un beat y no para otro.
- Todo es opcional. Se puede filtrar por estado del permiso.
- **La app lleva un registro; no confirma que un permiso sea válido.**

## Alternativas descartadas

- **Texto libre:** no permite filtrar, por ejemplo, los permisos pendientes.
- **Campos ordenados por beat, sin fuentes compartidas:** una fuente usada tres veces se escribe tres veces, y juntar
  después entradas escritas de formas distintas es difícil.

## Consecuencias

- Hay que poder crear, buscar y enlazar fuentes: más interfaz.
- Son datos escritos a mano que no se recuperan reescaneando: la copia de seguridad y la exportación del catálogo
  (ADR 0014) tienen que incluirlos.
- Las listas de tipos de licencia y estados se deciden al implementarlo.

## Anotación (2026-12-06, tarea 16)

- Esquema 5 del catálogo: `origin`, `license_type`, `license_notes`, `license_file` y `license_url` en `tracks`, texto
  con `''` por defecto. Se cambian con `catalog.set_license`; la pantalla, en `library_sheet.py`.
- **Tipos de licencia** (decisión del usuario), lista fija en `catalog.LICENSE_TYPES`: `own` (propio), `exclusive`,
  `lease` (no exclusiva), `free_credit` (gratis con crédito), `non_commercial`, `royalty_free` (libre de derechos),
  `commission` (encargo o colaboración) y `other`. Se guarda la clave y la interfaz la traduce; los límites de cada
  lease van en las notas. Descartado que el usuario pueda crear tipos de licencia, como los tipos de ficha: más
  interfaz y peor para filtrar.
- **El justificante son dos campos** (decisión del usuario): un archivo de este dispositivo (el PDF de la licencia) y
  un enlace (la página del pedido). Descartados un solo campo que admita los dos (solo cabe uno) y solo enlace (un PDF
  que solo está en disco no se podría apuntar). El enlace solo admite http(s): otro esquema podría abrir cualquier
  cosa. La ruta del archivo vale solo en este equipo (el catálogo no se sincroniza, ADR 0015).
- No cuentan como etiquetas escritas a mano (`manual_fields`): el escaneo no los toca y `tag_writer` nunca los
  escribe. `removal_impact` sí los cuenta como datos que se pierden al quitar una carpeta.

## Anotación (2026-12-06, tarea 17)

- Esquema 6 del catálogo: `sample_sources` (obra o pack, artista, de dónde salió, condiciones) y `sample_uses`
  (ficha, fuente, fragmento, permiso, justificante). La lógica, en `catalog.py`; la pantalla, en `library_samples.py`.
- **Estados del permiso** (decisión del usuario), lista fija en `catalog.PERMISSION_STATES`: `not_needed` (no hace
  falta), `pending`, `granted` (concedido) y `denied`. Vacío = «Sin indicar».
- **Versión mínima** (decisión del usuario: poca importancia a este nivel de la app): el justificante del uso es un solo
  campo de texto, enlace o nota, sin selector de archivos. Una fuente necesita al menos título o artista.
- Borrar una fuente borra sus usos; la pantalla avisa antes con cuántos son.
