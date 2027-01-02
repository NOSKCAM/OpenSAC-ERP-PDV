@echo off
rem OpenSAC: prepara o computador ANTES de instalar. Nao apaga nem desliga nada.
rem 1) Windows Defender: libera SO as pastas do OpenSAC, Open Print, Open Link VPN e Open Remote, e o instalador.
rem 2) Outros antivirus (Panda, Avast, AVG, Kaspersky, Norton...): mostra o passo a passo para liberar.
rem 3) Aviso azul do Windows: tira do instalador SO se ele for igual ao publicado (confere o SHA-256).
chcp 65001 >nul
title Preparar o computador para o OpenSAC
net session >nul 2>&1
if errorlevel 1 (
  echo Pedindo permissao de administrador...
  set "EU=%~f0"
  powershell -NoProfile -Command "Start-Process -FilePath $env:EU -Verb RunAs"
  exit /b
)
rem Aberto pelo PowerShell 7, o PowerShell do Windows herdaria a lista de modulos errada: limpa.
set "PSModulePath="
set "PASTA=%~dp0"
set "SETUP=%~dp0OpenSAC-Setup.exe"
set "LISTA=https://raw.githubusercontent.com/NOSKCAM/OpenSAC-ERP-PDV/instaladores/SHA256.txt"
echo.
echo ==== Preparar o computador para o OpenSAC ====
echo.
echo Antivirus encontrados neste computador:
set "OUTRO="
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction SilentlyContinue).displayName"`) do (
  echo   - %%A
  echo %%A | findstr /i /v "Defender" >nul && set "OUTRO=%%A"
)
echo.
echo [1] Windows Defender: liberando so as pastas dos nossos programas...
powershell -NoProfile -Command "try { Add-MpPreference -ExclusionPath ($env:ProgramFiles + '\OpenSAC'),($env:ProgramData + '\OpenSAC'),($env:ProgramFiles + '\Open Print'),($env:ProgramFiles + '\Open Link VPN'),($env:ProgramFiles + '\Open Remote'),$env:SETUP -ErrorAction Stop; Write-Host '    Pronto.' } catch { Write-Host '    O Defender nao esta ativo (outro antivirus cuida do computador). Siga o passo a passo abaixo.' }"
echo.
echo [2] Aviso do Windows: conferindo o instalador...
rem Codigo de saida: 0 = conferido e liberado; 1 = nao liberou.
powershell -NoProfile -Command "$ok=0; $ruim=0; $a=@(Get-ChildItem -LiteralPath $env:PASTA -File | Where-Object { $_.Name -match '^(OpenSAC(-Portatil)?|Open-Print|Open-Link-VPN|Open-Remote)-Setup\.exe$' }); if (-not $a) { Write-Host '    Nao achei o instalador nesta pasta. Deixe os dois arquivos juntos.'; exit 1 }; try { [Net.ServicePointManager]::SecurityProtocol='Tls12'; $l=(Invoke-WebRequest -UseBasicParsing -TimeoutSec 20 $env:LISTA).Content } catch { Write-Host '    Sem internet para conferir. Nada foi liberado.'; exit 1 }; foreach ($f in $a) { $h=(Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash; if (-not $h) { $ruim++; Write-Host ('    ' + $f.Name + ': nao consegui conferir. Nada foi liberado.') } elseif ($l -match ('(?m)^' + $h + '\s+' + [regex]::Escape($f.Name) + '\s*$')) { Unblock-File -LiteralPath $f.FullName; $ok++; Write-Host ('    ' + $f.Name + ': conferido e liberado.') } else { $ruim++; Write-Host ('    ' + $f.Name + ': NAO e igual ao publicado. Baixe de novo pelo site oficial antes de abrir.') } }; if ($ruim -or -not $ok) { exit 1 }"
set "LIBERADO=%errorlevel%"
echo.
if defined OUTRO goto outro
if "%LIBERADO%"=="0" if exist "%SETUP%" goto abrir
echo Quando o instalador estiver conferido, abra o OpenSAC-Setup.exe.
echo Se aparecer "O Windows protegeu o computador": clique em "Mais informacoes" e "Executar assim mesmo".
goto fim

:abrir
set "R="
set /p "R=Tudo certo. Abrir o instalador do OpenSAC agora? (S/N) "
if /i "%R%"=="S" start "" "%SETUP%"
goto fim

:outro
echo [3] Encontrei o antivirus: %OUTRO%
echo     Ele nao deixa nenhum programa mexer nas configuracoes dele (por seguranca),
echo     entao a liberacao e feita por voce, uma vez so:
echo.
echo   PANDA (Panda Dome / Panda Free):
echo     1. Abra o Panda (icone perto do relogio) ^> Antivirus ^> Configuracoes (engrenagem).
echo     2. "Arquivos e pastas excluidos da analise" ^> Adicionar ^> Pasta:
echo          C:\Program Files\OpenSAC
echo          C:\ProgramData\OpenSAC
echo        Se usar, adicione tambem as pastas (em C:\Program Files):
echo          Open Print, Open Link VPN e Open Remote
echo        e Adicionar ^> Arquivo: o OpenSAC-Setup.exe
echo     3. Se ja apareceu "Arquivo suspeito detectado": Panda ^> Antivirus ^> Quarentena
echo        ^> marque o arquivo do OpenSAC ^> Restaurar.
echo.
echo   AVAST / AVG:  Menu ^> Configuracoes ^> Geral ^> Excecoes ^> Adicionar excecao (as mesmas pastas).
echo   KASPERSKY:    Configuracoes ^> Ameacas e exclusoes ^> Gerenciar exclusoes ^> Adicionar.
echo   NORTON:       Configuracoes ^> Antivirus ^> Verificacoes e riscos ^> Itens a excluir.
echo.
echo   Depois abra o OpenSAC-Setup.exe de novo.
echo   Passo a passo com mais detalhes: menu Ajuda do OpenSAC ^> Passo a passo ^> Antivirus.

:fim
echo.
pause
