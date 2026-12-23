@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m src.localdb %*
) else (
    python -m src.localdb %*
)

endlocal
