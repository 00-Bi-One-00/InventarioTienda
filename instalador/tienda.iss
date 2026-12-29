; Instalador de Windows (Inno Setup). Se compila en GitHub Actions.
#ifndef Version
#define Version "1.0.0"
#endif

[Setup]
AppId={{8B0C6B1E-5C2A-4E7B-9F3D-2A6B1C9D4E71}
AppName=Control de la tienda
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\ControlTienda
DefaultGroupName=Control de la tienda
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Instalar-ControlTienda
Compression=lzma2
SolidCompression=yes
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso en el escritorio"
Name: "inicio"; Description: "Abrir al encender la computadora (para el respaldo y el aviso del viernes)"

[Files]
Source: "..\dist\ControlTienda\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Control de la tienda"; Filename: "{app}\ControlTienda.exe"
Name: "{userdesktop}\Control de la tienda"; Filename: "{app}\ControlTienda.exe"; Tasks: escritorio
Name: "{userstartup}\Control de la tienda"; Filename: "{app}\ControlTienda.exe"; Tasks: inicio

[Run]
Filename: "{app}\ControlTienda.exe"; Description: "Abrir Control de la tienda"; Flags: nowait postinstall skipifsilent
