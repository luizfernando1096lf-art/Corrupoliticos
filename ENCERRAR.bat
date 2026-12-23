@echo off
setlocal EnableExtensions
chcp 65001 >nul
pushd "%~dp0"
title Corrupoliticos - encerrar banco

echo.
echo Encerrando o banco de dados local do Corrupoliticos...
echo.
call "%~dp0localdb.bat" stop
echo.
echo Pressione qualquer tecla para fechar esta janela...
pause >nul
popd
