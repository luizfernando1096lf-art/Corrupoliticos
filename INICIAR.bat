@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "CORRUPOLITICOS_LAUNCHER=1"
pushd "%~dp0"
title Corrupoliticos

rem Localiza um Python para iniciar o assistente de preparacao.
where py >nul 2>nul
if errorlevel 1 goto :tentar_python
py -3 "tools\bootstrap.py" %*
set "CODE=%errorlevel%"
goto :fim

:tentar_python
where python >nul 2>nul
if errorlevel 1 goto :sem_python
python "tools\bootstrap.py" %*
set "CODE=%errorlevel%"
goto :fim

:sem_python
echo.
echo ==============================================================
echo   PYTHON NAO ENCONTRADO
echo ==============================================================
echo.
echo   Instale o Python 3.11 ou superior:
echo   https://www.python.org/downloads/
echo.
echo   Durante a instalacao, marque a opcao
echo   "Add python.exe to PATH".
echo.
set "CODE=1"

:fim
if not "%CODE%"=="0" (
    echo.
    echo Pressione qualquer tecla para fechar esta janela...
    pause >nul
) else (
    timeout /t 3 /nobreak >nul 2>nul
)
popd
exit /b %CODE%
