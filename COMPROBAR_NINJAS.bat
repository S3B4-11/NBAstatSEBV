@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto falta
echo Verifica calendario y plantilla con API-Ninjas. Consume hasta 2 consultas de su cuota.
echo Lee NINJAS_API_KEY del .env privado. No guarda respuestas ni modifica el entrenamiento.
".venv\Scripts\python.exe" -m nba_stats audit-ninjas
if errorlevel 1 goto error
pause
exit /b 0
:falta
echo Ejecuta primero CONFIGURAR_WINDOWS.bat.
:error
echo Comprobacion incompleta. Revisa el mensaje anterior, sin compartir claves.
pause
exit /b 1
