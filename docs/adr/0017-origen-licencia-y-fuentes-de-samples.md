# 0017. Origen y licencia en la ficha; fuentes de samples reutilizables

- **Estado:** aceptada (diseño; sin código todavía)
- **Fecha:** 2026-11-27
- **Código relacionado:** ninguno todavía. Enlaza con Composer ([controlroom.md](../modulos/controlroom.md))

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
