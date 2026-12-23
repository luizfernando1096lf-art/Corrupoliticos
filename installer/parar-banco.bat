@echo off
setlocal
cd /d "%~dp0"
echo Encerrando o banco local do Corrupoliticos...
start "" /wait "%~dp0Corrupoliticos.exe" --localdb stop
echo.
echo Pronto. Esta janela fechara em 3 segundos.
timeout /t 3 /nobreak >nul
endlocal
