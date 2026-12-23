@echo off
setlocal
cd /d "%~dp0"

set "PYTHON=.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo Ambiente nao encontrado. Execute INICIAR.bat uma vez antes.
    pause
    exit /b 1
)

echo Iniciando a API do Corrupoliticos em http://127.0.0.1:8000/
echo Interface web: http://127.0.0.1:8000/
echo Documentacao:  http://127.0.0.1:8000/api/docs
echo.
echo Pressione Ctrl+C para encerrar.
echo.

"%PYTHON%" -m src.api.server --host 127.0.0.1 --port 8000 %*
set "CODIGO=%ERRORLEVEL%"
echo.
if not "%CODIGO%"=="0" echo A API terminou com codigo %CODIGO%.
pause
endlocal
