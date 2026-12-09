@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto falta
echo Comprueba NBA_SOURCE. NBA.com no necesita clave; API-SPORTS consume cuota.
".venv\Scripts\python.exe" -m nba_stats audit
if errorlevel 1 goto error
echo Operacion completada.
pause
exit /b 0
:falta
echo Ejecuta primero CONFIGURAR_WINDOWS.bat.
:error
echo Operacion incompleta. Revisa el mensaje anterior, sin compartir claves.
pause
exit /b 1
