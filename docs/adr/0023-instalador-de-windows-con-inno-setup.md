# 0023. La app de Windows se reparte con un instalador de Inno Setup

- **Estado:** aceptada e implementada; probada por el autor el 2026-12-14 en su PC, con una VPN activo, una vez. La parte
  de mantener el `.zip` la sustituye el [ADR 0025](0025-dejar-de-publicar-el-zip-de-windows.md)
- **Fecha:** 2026-12-14
- **Código relacionado:** `packaging/windows/artistos.iss`, trabajo `windows` de `.github/workflows/release.yml`

## Contexto

Desde la 0.7.0, el primer `artistos.exe` abierto tras descomprimir el `.zip` se cierra con «no se encontró
python312.dll» (o `0xc0000022`), y el segundo arranca (tarea 9 de la sección 5 de `docs/estado.md`). La DLL está en la
carpeta: Windows no puede abrirla en ese momento. El fallo ocurre antes de que arranque Python, así que no se puede
corregir desde el código de la app. La pista más sólida es del autor: con la protección contra amenazas de una VPN
quitada, abrió a la primera; esa protección analiza los ejecutables y DLL recién descargados o extraídos.

## Decisión

- Cada Release lleva, además del `.zip`, `ArtistOS-vX.Y.Z-windows-setup.exe`, construido en el CI con Inno Setup 6
  (viene en la imagen `windows-2022`) a partir de `build/windows`.
- Instalación por usuario (`PrivilegesRequired=lowest`) en `%LOCALAPPDATA%\Programs\ArtistOS`, sin pedir
  administrador, con acceso en el menú Inicio, icono opcional en el escritorio y desinstalador.
- Los datos no van en la carpeta de instalación (la app usa `FLET_APP_STORAGE_DATA`): actualizar o desinstalar no los
  toca.
- `AppId` fijo: una versión nueva se instala encima de la anterior. No se cambia nunca.
- El `.zip` se mantiene como alternativa portátil.

## Alternativas descartadas

- **Firmar el `.exe`:** un certificado de firma de código cuesta dinero cada año y exige verificar la identidad; además
  no está claro que una firma evite el análisis del antivirus. Se puede añadir después, firmando también el instalador.
- **Seguir solo con el `.zip` y el aviso en las notas:** deja el fallo a cada usuario nuevo, justo cuando se contempla
  que la usen otras personas (ADR 0011).
- **MSIX o WiX (MSI):** MSIX exige firmar el paquete para instalarlo; WiX es más complejo de mantener para una app de
  una sola carpeta. Inno Setup es un script corto y ya está en el runner.

## Consecuencias

- Al abrir la app, todos sus archivos llevan tiempo escritos y analizados: no se abre nada recién descomprimido.
  Comprobado una vez en el PC del autor con la protección de una VPN activa: arrancó a la primera.
- El instalador no está firmado: SmartScreen puede avisar al ejecutarlo por primera vez.
- El build de Windows tarda un poco más (comprimir el instalador).
- La carpeta donde la app descomprime su código (`AppData\Roaming\Your Company\ArtistOS\flet\app`) la comparten el
  `.zip` y la versión instalada, y se borra en el primer arranque de cada versión: si hay otra copia abierta, ese
  arranque falla con `PathAccessException` (errno 32). Hay que cerrar la otra antes.
