; Inno Setup 6 script for ArchiveScan OCR.
;
; Build the PyInstaller folder first (build\build.ps1 does both), then:
;   ISCC.exe /DAppVersion=<__version__ from app\__init__.py> build\installer.iss
;
; - Installs to Program Files and adds a Start menu shortcut (desktop icon optional).
; - Silent install for IT deployment:  ArchiveScanOCR-Setup-<version>.exe /VERYSILENT /NORESTART
;   (add /TASKS="desktopicon" for a desktop shortcut, /DIR="D:\Apps\ArchiveScan" to move it,
;   /CURRENTUSER to install without administrator rights for the signed-in user only).
; - Uninstalling removes only the program. Archive data (default: Public Documents\ArchiveScan),
;   per-user settings and logs (%LOCALAPPDATA%\ArchiveScan) are never touched.

#define AppName "ArchiveScan OCR"
#ifndef AppVersion
  #error AppVersion is not set. Run build\build.ps1, or pass /DAppVersion=<version>.
#endif
#define AppExe "ArchiveScanOCR.exe"
#define SourceDir "..\dist\ArchiveScanOCR"

[Setup]
AppId={{7701589F-AAB2-48A0-8C18-DEC3EDCEA7D8}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=ArchiveScan OCR
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
DefaultDirName={autopf}\ArchiveScan OCR
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
; Staff without admin rights (or /CURRENTUSER on the command line) can install just for
; themselves, into %LOCALAPPDATA%\Programs.
PrivilegesRequiredOverridesAllowed=commandline dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=ArchiveScanOCR-Setup-{#AppVersion}
SetupIconFile=..\resources\icons\archivescan.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Remove the previous version's bundled libraries so an upgrade never mixes old and new files.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent() then
    MsgBox('ArchiveScan OCR was removed. Your archive of scanned records was kept '
      + '(by default in Public Documents\ArchiveScan). Delete that folder yourself only if '
      + 'you are sure the records are no longer needed.', mbInformation, MB_OK);
end;
