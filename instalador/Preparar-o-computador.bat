@echo off
rem OpenSAC: prepara o computador ANTES de instalar. Nao apaga nem desliga nada.
rem 1) Windows Defender: libera SO as pastas do OpenSAC e o arquivo do instalador.
rem 2) Outros antivirus (Panda, Avast, AVG, Kaspersky, Norton...): mostra o passo a passo para liberar.
chcp 65001 >nul
title Preparar o computador para o OpenSAC
net session >nul 2>&1
if errorlevel 1 (
  echo Pedindo permissao de administrador...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
set "SETUP=%~dp0OpenSAC-Setup.exe"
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
echo [1] Windows Defender: liberando so as pastas do OpenSAC...
powershell -NoProfile -Command "try { Add-MpPreference -ExclusionPath ($env:ProgramFiles + '\OpenSAC'),($env:ProgramData + '\OpenSAC'),'%SETUP%' -ErrorAction Stop; Write-Host '    Pronto.' } catch { Write-Host '    O Defender nao esta ativo (outro antivirus cuida do computador). Siga o passo [2].' }"
echo.
if defined OUTRO goto outro
echo Tudo certo. Agora abra o OpenSAC-Setup.exe.
echo Se aparecer "O Windows protegeu o computador": clique em "Mais informacoes" e "Executar assim mesmo".
goto fim

:outro
echo [2] Encontrei o antivirus: %OUTRO%
echo     Ele nao deixa nenhum programa mexer nas configuracoes dele (por seguranca),
echo     entao a liberacao e feita por voce, uma vez so:
echo.
echo   PANDA (Panda Dome / Panda Free):
echo     1. Abra o Panda (icone perto do relogio) ^> Antivirus ^> Configuracoes (engrenagem).
echo     2. "Arquivos e pastas excluidos da analise" ^> Adicionar ^> Pasta:
echo          C:\Program Files\OpenSAC
echo          C:\ProgramData\OpenSAC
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
