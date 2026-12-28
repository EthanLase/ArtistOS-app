# 0030. Balance solo suma los bolos confirmados

- **Estado:** aceptada al fusionar su PR
- **Fecha:** 2026-12-28
- **Código relacionado:** `data_store.balance_totals` y `finance_status`, `modules/balance.py`, `modules/hub.py`

## Contexto

Balance sumaba el caché y los gastos de todos los bolos, también los cancelados y los pendientes. El beneficio incluía
dinero que no iba a llegar.

## Decisión

- Ingresos, gastos y beneficio cuentan **solo los bolos «Confirmado»**.
- Lo **pendiente** se enseña aparte, como «Por confirmar», sin sumarse.
- Un bolo **cancelado** sigue en la lista, sin caché ni neto («—»), y no suma.
- Un expediente cuyo bolo ya no existe cuenta como confirmado, para no perder dinero ya anotado.
- No se cambia ningún dato guardado: el estado se lee del bolo al calcular.

## Alternativas descartadas

- **Dejarlo como estaba y solo poner el estado al lado:** el total seguiría siendo engañoso.
- **Contar los gastos de los cancelados:** puede ser lo correcto (un tren sin devolución), pero mezcla un gasto sin su
  ingreso y necesita decidir qué gastos no se recuperan. Queda para cuando haga falta.

## Consecuencias

- Los totales **cambian al actualizar** si hay bolos pendientes o cancelados, sin que se haya perdido nada.
- Los gastos no recuperados de un bolo cancelado no aparecen en el beneficio.
