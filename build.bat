@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=.venv\Scripts\python.exe"

if exist "%PYTHON%" goto :deps

echo [1/6] Criando ambiente virtual .venv ...
where py >nul 2>nul
if errorlevel 1 (
    python -m venv .venv
) else (
    py -3 -m venv .venv
)
if errorlevel 1 goto :erro
set "PYTHON=.venv\Scripts\python.exe"

:deps
echo [2/6] Instalando dependencias de execucao e empacotamento ...
"%PYTHON%" -m pip install --upgrade pip
if errorlevel 1 goto :erro
"%PYTHON%" -m pip install -r requirements-dev.txt
if errorlevel 1 goto :erro

echo [3/6] Gerando icone (se necessario) ...
if not exist "assets\icon.ico" (
    "%PYTHON%" tools\make_icon.py
    if errorlevel 1 goto :erro
)

echo [4/6] Limpando artefatos anteriores ...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [5/6] Empacotando com PyInstaller ...
"%PYTHON%" -m PyInstaller --noconfirm --clean --windowed ^
  --name Corrupoliticos ^
  --icon "assets\icon.ico" ^
  --add-data "schema.sql;." ^
  --add-data "assets;assets" ^
  --add-data "web;web" ^
  --collect-submodules mysql.connector ^
  --collect-all matplotlib ^
  --hidden-import matplotlib.backends.backend_qtagg ^
  run.py
if errorlevel 1 goto :erro

echo [6/6] Concluido.
echo Executavel: dist\Corrupoliticos\Corrupoliticos.exe
echo.
echo Dica: o .exe abre a janela de configuracao do MySQL no primeiro uso.
goto :fim

:erro
echo.
echo ERRO: o empacotamento falhou. Veja as mensagens acima.
exit /b 1

:fim
endlocal
