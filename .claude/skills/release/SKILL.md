---
name: release
description: Preparar una nueva versión de ArtistOS (subir la versión en pyproject.toml, generar el CHANGELOG con git-cliff y abrir el PR de release). Úsala cuando el usuario pida "sacar versión", "release" o "subir a la X.Y.Z".
---

# Preparar una release

El tag lo crea y lo sube **el usuario**. Claude prepara el PR y explica los pasos.

1. Comprueba que `main` está al día con `origin/main`, que el CI de `main` está en verde y que no quedan PR a medias que deban entrar.
2. Propón el número: función nueva sin romper nada → minor; solo arreglos → patch. Espera a que el usuario lo confirme.
3. Rama `chore/release-X.Y.Z` desde `main`.
4. Sube `version` en `pyproject.toml`. Es el único sitio de la versión; no añadas `dependencies`.
5. Genera el changelog: `git-cliff --tag vX.Y.Z -o CHANGELOG.md`. Usa git-cliff 2.14.2 en un entorno aparte, porque no está en el `venv`. No edites el CHANGELOG a mano.
6. Commit `chore(release): vX.Y.Z` y PR. `.github/scripts/check_version.py` debe pasar en el CI.
7. Cuando el usuario lo apruebe y el CI esté en verde, fusiona.
8. Da al usuario los comandos exactos para el tag, explicados:
   ```bash
   git switch main
   git pull --ff-only
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```
   Eso lanza `release.yml`: Release con notas, `ArtistOS-vX.Y.Z-windows-setup.exe` y `ArtistOS-vX.Y.Z.apk`.
9. Después, anota la versión publicada en `docs/estado.md`. Si el APK falla por dependencias de Gradle, puede ser un fallo pasajero: mira `docs/ci-y-releases.md` antes de cambiar nada.

**Nunca** publiques un APK construido desde la carpeta de trabajo: llevaría dentro el `artist_os_data.json` real.
