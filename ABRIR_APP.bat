@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto falta
echo Conserva esta ventana abierta mientras usas la app.
".venv\Scripts\python.exe" -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.headless false
if errorlevel 1 pause
exit /b
:falta
echo Ejecuta primero CONFIGURAR_WINDOWS.bat.
pause
exit /b 1
