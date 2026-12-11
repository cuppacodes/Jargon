; Inno Setup recipe for dist\Jargon-Setup.exe. Run through packaging\build-windows.ps1,
; which passes /DAppDir (the PyInstaller folder), /DIconFile and /DOutputDir.
; Installs for the current user only: no administrator prompt.

[Setup]
AppId={{6F1C2B9E-3C4D-4E8A-9B7F-2A5D1E0C8B43}
AppName=Jargon
AppVersion=0.1.0
AppPublisher=cuppacodes
DefaultDirName={localappdata}\Programs\Jargon
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Jargon-Setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\jargon.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
; Files of an older version that the new one no longer ships.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userprograms}\Jargon"; Filename: "{app}\jargon.exe"

[Registry]
; Start at login is off until ticked in Jargon's menu, which writes this value; the uninstaller
; removes it. ValueType none: nothing is written here.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; \
    ValueName: "Jargon"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\jargon.exe"; Description: "Start Jargon"; Flags: nowait postinstall

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im jargon.exe"; Flags: runhidden; \
    RunOnceId: "StopJargon"

[Code]
// A tray app has no window to close politely, so stop a running Jargon before replacing it.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im jargon.exe', '', SW_HIDE,
    ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
