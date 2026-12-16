; Instalador do PC Optimizer (Inno Setup 6.3+ ou 7).
; Gerado por packaging/build.py, que passa AppVersion, AppNumericVersion,
; SourceDir (pasta do Nuitka) e OutputDir.
;
; Instala só para o usuário atual, sem pedir administrador: o programa vai para
; %LOCALAPPDATA%\Programs\PC Optimizer. Os dados do usuário ficam em
; %LOCALAPPDATA%\PCOptimizer e NÃO são apagados na desinstalação (histórico de
; alterações e backups para desfazer continuam disponíveis).

#ifndef AppVersion
  #error "Defina AppVersion (use packaging/build.py)"
#endif
#ifndef AppNumericVersion
  #define AppNumericVersion "0.0.0.0"
#endif
#ifndef SourceDir
  #error "Defina SourceDir (pasta launcher.dist gerada pelo Nuitka)"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

#define AppName "PC Optimizer"
#define AppExe "PCOptimizer.exe"

[Setup]
SetupIconFile=app.ico
; AppId fixo: identifica o programa em atualizações e na desinstalação.
AppId={{6B1F3C1E-4E0A-4C55-9A4B-5D0C2E7A9F31}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=PC Optimizer (uso pessoal)
VersionInfoVersion={#AppNumericVersion}
VersionInfoDescription=Instalador do {#AppName}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.10240
OutputDir={#OutputDir}
OutputBaseFilename=PCOptimizer-{#AppVersion}-instalador
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Nenhuma exclusão em massa na pasta de destino: o usuário pode ter escolhido uma
; pasta com outros arquivos. Uma atualização só sobrescreve os arquivos do programa.
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Só a pasta do programa. Os dados do usuário (%LOCALAPPDATA%\PCOptimizer) ficam.
Type: dirifempty; Name: "{app}"
