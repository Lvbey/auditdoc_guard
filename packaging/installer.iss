; AuditDoc Guard Inno Setup 6 安装程序脚本（Windows 10/11 x64，SRS 第十六章 / 第二十章阶段五）
; 使用方法：先运行 build_windows.bat 生成 dist\AuditDocGuard，再用 Inno Setup 编译器编译本脚本。

#define MyAppName "审计文档卫士 (AuditDoc Guard)"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "AuditDoc Guard Project"
#define MyAppExeName "AuditDocGuard.exe"

[Setup]
AppId={{7D9E4A1C-4B20-4F92-9A63-8F2D61C0E101}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\AuditDoc Guard
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=AuditDoc_Guard_Setup_V{#MyAppVersion}_x64
SetupIconFile=..\assets\auditdoc_guard.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
; 若本机 Inno Setup 已安装官方中文语言包，可取消下一行注释：
; Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式 (&D)"; GroupDescription: "附加任务:"; Flags: checkedonce

[Files]
Source: "..\dist\AuditDocGuard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\USER_MANUAL.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\docs\PLUGIN_GUIDE.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\LIMITATIONS.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\auditdoc_guard.ico"
Name: "{autodesktop}\审计文档卫士"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; IconFilename: "{app}\assets\auditdoc_guard.ico"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 审计文档卫士 (AuditDoc Guard)"; Flags: nowait postinstall skipifsilent
