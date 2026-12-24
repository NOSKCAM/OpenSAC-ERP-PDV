@echo off
rem Gera o OpenSAC.exe (pasta dist\OpenSAC) e o instalador (Output\OpenSAC-Setup.exe).
rem Precisa: Python 3.12 64 bits (python.org, marque "Add to PATH") e Inno Setup 6 (jrsoftware.org).
rem Rode este arquivo de dentro da pasta "instalador" do projeto.
setlocal
cd /d "%~dp0\.."
if not exist .venv-build (python -m venv .venv-build || goto erro)
call .venv-build\Scripts\activate.bat || goto erro
python -m pip install --upgrade pip pyinstaller firebird-driver cryptography pillow || goto erro
pyinstaller --noconfirm --clean --windowed --name OpenSAC --icon instalador\opensac.ico ^
  --paths . ^
  --add-data "opensac_terminal\assets;opensac_terminal\assets" ^
  --add-data "opensac_server\web;opensac_server\web" ^
  --collect-submodules opensac_core --collect-submodules opensac_server --collect-submodules opensac_terminal ^
  --collect-submodules opensac_backup --collect-submodules opensac_vendedor --collect-submodules opensac_vault --collect-submodules opensac_printcraft ^
  --collect-submodules firebird ^
  instalador\opensac.py || goto erro
rem programas separados: copias do OpenSAC.exe; o nome do .exe diz o que abrir (ver instalador\opensac.py)
for %%n in (Vault PrintCraft Core Fix) do copy /y dist\OpenSAC\OpenSAC.exe "dist\OpenSAC\OpenSAC %%n.exe" >nul || goto erro
python instalador\icones_exe.py dist\OpenSAC || goto erro
rem OpenSAC Portatil: programa e instalador proprios, pequenos
pyinstaller --noconfirm --clean --windowed --name "OpenSAC Portatil" --icon instalador\opensac.ico --paths . --add-data "opensac_terminal\assets;opensac_terminal\assets" --exclude-module opensac_server --exclude-module opensac_vault --exclude-module opensac_backup --exclude-module opensac_printcraft --exclude-module cryptography --exclude-module firebird --exclude-module PIL --exclude-module numpy instalador\portatil.py || goto erro
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (echo Inno Setup 6 nao encontrado: instale e rode de novo. O programa ja esta em dist\OpenSAC & goto fim)
%ISCC% instalador\opensac.iss || goto erro
%ISCC% instalador\portatil.iss || goto erro
echo.
echo PRONTO: instalador\Output\OpenSAC-Setup.exe e OpenSAC-Portatil-Setup.exe
goto fim
:erro
echo.
echo DEU ERRO no passo acima. Tire um print desta janela e mande.
:fim
pause
