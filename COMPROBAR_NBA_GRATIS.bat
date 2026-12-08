@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto falta
".venv\Scripts\python.exe" "scripts\comprobar_nba_gratis.py"
if errorlevel 1 goto error
pause
exit /b 0
:falta
echo Ejecuta primero CONFIGURAR_WINDOWS.bat.
:error
echo No se completo la comprobacion. No compartas claves.
pause
exit /b 1
