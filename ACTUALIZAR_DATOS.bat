@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto falta
".venv\Scripts\python.exe" -m nba_stats check-install
if errorlevel 1 goto error
echo Actualiza la fuente NBA_SOURCE. NBA.com no necesita clave; API-SPORTS consume cuota.
echo Conserva el progreso entre ejecuciones. API-Ninjas no se consulta aqui.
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
