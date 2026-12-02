; Inno Setup script for OmniGrab (https://jrsoftware.org/isinfo.php)
; Windows only. "Install on Windows.bat" in the main folder runs this for you after PyInstaller.
; Paths below are from the main OmniGrab folder (SourceDir=..), so dist\OmniGrab must exist there.

#define MyAppName "OmniGrab"
; There are no version numbers. AppVersion is only the build date, which Windows needs for updates.
#define MyAppVersion GetDateTimeString('yyyy.mm.dd', '', '')
#define MyAppExeName "OmniGrab.exe"
#ifndef MyAppEdition
  #define MyAppEdition ""
#endif

[Setup]
SourceDir=..
AppId={{6F0B3E52-8D14-4C7A-9B6E-2A5D91C7E4F3}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName}
VersionInfoVersion={#MyAppVersion}
VersionInfoProductName={#MyAppName}
AppPublisher=OmniGrab
DefaultDirName={autopf}\{#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=release
OutputBaseFilename=OmniGrab{#MyAppEdition == "" ? "" : "-" + MyAppEdition}-Setup
SetupIconFile=app\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\OmniGrab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall
