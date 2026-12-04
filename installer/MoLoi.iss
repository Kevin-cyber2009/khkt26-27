#define ProductName "Mo Loi"
#define ProductVersion "1.1.0"

[Setup]
AppId={{91C7A870-7D6B-4B0C-9E57-8E48947D7C1D}
AppName={#ProductName}
AppVersion={#ProductVersion}
AppPublisher=Mo Loi
DefaultDirName={localappdata}\Programs\MoLoi
DefaultGroupName={#ProductName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist\installer
OutputBaseFilename=MoLoi-Setup-{#ProductVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes
SetupLogging=yes

[Languages]
Name: "vietnamese"; MessagesFile: "compiler:Languages\Vietnamese.isl"

[Tasks]
Name: "desktopicon"; Description: "Tạo biểu tượng ngoài màn hình nền"; GroupDescription: "Lối tắt:"; Flags: unchecked

[Files]
Source: "..\dist\OfflineAAC\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#ProductName}"; Filename: "{app}\OfflineAAC.exe"
Name: "{autodesktop}\{#ProductName}"; Filename: "{app}\OfflineAAC.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\OfflineAAC.exe"; Description: "Mở {#ProductName}"; Flags: postinstall nowait skipifsilent
