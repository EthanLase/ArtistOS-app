# 0028. El APK se firma con una clave fija

- **Estado:** aceptada al fusionar su PR
- **Fecha:** 2026-12-27
- **Código relacionado:** trabajos `release` y `apk` de `.github/workflows/release.yml`, `.github/scripts/android_signing.sh`, `packaging/android/crear_clave.ps1`

## Contexto

Sin clave propia, `flet build apk` firma con la de depuración, y cada compilación corre en una máquina nueva que genera la
suya. Comprobado en los APK publicados: el certificado de la 0.10.0 empieza por `f0380e08` y el de la 0.11.0 por
`c8ce90b3`, los dos «Android Debug». Android solo actualiza una app si la firma coincide, así que pasar de una versión a
otra obliga a desinstalar, y eso borra los datos. Con el repositorio público, el APK lo puede instalar más gente.

## Decisión

- Una clave RSA de 4096 bits, válida 30 años, que crea el autor en su PC con `crear_clave.ps1`. El script la guarda fuera
  del repositorio y en dos secretos de GitHub, y se niega a crear otra si ya hay una.
- `release.yml` firma con ella y comprueba con `apksigner` que el APK lleva ese certificado antes de adjuntarlo.
- Con un tag y sin secretos no se publica nada. Una compilación manual sí sale, con la clave de depuración y un aviso.

## Alternativas descartadas

- **Guardar una clave de depuración fija en el repositorio:** es público, y cualquiera podría firmar un APK que
  sustituyera al de verdad.
- **Generar la clave en GitHub Actions:** habría que sacarla de allí para tener copia, y pasaría por registros o artefactos.
- **Publicar en Google Play:** resuelve la firma, pero exige cuenta de pago y revisión.
- **Firmar también Windows:** los certificados cuestan dinero cada año y el servicio de Microsoft no admite a particulares
  de España. Se puede revisar con SignPath, gratis para código abierto, cuando el proyecto tenga usuarios.

## Consecuencias

- Hay que desinstalar **una vez** la 0.11.0 o anterior. Las notas de cada Release lo avisan.
- Si se pierde la clave, se vuelve al problema de partida: el autor guarda dos copias fuera del PC.
- Los secretos solo llegan a `release.yml`, que se lanza con un tag o a mano; el CI de los PR no los usa.
- Google extenderá en 2027 la verificación de desarrolladores de Android a más países. Una clave fija es necesaria para
  registrarse, pero el registro queda pendiente.
