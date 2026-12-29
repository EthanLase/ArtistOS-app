<#
Crea la clave fija con la que GitHub firma el APK (ADR 0028) y la guarda como secreto del repositorio.
Se ejecuta UNA sola vez, en el PC del autor, desde la raíz del proyecto:

    powershell -ExecutionPolicy Bypass -File packaging\android\crear_clave.ps1

Necesita Git para Windows (trae openssl) y gh con la sesión iniciada. No escribe la contraseña en pantalla.
#>
param(
    [string]$Carpeta = (Join-Path $HOME "ArtistOS-firma"),
    [string]$Repo = "EthanLase/ArtistOS-app"
)
$ErrorActionPreference = "Stop"

$clave = Join-Path $Carpeta "artistos.p12"
$nota = Join-Path $Carpeta "contrasena.txt"

# Nunca se pisa una clave: con otra distinta, los APK ya instalados no se podrían actualizar.
if ((Test-Path $clave) -or (Test-Path $nota)) {
    throw "Ya hay una clave en $Carpeta. No se ha cambiado nada."
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "No se encuentra gh (GitHub CLI)." }
$puestos = & gh secret list -R $Repo
if ($LASTEXITCODE -ne 0) { throw "gh no puede leer los secretos de $Repo. Comprueba la sesión con: gh auth status" }
if ($puestos -match "ANDROID_KEYSTORE") { throw "$Repo ya tiene una clave de firma. No se ha cambiado nada." }

$openssl = (Get-Command openssl -ErrorAction SilentlyContinue).Source
if (-not $openssl) {
    $git = Split-Path (Split-Path (Get-Command git).Source)
    $openssl = @("usr\bin\openssl.exe", "mingw64\bin\openssl.exe") |
        ForEach-Object { Join-Path $git $_ } | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $openssl) { throw "No se encuentra openssl. Viene con Git para Windows." }

New-Item -ItemType Directory -Force $Carpeta | Out-Null
# git y openssl escriben avisos por el canal de errores y Windows PowerShell los tomaría por un fallo.
$ErrorActionPreference = "Continue"
if (& git -C $Carpeta rev-parse --is-inside-work-tree 2>$null) {
    throw "$Carpeta está dentro de un repositorio de git: elige otra carpeta con -Carpeta."
}

$azar = New-Object byte[] 24
$generador = [Security.Cryptography.RandomNumberGenerator]::Create()
$generador.GetBytes($azar)
$contrasena = -join ($azar | ForEach-Object { $_.ToString("x2") })

$privada = Join-Path $Carpeta "temporal.key"
$certificado = Join-Path $Carpeta "temporal.crt"
try {
    $env:ARTISTOS_CLAVE = $contrasena
    & $openssl req -x509 -newkey rsa:4096 -sha256 -days 10950 -nodes -subj "/CN=ArtistOS" `
        -keyout $privada -out $certificado 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        & $openssl pkcs12 -export -name artistos -inkey $privada -in $certificado -out $clave `
            -passout env:ARTISTOS_CLAVE 2>&1 | Out-Null
    }
    $salida = $LASTEXITCODE
} finally {
    Remove-Item Env:ARTISTOS_CLAVE -ErrorAction SilentlyContinue
    Remove-Item $privada, $certificado -ErrorAction SilentlyContinue
}
if ($salida -ne 0 -or -not (Test-Path $clave)) {
    Remove-Item $clave -ErrorAction SilentlyContinue
    throw "openssl no ha podido crear la clave."
}
Set-Content -Path $nota -Value $contrasena -Encoding ASCII -ErrorAction Stop

# Con la consola en UTF-8, Windows PowerShell 5.1 pone un BOM delante de lo que pasa por la tubería a un .exe, y los
# secretos quedarían mal. Se evita aquí, no con $OutputEncoding (comprobado en el PC del autor).
[Console]::InputEncoding = New-Object Text.UTF8Encoding $false
[Convert]::ToBase64String([IO.File]::ReadAllBytes($clave)) | & gh secret set ANDROID_KEYSTORE_BASE64 -R $Repo
$subida = $LASTEXITCODE
$contrasena | & gh secret set ANDROID_KEYSTORE_PASSWORD -R $Repo
if ($subida -ne 0 -or $LASTEXITCODE -ne 0) {
    Write-Host "La clave está creada en $Carpeta, pero no se han podido guardar los dos secretos en GitHub." -ForegroundColor Yellow
    Write-Host "No la borres. Avisa a Claude, sin pegar la clave ni la contraseña."
    exit 1
}

Write-Host ""
Write-Host "Listo: la clave está en $Carpeta y guardada como secreto en $Repo." -ForegroundColor Green
Write-Host "Haz ahora DOS copias de esa carpeta fuera de este PC (por ejemplo, un USB y un gestor de contraseñas)."
Write-Host "Si se pierde, quien tenga la app en Android tendrá que desinstalarla para actualizar."
Write-Host "No la subas a GitHub ni la pegues en ningún chat."
