# 0021. La exportación a Serato guarda una parte por disco y no reemplaza sin preguntar

- **Estado:** aceptada, implementada en Tracklist y probada por el autor desde la app en su PC
- **Fecha:** 2026-11-29
- **Código relacionado:** `modules/serato.py` (formato, plan y escritura), `modules/serato_ui.py` (preguntas y avisos),
  `modules/test_serato.py`

## Contexto

Un `.crate` no lleva música: solo rutas relativas a la raíz de **su** disco, sin la letra. Hasta ahora, «Exportar» en
Tracklist metía todas las canciones en un único archivo de la carpeta de Serato del disco principal, con dos fallos
vistos al leer el código:

- Una canción de otro disco quedaba escrita como si estuviera en el principal.
- Si ya había una lista con ese nombre, **se reemplazaba sin preguntar y sin copia**. Podía ser una lista hecha a mano
  en Serato.

## Lo que se ha visto con Serato

En el PC del autor (2026-11-29), leyendo sus carpetas `_Serato_` sin modificarlas:

- Serato escribe las rutas de sus listas igual que ArtistOS.
- Guarda **una parte de la lista en cada disco**, con el mismo nombre y solo las canciones de ese disco; en un USB, en
  `_Serato_\Subcrates` de su raíz.
- Al reescribir una lista le añade bloques propios de columnas y orden de pantalla.

Una lista creada con el código de ArtistOS en la raíz de un USB (8 temas, orden no alfabético, nombres con acentos y
símbolos) se abrió en **Serato DJ Lite** en ese PC: el autor vio los 8 en el mismo orden y la base de Serato del USB no
marcó ninguno como perdido.

Ya con esta decisión implementada, el autor exportó desde la app una lista de 4 canciones, cambió el orden y volvió a
exportarla (2026-11-29): la app preguntó antes de reemplazar y el cambio se hizo. Leyendo después sus archivos, la
copia estaba en `_Serato_\ArtistOS-copias` con las mismas canciones en el orden anterior y las columnas que Serato le
había añadido; la lista nueva tenía el orden cambiado y no quedaban archivos temporales. No consta que probara
«Cancelar» ni cómo muestra Serato la lista reemplazada.

## Decisión

- **Una parte por disco**, con el nombre de la tracklist: en `Música\_Serato_` para el disco principal y en la raíz de
  los demás (se crea la carpeta si falta).
- **Antes de reemplazar, preguntar una sola vez** y **copiar** cada parte anterior en `_Serato_\ArtistOS-copias`, fuera
  de `Subcrates` para que no aparezca como lista. Primero se hacen todas las copias: si una falla, no se reemplaza nada.
  Cada archivo se escribe aparte y se renombra al terminar.
- Si una parte ya tiene **las mismas canciones en el mismo orden**, no se toca, y Serato conserva sus columnas.
- Si en otro disco conectado hay otra parte con ese nombre y la tracklist ya no tiene canciones de ese disco, **no se
  toca**: se avisa de que Serato la juntará.
- Las canciones de **carpetas de red** se quedan fuera, con aviso.
- Si el disco principal no tiene carpeta de Serato, se sigue eligiendo dónde guardar un único archivo, con aviso si las
  canciones son de varios discos.

## Alternativas descartadas

- **Reemplazar sin preguntar** (lo anterior): puede destruir una lista del usuario.
- **Crear siempre «nombre (2)»:** no destruye nada, pero cada vez que se reexporta una tracklist aparecería otra lista
  y habría que limpiar en Serato.
- **Borrar las partes sobrantes de otros discos:** serían la lista «completa» de verdad, pero implica borrar algo que
  puede no ser de ArtistOS.

## Consecuencias

- **Sin comprobar:** una lista exportada desde Tracklist en otro ordenador (las de Gig Sync sí se han visto, ver el
  [ADR 0022](0022-listas-de-gig-sync.md)); un disco que nunca haya usado Serato; en qué orden enseña Serato una lista
  repartida en varios discos (la app avisa de que se compruebe); macOS.
- No se toca la base de datos de Serato.
- Si Serato está abierto, puede volver a escribir sus listas encima: sigue habiendo que cerrarlo antes.
- Las copias no se borran solas.
- La exportación desde Gig Sync, que apunta a las copias del USB, usa este mismo módulo
  ([ADR 0022](0022-listas-de-gig-sync.md)).
