; Inno Setup script (Windows installer). Run packaging\build.bat first, then compile this in Inno Setup.
; Paths are relative to THIS file (packaging\), hence the ..\ prefixes.
[Setup]
AppName=ClutterAI
AppVersion=1.0.0
AppPublisher=ClutterAI
DefaultDirName={autopf}\ClutterAI
DefaultGroupName=ClutterAI
OutputDir=..\installer
OutputBaseFilename=ClutterAI-Setup
SetupIconFile=..\assets\icon.ico
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
[Files]
Source: "..\dist\ClutterAI\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{group}\ClutterAI"; Filename: "{app}\ClutterAI.exe"
Name: "{autodesktop}\ClutterAI"; Filename: "{app}\ClutterAI.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"
[Run]
Filename: "{app}\ClutterAI.exe"; Description: "Launch ClutterAI"; Flags: nowait postinstall skipifsilent
