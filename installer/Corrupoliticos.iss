; Script do Inno Setup 6 para o instalador do Corrupoliticos.
; Compile preferencialmente por build_instalador.bat (tools/build_instalador.py),
; que passa a versão de src/config.py em /DAppVersion=1.0.0.
;
; Instalação por usuário (sem administrador) em %LOCALAPPDATA%\Programs\Corrupoliticos.
; O executável é empacotado com Python, PySide6 e dependências; o banco MariaDB
; portátil é baixado no primeiro uso (--local), sem instalar serviço no Windows.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define AppName "Corrupoliticos"
#define AppPublisher "Corrupoliticos"
#define AppURL "https://github.com/luizfernando1096lf-art/Corrupoliticos"
#define AppExeName "Corrupoliticos.exe"

[Setup]
AppId={{8D4B2F6A-3C71-4E9A-B5D2-7F1A6C9E4B20}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
AppComments=Transparência Parlamentar - dados abertos da Câmara e do Senado
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\instalador
OutputBaseFilename={#AppName}-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExeName}
UninstallDisplayName={#AppName} {#AppVersion}
LicenseFile=..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}.0
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription=Instalador do {#AppName}

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\INSTALACAO.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "parar-banco.bat"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Parameters: "--local"; WorkingDir: "{app}"; Comment: "Abrir o Corrupoliticos com o banco local (recomendado)"
Name: "{group}\{#AppName} (MySQL próprio)"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Comment: "Abrir usando um MySQL/MariaDB já configurado"
Name: "{group}\Parar banco local"; Filename: "{app}\parar-banco.bat"; WorkingDir: "{app}"; Comment: "Desligar o MariaDB local do Corrupoliticos"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Parameters: "--local"; WorkingDir: "{app}"; Tasks: desktopicon; Comment: "Abrir o Corrupoliticos com o banco local"

[Run]
Filename: "{app}\{#AppExeName}"; Parameters: "--local"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
