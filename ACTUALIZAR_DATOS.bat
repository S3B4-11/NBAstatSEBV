@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto falta
echo Consulta API-NBA y consume cuota gratuita. Conserva el progreso entre ejecuciones.
".venv\Scripts\python.exe" -m nba_stats sync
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
