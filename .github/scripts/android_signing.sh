#!/usr/bin/env bash
# Firma del APK con la clave fija de ArtistOS (ADR 0028). Lo usa release.yml.
#   android_signing.sh preparar DESTINO     saca la clave de $CLAVE (base64) y deja su huella en $GITHUB_OUTPUT
#   android_signing.sh comprobar APK HUELLA falla si el APK no está firmado con esa clave
# La contraseña llega en $FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD, la misma variable que lee flet build.
set -euo pipefail

normalizar() { tr -d ':[:space:]' | tr '[:upper:]' '[:lower:]'; }

case "${1:-}" in
preparar)
    destino="${2:?falta DESTINO}"
    if [ -z "${CLAVE:-}" ]; then
        # Solo llega aquí una compilación manual: con un tag, el trabajo «release» ya habría fallado.
        echo "::warning::Sin clave de firma: este APK llevará la de depuración y no servirá para actualizar"
        exit 0
    fi
    (umask 077 && printf '%s' "$CLAVE" | base64 --decode > "$destino")
    if ! ficha=$(LC_ALL=C keytool -list -v -keystore "$destino" -alias artistos \
        -storepass:env FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD 2>/dev/null); then
        echo "::error::La clave no se abre: revisa ANDROID_KEYSTORE_BASE64 y ANDROID_KEYSTORE_PASSWORD"
        exit 1
    fi
    huella=$(sed -n 's/^[[:space:]]*SHA256:[[:space:]]*//p' <<< "$ficha" | head -n 1 | normalizar)
    [ ${#huella} -eq 64 ] || { echo "::error::No se ha podido leer la huella de la clave"; exit 1; }
    echo "huella=$huella" >> "$GITHUB_OUTPUT"
    echo "Clave lista. Huella SHA-256: $huella"
    ;;
comprobar)
    apk="${2:?falta APK}"
    esperada="${3:?falta HUELLA}"
    apksigner=$(command -v apksigner || ls -d "$ANDROID_HOME"/build-tools/*/apksigner | sort -V | tail -n 1)
    certificados=$("$apksigner" verify --print-certs "$apk")
    real=$(sed -n 's/.*certificate SHA-256 digest:[[:space:]]*//p' <<< "$certificados" | head -n 1 | normalizar)
    if [ "$real" != "$esperada" ]; then
        echo "::error::El APK no lleva la firma de ArtistOS (esperada $esperada, encontrada ${real:-ninguna})"
        exit 1
    fi
    echo "Firma correcta: $real"
    ;;
*)
    echo "uso: android_signing.sh preparar DESTINO | comprobar APK HUELLA" >&2
    exit 2
    ;;
esac
