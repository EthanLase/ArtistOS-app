#!/usr/bin/env bash
# Prepara la plantilla de arranque de Flet 0.25.0 con los cambios de ArtistOS
# (packaging/flet-build-template-0.25.0.patch) en la carpeta que se le pase, para `flet build --template`.
# Fuera del proyecto: flet build empaqueta la carpeta del proyecto y limpia build/.
# audio_service necesita su servicio en el manifiesto y su propia Activity (ADR 0024).
set -euo pipefail
destino="${1:?uso: prepare_build_template.sh CARPETA}"
rm -rf "$destino"
# También corre en Windows (build del .exe): allí git pasa a CRLF la plantilla y este parche al sacarlos, y git apply
# no encajaría. Plantilla en LF y parche sin CR, en los dos sistemas.
git -c core.autocrlf=false -c core.eol=lf clone --quiet --depth 1 --branch 0.25.0 \
    https://github.com/flet-dev/flet-build-template.git "$destino"
tr -d '\r' < packaging/flet-build-template-0.25.0.patch | git -C "$destino" apply --verbose -
echo "Plantilla lista en $destino"
