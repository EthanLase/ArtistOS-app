; Instalador de ArtistOS para Windows (Inno Setup 6). Lo compila release.yml después de `flet build windows`:
;   iscc -DAppVersion=X.Y.Z -DOutputName=ArtistOS-vX.Y.Z-windows-setup packaging\windows\artistos.iss
; Motivo (ADR 0023): con el .zip, el primer arranque fallaba («no se encontró python312.dll»). El instalador escribe
; todos los archivos antes de abrir la app, en vez de que se descompriman a mano y se abran recién extraídos.

#ifndef AppVersion
  #error Falta -DAppVersion=X.Y.Z
#endif
#ifndef OutputName
  #define OutputName "ArtistOS-v" + AppVersion + "-windows-setup"
#endif
; Carpeta que deja `flet build windows`, relativa a este archivo.
#define BuildDir "..\..\build\windows"

[Setup]
; No cambiar nunca el AppId: es lo que hace que una versión nueva se instale encima de la anterior.
AppId={{5F66CA1D-1190-41C7-8DD4-A8D86DFFC887}
AppName=ArtistOS
AppVersion={#AppVersion}
AppPublisher=EthanLase
AppPublisherURL=https://github.com/EthanLase/ArtistOS-app
VersionInfoVersion={#AppVersion}
; Instalación por usuario, sin pedir permisos de administrador: va a %LOCALAPPDATA%\Programs\ArtistOS.
; Los datos no viven aquí sino en la carpeta de datos de la app (FLET_APP_STORAGE_DATA), así que desinstalar
; o actualizar no los toca.
PrivilegesRequired=lowest
DefaultDirName={autopf}\ArtistOS
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\artistos.exe
UninstallDisplayName=ArtistOS
OutputDir=..\..\dist
OutputBaseFilename={#OutputName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Si la app está abierta al actualizar, el asistente ofrece cerrarla.
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ArtistOS"; Filename: "{app}\artistos.exe"
Name: "{autodesktop}\ArtistOS"; Filename: "{app}\artistos.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\artistos.exe"; Description: "{cm:LaunchProgram,ArtistOS}"; Flags: nowait postinstall skipifsilent
