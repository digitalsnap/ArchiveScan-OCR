; Inno Setup 6 script for ArchiveScan OCR.
;
; Build the PyInstaller folder first (build\build.ps1 does both), then:
;   ISCC.exe /DAppVersion=<__version__ from app\__init__.py> build\installer.iss
;
; - Installs to Program Files and adds a Start menu shortcut (desktop icon optional).
; - Optional component "AI correction" (about 1.1 GB): ticked by default only on computers
;   with about 8 GB of memory or more. Silent installs choose with /COMPONENTS="program,ai"
;   or /COMPONENTS="program".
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
#define HasAi DirExists(AddBackslash(SourcePath) + SourceDir + "\_internal\ai\model")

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

[Types]
Name: "full"; Description: "Program with AI correction"
Name: "compact"; Description: "Program only"
Name: "custom"; Description: "Custom"; Flags: iscustom

[Components]
Name: "program"; Description: "ArchiveScan OCR"; Types: full compact custom; Flags: fixed
#if HasAi
Name: "ai"; Description: "AI correction (about 1.1 GB; needs 8 GB of memory)"; Types: full
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Remove the previous version's bundled libraries so an upgrade never mixes old and new files.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "\_internal\ai"; Components: program; Flags: ignoreversion recursesubdirs createallsubdirs
#if HasAi
; The model is already compressed (4-bit), so it is stored as is.
Source: "{#SourceDir}\_internal\ai\model\*"; DestDir: "{app}\_internal\ai\model"; Components: ai; Flags: ignoreversion nocompression
Source: "{#SourceDir}\_internal\ai\*"; DestDir: "{app}\_internal\ai"; Excludes: "\model"; Components: ai; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
type
  TMemoryStatusEx = record
    dwLength: Cardinal;
    dwMemoryLoad: Cardinal;
    ullTotalPhys: Int64;
    ullAvailPhys: Int64;
    ullTotalPageFile: Int64;
    ullAvailPageFile: Int64;
    ullTotalVirtual: Int64;
    ullAvailVirtual: Int64;
    ullAvailExtendedVirtual: Int64;
  end;

function GlobalMemoryStatusEx(var lpBuffer: TMemoryStatusEx): BOOL;
  external 'GlobalMemoryStatusEx@kernel32.dll stdcall';

function TotalMemoryMB(): Int64;
var
  Status: TMemoryStatusEx;
begin
  Status.dwLength := 64;
  if GlobalMemoryStatusEx(Status) then
    Result := Status.ullTotalPhys div (1024 * 1024)
  else
    Result := 0;
end;

procedure InitializeWizard();
begin
#if HasAi
  // An "8 GB" computer reports a little less (memory kept for graphics).
  if (ExpandConstant('{param:COMPONENTS}') = '') and (TotalMemoryMB() > 0)
      and (TotalMemoryMB() < 7168) then
    WizardSelectComponents('!ai');
#endif
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent() then
    MsgBox('ArchiveScan OCR was removed. Your archive of scanned records was kept '
      + '(by default in Public Documents\ArchiveScan). Delete that folder yourself only if '
      + 'you are sure the records are no longer needed.', mbInformation, MB_OK);
end;
