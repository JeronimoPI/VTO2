; Inno Setup script for VTO (Windows installer)
; Produces installer\Output\VTO-Setup.exe
; Packages the PyInstaller onedir build at dist\VTO\.
;
; The app is NOT code-signed yet. On first launch Windows SmartScreen shows an
; "unknown publisher" prompt -> click "More info" -> "Run anyway".

#define MyAppName "VTO"
#define MyAppExeName "VTO.exe"
#define MyAppPublisher "VTO"
; CI passes the release version: ISCC.exe /DMyAppVersion=1.2.3 installer\vto.iss
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0-dev"
#endif

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=VTO-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\vto.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesInstallIn64BitMode=x64compatible
; 64-bit Windows 10 1809+ and Windows 11 (all editions; ARM64 PCs run it via x64 emulation)
ArchitecturesAllowed=x64compatible
MinVersion=10.0.17763
PrivilegesRequired=admin
; Upgrades: close a running (or hanging) VTO so no DLL stays locked.
CloseApplications=force
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "dutch"; MessagesFile: "compiler:Languages\Dutch.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Clean replace of the PyInstaller bundle: no stale DLLs / modules from an older version.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; PyInstaller onedir output lives in ..\dist\VTO relative to this .iss file
Source: "..\dist\VTO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Allow inbound replies for NDI / ZowieCam discovery through Windows Firewall (no duplicates on upgrade).
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""VTO"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""VTO"" dir=in action=allow program=""{app}\{#MyAppExeName}"" enable=yes"; Flags: runhidden
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""VTO"""; Flags: runhidden; RunOnceId: "RemoveVTOFirewallRule"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { A VTO.exe that is still running keeps its DLLs locked -> the upgrade cannot replace them. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM VTO.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
  Result := '';
end;
