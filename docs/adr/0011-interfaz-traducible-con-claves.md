# 0011. Interfaz traducible: claves de texto desde ahora, traducciones más adelante

- **Estado:** aceptada; la base está implementada (tarea 1 de [laselecta-backlog.md](../modulos/laselecta-backlog.md))
- **Fecha:** 2026-11-27
- **Código relacionado:** `modules/i18n.py`, `modules/test_i18n.py` y `clean_meta` en `modules/tracklists.py`

## Contexto

Se quiere ArtistOS en español, francés e inglés para que la pueda usar más gente. Hoy no hay infraestructura: los textos
están escritos a mano en los módulos. Un recuento automático da **al menos 316** (100 en LaSelecta) y se deja fuera,
entre otros, los mensajes de error de la capa de datos y de la sincronización. Hay además texto visible usado como
lógica: `"Desconocido"` se guarda en las tracklists y el código lo compara para ordenar y para nombrar lo que exporta.

Traducir cuesta parecido ahora que después. Lo que se encarece es volver a abrir pantallas terminadas para sacarles los
textos, y sobre todo el código que no admite traducción.

## Decisión

- **La base se crea ya:** `modules/i18n.py` con `t("clave", …)` y soporte de plurales. De momento, solo diccionario
  español.
- Lo **nuevo o rehecho** de LaSelecta nace con claves. El resto de módulos se migra más adelante.
- Reglas para todo el código nuevo: un texto visible no es una condición ni un dato guardado por defecto; frases
  completas con huecos; plurales bien resueltos; margen en botones y filas.
- `"Desconocido"` deja de ser un dato: se guarda vacío y se muestra traducido. Lo ya guardado se trata como vacío.
- El idioma será preferencia del dispositivo (`LOCAL_KEYS`) cuando haya más de uno. No hay selector hasta entonces.

### Concretado al implementarla (2026-11-28)

- Se importa el módulo y se llama `i18n.t("clave")`: en LaSelecta y en las tracklists `t` es la variable de cada tema,
  así que importar la función suelta la habría tapado.
- La clave se escribe literal. A cambio, una prueba lee el código y comprueba la clave y sus huecos sin ejecutarlo.
- Una clave o un hueco que falten no cierran la app: se anotan en el registro.
- En el CSV, el artista y el álbum desconocidos quedan **vacíos**: es un archivo de datos y otro programa tomaría la
  palabra por un nombre. El buscador, por lo mismo, ya no encuentra «desconocido».
- La regla del plural es la del español; con más idiomas tendrá que depender de cada uno (en francés el 0 es singular).

## Alternativas descartadas

- **Seguir solo en español y migrar al final** (fue la primera recomendación, antes de saber que los otros idiomas se
  quieren de verdad): obligaría a revisar otra vez todo lo que se rediseñe a partir de ahora.
- **Los tres idiomas antes del rediseño:** varios PR antes de empezar y tres textos que mantener mientras las pantallas
  cambian.

## Consecuencias

- Hasta migrar el resto conviven dos formas de escribir textos.
- El CI puede comprobar que cada clave usada existe y, cuando haya más idiomas, que todos tienen las mismas.
- Queda cambiada la idea de partida de un proyecto solo para su autor: ahora se contemplan otros usuarios.
