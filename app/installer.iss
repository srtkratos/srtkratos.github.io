; مثبّت SRT MUTE — يُبنى تلقائياً على GitHub Actions
#ifndef AppVer
  #define AppVer "1.0.0"
#endif
#define AppName "SRT MUTE"

[Setup]
AppId={{7E3B4A52-9C14-4E0F-9A1E-5C2D8B6F0A31}
AppName={#AppName}
AppVersion={#AppVer}
AppPublisher=SRT_KRATOS
AppPublisherURL=https://srtkratos.github.io
DefaultDirName={autopf}\SRT MUTE
DefaultGroupName=SRT MUTE
DisableProgramGroupPage=yes
OutputDir=..\Output
OutputBaseFilename=SRT-MUTE-Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\SRTMute.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "startupicon"; Description: "Start SRT MUTE with Windows"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\SRTMute\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SRT MUTE"; Filename: "{app}\SRTMute.exe"
Name: "{group}\{cm:UninstallProgram,SRT MUTE}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SRT MUTE"; Filename: "{app}\SRTMute.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
  ValueName: "SRT MUTE"; ValueData: """{app}\SRTMute.exe"""; \
  Flags: uninsdeletevalue; Tasks: startupicon

[Run]
Filename: "{app}\SRTMute.exe"; Description: "{cm:LaunchProgram,SRT MUTE}"; Flags: nowait postinstall skipifsilent
