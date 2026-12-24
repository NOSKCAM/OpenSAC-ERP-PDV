; Instalador do OpenSAC (Inno Setup 6). Gerado pelo build.bat; não precisa abrir à mão.
; Aparece em "Programas e Recursos" e desinstala por lá. Os dados (banco, backups) ficam em C:\ProgramData\OpenSAC
; e NÃO são apagados ao desinstalar.

#define Versao "1.0.0"

[Setup]
AppId={{6F1E8A52-6C1B-4B0E-9A43-0E5A0C5D2E11}
AppName=OpenSAC
AppVersion={#Versao}
AppVerName=OpenSAC {#Versao}
AppPublisher=OpenSAC
DefaultDirName={autopf}\OpenSAC
DefaultGroupName=OpenSAC
UninstallDisplayIcon={app}\OpenSAC.exe
UninstallDisplayName=OpenSAC
SetupIconFile=opensac.ico
OutputDir=Output
OutputBaseFilename=OpenSAC-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
; os atalhos mudaram: sem isto, quem instala por cima herdaria a escolha antiga (nenhum marcado)
UsePreviousTasks=no
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes
; Antes de instalar: explica o antivírus (Panda etc.) e o que o instalador libera no Defender
InfoBeforeFile=antes_de_instalar.txt

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Types]
Name: "terminal"; Description: "Terminal (computador do caixa / balcão)"
Name: "servidor"; Description: "Servidor (computador que guarda os dados; também funciona como terminal)"
; sem um tipo personalizado o Inno não deixa marcar nem desmarcar os componentes (nem aceita /COMPONENTS)
Name: "personalizado"; Description: "Personalizada (você marca o que quer)"; Flags: iscustom

[Components]
Name: "programa"; Description: "OpenSAC"; Types: terminal servidor personalizado; Flags: fixed
Name: "servidor"; Description: "Servidor do OpenSAC (inicia junto com o Windows)"; Types: servidor
Name: "remoto"; Description: "OpenSAC Assist: acesso remoto (o administrador ajuda pelo celular; é o RustDesk, software livre AGPL)"; Types: terminal servidor
Name: "impressao"; Description: "Impressão silenciosa do OpenSAC (imprime sem abrir janela; é o SumatraPDF, software livre GPL)"; Types: terminal servidor

[Tasks]
Name: "principal"; Description: "OpenSAC: vender, cadastrar e consultar (o do dia a dia)"; GroupDescription: "Atalhos na Área de Trabalho (marque os que quiser):"
Name: "core"; Description: "OpenSAC Core: ligar o servidor e ver o endereço dele"; GroupDescription: "Atalhos na Área de Trabalho (marque os que quiser):"; Components: servidor
Name: "vault"; Description: "OpenSAC Vault: backup, restaurar, importar e exportar"; GroupDescription: "Atalhos na Área de Trabalho (marque os que quiser):"; Components: servidor
Name: "fix"; Description: "OpenSAC Fix: suporte e solucionador de problemas"; GroupDescription: "Atalhos na Área de Trabalho (marque os que quiser):"
Name: "printcraft"; Description: "OpenSAC PrintCraft: editor de etiquetas, cupom e outros layouts"; GroupDescription: "Atalhos na Área de Trabalho (marque os que quiser):"; Flags: unchecked
Name: "assist"; Description: "OpenSAC Assist: acesso remoto"; GroupDescription: "Atalhos na Área de Trabalho (marque os que quiser):"; Components: remoto; Flags: unchecked

[InstallDelete]
; reinstalou desmarcando um atalho: o antigo sai da Área de Trabalho
Type: files; Name: "{autodesktop}\OpenSAC.lnk"; Tasks: not principal
Type: files; Name: "{autodesktop}\OpenSAC Core.lnk"; Tasks: not core
Type: files; Name: "{autodesktop}\OpenSAC Vault.lnk"; Tasks: not vault
Type: files; Name: "{autodesktop}\OpenSAC Fix.lnk"; Tasks: not fix
Type: files; Name: "{autodesktop}\OpenSAC PrintCraft.lnk"; Tasks: not printcraft
Type: files; Name: "{autodesktop}\OpenSAC Assist.lnk"; Tasks: not assist
; o backup e o servidor só existem no computador servidor: trocou para terminal, saem daqui (os dados não são mexidos)
Type: files; Name: "{app}\OpenSAC Core.exe"; Components: not servidor
Type: files; Name: "{app}\OpenSAC Vault.exe"; Components: not servidor
Type: files; Name: "{group}\OpenSAC Core (servidor).lnk"; Components: not servidor
Type: files; Name: "{group}\OpenSAC Vault (backup, restaurar, importar e exportar).lnk"; Components: not servidor
Type: files; Name: "{commonstartup}\Servidor do OpenSAC.lnk"; Components: not servidor
; o OpenSAC Portátil (antes "OpenSAC Vendedor") agora tem instalador próprio, pequeno (os pedidos não são mexidos)
Type: files; Name: "{app}\OpenSAC Vendedor.exe"
Type: files; Name: "{app}\OpenSAC Portatil.exe"
Type: files; Name: "{group}\OpenSAC Vendedor (notebook).lnk"
Type: files; Name: "{group}\OpenSAC Portátil (vender no notebook, sem servidor).lnk"
Type: files; Name: "{commondesktop}\OpenSAC Portátil.lnk"
; o código de uma atualização antiga não pode valer mais que o deste instalador
Type: files; Name: "{commonappdata}\OpenSAC\codigo\atual.txt"

[Dirs]
Name: "{commonappdata}\OpenSAC"; Permissions: users-modify

[Files]
Source: "..\dist\OpenSAC\*"; DestDir: "{app}"; Excludes: "\OpenSAC Core.exe,\OpenSAC Vault.exe"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\OpenSAC\OpenSAC Core.exe"; DestDir: "{app}"; Components: servidor; Flags: ignoreversion
Source: "..\dist\OpenSAC\OpenSAC Vault.exe"; DestDir: "{app}"; Components: servidor; Flags: ignoreversion
Source: "core.ico"; DestDir: "{app}\icones"; Flags: ignoreversion
Source: "vault.ico"; DestDir: "{app}\icones"; Flags: ignoreversion
Source: "printcraft.ico"; DestDir: "{app}\icones"; Flags: ignoreversion
Source: "fix.ico"; DestDir: "{app}\icones"; Flags: ignoreversion
Source: "assist.ico"; DestDir: "{app}\icones"; Flags: ignoreversion
Source: "impressao.ico"; DestDir: "{app}\icones"; Flags: ignoreversion
Source: "impressao\OpenSAC Impressao.exe"; DestDir: "{app}\impressao"; Components: impressao; Flags: ignoreversion skipifsourcedoesntexist
Source: "impressao\LEIA-ME.txt"; DestDir: "{app}\impressao"; Components: impressao; Flags: ignoreversion
Source: "impressao\LICENCA-GPL-3.txt"; DestDir: "{app}\impressao"; Components: impressao; Flags: ignoreversion
Source: "acesso_remoto\rustdesk.msi"; DestDir: "{app}\acesso_remoto"; Components: remoto; Flags: ignoreversion skipifsourcedoesntexist
Source: "acesso_remoto\VERSAO.txt"; DestDir: "{app}\acesso_remoto"; Components: remoto; Flags: ignoreversion skipifsourcedoesntexist
Source: "acesso_remoto\LEIA-ME.txt"; DestDir: "{app}\acesso_remoto"; Components: remoto; Flags: ignoreversion
Source: "acesso_remoto\LICENCA-AGPL-3.txt"; DestDir: "{app}\acesso_remoto"; Components: remoto; Flags: ignoreversion

[Icons]
Name: "{group}\OpenSAC"; Filename: "{app}\OpenSAC.exe"
Name: "{group}\OpenSAC Vault (backup, restaurar, importar e exportar)"; Filename: "{app}\OpenSAC Vault.exe"; IconFilename: "{app}\icones\vault.ico"; Components: servidor
Name: "{group}\OpenSAC PrintCraft (editor de layouts)"; Filename: "{app}\OpenSAC PrintCraft.exe"; IconFilename: "{app}\icones\printcraft.ico"
Name: "{group}\OpenSAC Fix (solucionador de problemas)"; Filename: "{app}\OpenSAC Fix.exe"; IconFilename: "{app}\icones\fix.ico"
Name: "{group}\OpenSAC Core (servidor)"; Filename: "{app}\OpenSAC Core.exe"; IconFilename: "{app}\icones\core.ico"; Components: servidor
Name: "{group}\OpenSAC Assist (acesso remoto)"; Filename: "{commonpf64}\RustDesk\rustdesk.exe"; IconFilename: "{app}\icones\assist.ico"; Components: remoto
Name: "{group}\OpenSAC Impressão (abrir PDF)"; Filename: "{app}\impressao\OpenSAC Impressao.exe"; IconFilename: "{app}\icones\impressao.ico"; Components: impressao
Name: "{group}\Desinstalar o OpenSAC"; Filename: "{uninstallexe}"
Name: "{autodesktop}\OpenSAC"; Filename: "{app}\OpenSAC.exe"; Tasks: principal
Name: "{autodesktop}\OpenSAC Core"; Filename: "{app}\OpenSAC Core.exe"; IconFilename: "{app}\icones\core.ico"; Tasks: core
Name: "{autodesktop}\OpenSAC Vault"; Filename: "{app}\OpenSAC Vault.exe"; IconFilename: "{app}\icones\vault.ico"; Tasks: vault
Name: "{autodesktop}\OpenSAC Fix"; Filename: "{app}\OpenSAC Fix.exe"; IconFilename: "{app}\icones\fix.ico"; Tasks: fix
Name: "{autodesktop}\OpenSAC PrintCraft"; Filename: "{app}\OpenSAC PrintCraft.exe"; IconFilename: "{app}\icones\printcraft.ico"; Tasks: printcraft
Name: "{autodesktop}\OpenSAC Assist"; Filename: "{commonpf64}\RustDesk\rustdesk.exe"; IconFilename: "{app}\icones\assist.ico"; Tasks: assist
Name: "{commonstartup}\Servidor do OpenSAC"; Filename: "{app}\OpenSAC Core.exe"; \
  Parameters: "servidor --banco ""{commonappdata}\OpenSAC\opensac.db"" --host 0.0.0.0 --porta 8080"; \
  WorkingDir: "{commonappdata}\OpenSAC"; Components: servidor

[Run]
; acesso remoto: instala o RustDesk em silêncio (fica como serviço, para aceitar a senha que o OpenSAC gera)
Filename: "{sys}\msiexec.exe"; Parameters: "/i ""{app}\acesso_remoto\rustdesk.msi"" /qn /norestart"; Components: remoto; Flags: runhidden skipifdoesntexist; StatusMsg: "Instalando o acesso remoto (RustDesk)..."
; guarda o tipo da instalação (o terminal pergunta o endereço do servidor; o servidor usa o próprio computador)
Filename: "{app}\OpenSAC.exe"; Parameters: "--modo servidor"; Components: servidor; Flags: runasoriginaluser nowait postinstall skipifsilent; Description: "Abrir o OpenSAC agora"
Filename: "{app}\OpenSAC.exe"; Parameters: "--modo terminal"; Components: not servidor; Flags: runasoriginaluser nowait postinstall skipifsilent; Description: "Abrir o OpenSAC agora"
; servidor: libera a porta 8080 só para a rede local e já deixa o servidor rodando
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""OpenSAC Servidor"" dir=in action=allow protocol=TCP localport=8080 remoteip=localsubnet"; Components: servidor; Flags: runhidden
Filename: "{app}\OpenSAC Core.exe"; Parameters: "servidor --banco ""{commonappdata}\OpenSAC\opensac.db"" --host 0.0.0.0 --porta 8080"; WorkingDir: "{commonappdata}\OpenSAC"; Components: servidor; Flags: nowait runhidden

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -Command ""Remove-MpPreference -ExclusionPath '{app}','{commonappdata}\OpenSAC' -ErrorAction SilentlyContinue"""; Flags: runhidden; RunOnceId: "defender"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM OpenSAC.exe /IM ""OpenSAC Core.exe"" /IM ""OpenSAC Vault.exe"" /IM ""OpenSAC PrintCraft.exe"" /IM ""OpenSAC Portatil.exe"" /IM ""OpenSAC Vendedor.exe"" /IM ""OpenSAC Fix.exe"""; Flags: runhidden; RunOnceId: "fechar"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""OpenSAC Servidor"""; Flags: runhidden; RunOnceId: "firewall"

[Code]
{ Windows Defender: libera só as pastas do OpenSAC antes de copiar os arquivos (se o Defender não for o
  antivírus ativo, o comando falha em silêncio e nada muda). Ao desinstalar, a liberação é retirada. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Resultado: Integer;
begin
  if CurStep = ssInstall then
    Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
      '-NoProfile -Command "Add-MpPreference -ExclusionPath ''' + ExpandConstant('{app}') + ''',''' +
      ExpandConstant('{commonappdata}\OpenSAC') + ''' -ErrorAction SilentlyContinue"',
      '', SW_HIDE, ewWaitUntilTerminated, Resultado);
end;
