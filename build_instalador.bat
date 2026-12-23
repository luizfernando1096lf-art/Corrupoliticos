@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=.venv\Scripts\python.exe"

if exist "%PYTHON%" goto :deps

echo [1/2] Criando ambiente virtual .venv ...
where py >nul 2>nul
if errorlevel 1 (
    python -m venv .venv
) else (
    py -3 -m venv .venv
)
if errorlevel 1 goto :erro
set "PYTHON=.venv\Scripts\python.exe"

:deps
echo [2/2] Instalando/atualizando dependencias de desenvolvimento ...
"%PYTHON%" -m pip install --disable-pip-version-check -r requirements-dev.txt
if errorlevel 1 goto :erro

echo.
echo Gerando executavel e instalador ...
"%PYTHON%" tools\build_instalador.py %*
if errorlevel 1 goto :erro

echo.
echo Concluido. No GitHub Actions, o workflow de release tambem gera o instalador.
goto :fim

:erro
echo.
echo ERRO: nao foi possivel gerar o instalador. Veja as mensagens acima.
exit /b 1

:fim
endlocal
