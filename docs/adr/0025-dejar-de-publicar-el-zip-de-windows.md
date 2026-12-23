# 0025. La app de Windows se reparte solo con el instalador, sin `.zip`

- **Estado:** aceptada al fusionar su PR; sustituye la parte del [ADR 0023](0023-instalador-de-windows-con-inno-setup.md) que mantenía el `.zip`
- **Fecha:** 2026-12-23
- **Código relacionado:** trabajo `windows` de `.github/workflows/release.yml`, `.github/notas-problemas-conocidos.md`

## Contexto

El ADR 0023 añadió el instalador para evitar el «no se encontró python312.dll» del primer arranque, pero dejó el `.zip`
como versión portátil. El 2026-12-23 el autor abrió el `.zip` de un borrador de prueba y el error volvió. Visto en su PC:

- Windows registró 4 avisos de `python312.dll` entre las 19:10:11 y las 19:10:33, el último al abrir el `artistos.exe`
  de la carpeta extraída. A las 19:13:23 la misma carpeta ya arrancó.
- El paquete está bien: los 571 archivos están extraídos y el SHA256 de `python312.dll` es el del `.zip`.
- `python312.dll` consta como modificada a las 19:11:10, después de los avisos; el resto de archivos de la raíz, a las
  19:07. Encaja con que otro programa la retuviera, pero **no se ha visto cuál**: ni Defender ni los registros de una VPN
  que se pudieron leer la mencionan.

Con dos archivos de Windows en cada Release es fácil abrir justo el que falla.

## Decisión

- `release.yml` adjunta solo `ArtistOS-…-windows-setup.exe`, en las Releases y en los borradores de prueba.
- Las Releases ya publicadas conservan su `.zip`.

## Alternativas descartadas

- **Mantener el `.zip` con un aviso:** el aviso ya estaba en las notas y no evitó el fallo; los borradores no lo llevan.
- **Renombrarlo a «portable» o meterlo en una subcarpeta:** más claro, pero se seguiría abriendo recién extraído.
- **Firmar los ejecutables:** descartado en el ADR 0023 por coste; no está claro que evite el fallo.

## Consecuencias

- No hay versión portátil. Si hace falta, se recupera del historial de `release.yml`.
- La causa última sigue sin confirmar: el instalador ha arrancado a la primera en el PC del autor, pero son pocas pruebas.
- Una descarga cortada del instalador tampoco se abre (pasó ese mismo día: 42 de 145 MB; con la descarga
  completa, el autor confirmó que funciona). Las notas de cada Release
  explican cómo reconocerla.
