; Instalador pequeno só do OpenSAC Portátil (vender no notebook, sem servidor). Não pede administrador.
; Os pedidos ficam na pasta "OpenSAC Portátil" do usuário e NÃO são apagados ao desinstalar.

#define Versao "1.0.0"

[Setup]
AppId={{B7C2D9A4-3E5F-4F0B-8A61-9D24C7E0F135}
AppName=OpenSAC Portátil
AppVersion={#Versao}
AppVerName=OpenSAC Portátil {#Versao}
AppPublisher=OpenSAC
DefaultDirName={autopf}\OpenSAC Portatil
UninstallDisplayIcon={app}\OpenSAC Portatil.exe
UninstallDisplayName=OpenSAC Portátil
SetupIconFile=opensac.ico
OutputDir=Output
OutputBaseFilename=OpenSAC-Portatil-Setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
WizardStyle=modern
DisableProgramGroupPage=yes
DisableDirPage=yes
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Atalho do OpenSAC Portátil na Área de Trabalho"; GroupDescription: "Atalhos:"

[InstallDelete]
Type: files; Name: "{autodesktop}\OpenSAC Portátil.lnk"; Tasks: not atalho

[Files]
Source: "..\dist\OpenSAC Portatil\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\OpenSAC Portátil"; Filename: "{app}\OpenSAC Portatil.exe"
Name: "{autodesktop}\OpenSAC Portátil"; Filename: "{app}\OpenSAC Portatil.exe"; Tasks: atalho

[Run]
Filename: "{app}\OpenSAC Portatil.exe"; Flags: nowait postinstall skipifsilent; Description: "Abrir o OpenSAC Portátil agora"
