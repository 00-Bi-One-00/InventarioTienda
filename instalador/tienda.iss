; Instalador de Windows (Inno Setup). Se compila en GitHub Actions.
#ifndef Version
#define Version "1.1.0"
#endif

[Setup]
AppId={{8B0C6B1E-5C2A-4E7B-9F3D-2A6B1C9D4E71}
AppName=Punto de venta
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\ControlTienda
DefaultGroupName=Punto de venta
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Instalar-ControlTienda
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
UninstallDisplayIcon={app}\PuntoDeVenta.exe

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Types]
Name: "principal"; Description: "Computadora principal (guarda los datos y también vende)"
Name: "caja"; Description: "Caja adicional (se conecta a la principal por la red)"

[Components]
Name: "ventana"; Description: "Ventana de ventas"; Types: principal caja; Flags: fixed
Name: "servidor"; Description: "Servidor y base de datos"; Types: principal

[Tasks]
Name: "escritorio"; Description: "Crear un acceso en el escritorio"
Name: "inicio"; Description: "Arrancar el servidor al encender la computadora (respaldo, aviso del viernes y otras cajas)"; Components: servidor

[InstallDelete]
; Lo que dejaba la versión anterior. Los datos están en otra carpeta y no se tocan.
Type: files; Name: "{app}\ControlTienda.exe"
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\servidor"
Type: files; Name: "{userstartup}\Control de la tienda.lnk"
Type: files; Name: "{userdesktop}\Control de la tienda.lnk"
Type: filesandordirs; Name: "{userprograms}\Control de la tienda"

[Files]
Source: "..\desktop\src-tauri\target\release\PuntoDeVenta.exe"; DestDir: "{app}"; Components: ventana; Flags: ignoreversion
Source: "..\dist\ControlTienda\*"; DestDir: "{app}\servidor"; Components: servidor; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{group}\Punto de venta"; Filename: "{app}\PuntoDeVenta.exe"
Name: "{userdesktop}\Punto de venta"; Filename: "{app}\PuntoDeVenta.exe"; Tasks: escritorio
Name: "{userstartup}\Punto de venta (servidor)"; Filename: "{app}\servidor\ControlTienda.exe"; Tasks: inicio

[Run]
; La ventana usa WebView2; Windows 11 ya lo trae y casi todos los Windows 10 también.
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando WebView2..."; Check: FaltaWebView2
Filename: "{app}\PuntoDeVenta.exe"; Description: "Abrir el punto de venta"; Flags: nowait postinstall skipifsilent

[Code]
function TieneVersion(Raiz: Integer; Ruta: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Raiz, Ruta + '\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

function FaltaWebView2: Boolean;
begin
  Result := not (TieneVersion(HKLM32, 'SOFTWARE') or TieneVersion(HKCU, 'Software'));
end;

procedure Apagar;
var
  Codigo: Integer;
begin
  { El servidor no tiene ventana: hay que cerrarlo para poder reemplazarlo. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM ControlTienda.exe /IM PuntoDeVenta.exe', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Apagar;
  Result := '';
end;

function InitializeUninstall: Boolean;
begin
  Apagar;
  Result := True;
end;
