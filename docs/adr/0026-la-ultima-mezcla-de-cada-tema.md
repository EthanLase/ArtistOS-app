# 0026. Cada tema guarda solo su última mezcla

- **Estado:** aceptada al fusionar su PR
- **Fecha:** 2026-12-23
- **Código relacionado:** `modules/lyricraft.py`, `modules/beat_use.py` (`copy_into`), `modules/library_ops.py`,
  `modules/sync_files.py`

## Contexto

LyriCraft carga y reproduce el beat de cada tema. El autor quiere tener también la mezcla con la voz ya metida, «como la
última versión grabada», y escucharla igual. Una mezcla se exporta muchas veces desde el DAW, a menudo con el mismo nombre.

## Decisión

- Un tema gana `mix_path`, con la misma forma que `beat_path`: ruta relativa a la carpeta de proyectos. Es una clave
  nueva con `""` por defecto: no sube `SCHEMA_VERSION` ni se añade al cargar los datos (como `beat_origin`, ADR 0016).
- Se guarda **solo la última**: cargar otra sustituye el enlace. El archivo anterior se queda en la carpeta del tema.
- El archivo se copia a la carpeta del tema **sin pisar nada** (`beat_use.copy_into`: «nombre (2).ext»). Si ya está
  dentro de esa carpeta se usa tal cual: al volver a exportar encima desde el DAW, suena la nueva sin cargarla otra vez.
- Si el archivo falta, se avisa. No se busca otro con el mismo nombre (como en el ADR 0020).
- La mezcla viaja con los beats al sincronizar, con las mismas reglas (ADR 0010).

## Alternativas descartadas

- **Historial de versiones con fecha y nota:** pide una lista, otra pantalla y decidir qué se borra. Se puede añadir después.
- **Reutilizar `data_store.import_file`, como el beat:** pisa un archivo con el mismo nombre; una mezcla llamada igual que
  el beat lo borraría.
- **Una sola pista que cambia entre beat y mezcla:** se perdería el beat, que hace falta para seguir escribiendo.

## Consecuencias

- Las mezclas sustituidas ocupan disco hasta que el usuario las borre a mano.
- Una mezcla exportada encima con el mismo nombre no se actualiza en el otro dispositivo si allí ya hay una copia: la
  sincronización avisa del conflicto y no la toca. Cargarla con otro nombre lo evita.
- Con una versión anterior de la app en uno de los dos dispositivos, solo ofrece copiar las mezclas el que tenga la nueva.
