@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
title NBAstatSEBV - Configuracion privada

if not exist "pyproject.toml" goto carpeta_incorrecta
echo Configurando NBAstatSEBV en esta carpeta:
echo "%CD%"
echo.

rem No confiar solo en --version ni en el codigo de salida del lanzador.
rem Se exige que un interprete compatible ejecute codigo y devuelva una ruta real.
set "NBA_PYTHON="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
if not exist ".venv\Scripts\python.exe" goto detectar_python
for /f "delims=" %%P in ('.venv\Scripts\python.exe -c "import sys; sys.exit(7) if sys.version_info[:2] not in [(3,11),(3,12),(3,13)] else print(sys.executable)" 2^>nul') do if exist "%%P" set "NBA_PYTHON=%%P"
if defined NBA_PYTHON goto instalar
echo El entorno .venv existente no usa una version compatible de Python.
echo Renombra la carpeta .venv como .venv_anterior y vuelve a ejecutar este archivo.
echo Conserva .env: tus claves no deben borrarse ni moverse a GitHub.
goto error

:detectar_python
for /f "delims=" %%P in ('py -3.12 -c "import sys; sys.exit(7) if sys.version_info[:2] not in [(3,11),(3,12),(3,13)] else print(sys.executable)" 2^>nul') do if exist "%%P" set "NBA_PYTHON=%%P"
if defined NBA_PYTHON goto crear_entorno
for /f "delims=" %%P in ('py -3.13 -c "import sys; sys.exit(7) if sys.version_info[:2] not in [(3,11),(3,12),(3,13)] else print(sys.executable)" 2^>nul') do if exist "%%P" set "NBA_PYTHON=%%P"
if defined NBA_PYTHON goto crear_entorno
for /f "delims=" %%P in ('py -3.11 -c "import sys; sys.exit(7) if sys.version_info[:2] not in [(3,11),(3,12),(3,13)] else print(sys.executable)" 2^>nul') do if exist "%%P" set "NBA_PYTHON=%%P"
if defined NBA_PYTHON goto crear_entorno
for /f "delims=" %%P in ('python -c "import sys; sys.exit(7) if sys.version_info[:2] not in [(3,11),(3,12),(3,13)] else print(sys.executable)" 2^>nul') do if exist "%%P" set "NBA_PYTHON=%%P"
if not defined NBA_PYTHON goto falta_python

:crear_entorno
echo Python compatible detectado:
echo "%NBA_PYTHON%"
"%NBA_PYTHON%" -m venv .venv
if errorlevel 1 goto error
if not exist ".venv\Scripts\python.exe" goto error

:instalar
if /i "%~1"=="--check-python" (
    ".venv\Scripts\python.exe" -c "import sys; print('Python compatible:', sys.version.split()[0]); sys.exit(0 if sys.version_info[:2] in [(3,11),(3,12),(3,13)] else 1)"
    exit /b
)
".venv\Scripts\python.exe" -m pip install -e "."
if errorlevel 1 goto error
".venv\Scripts\python.exe" -m nba_stats setup
if errorlevel 1 goto error
echo.
echo Instalacion terminada. Se abrira el archivo PRIVADO .env.
echo NBA.com no necesita clave. NINJAS_API_KEY es opcional y va solo en este .env.
echo Guarda desde Archivo - Guardar y cierra el editor.
echo No copies las claves a .env.example ni a GitHub.
echo.
start /wait "" notepad.exe ".env"
echo Despues ejecuta ACTUALIZAR_DATOS.bat para consultar tus APIs.
echo Para ver la app, ejecuta ABRIR_APP.bat.
pause
exit /b 0

:carpeta_incorrecta
echo Extrae el ZIP completo antes de ejecutar este archivo.
goto error

:falta_python
echo No se encontro Python 3.11, 3.12 o 3.13. Se recomienda Python 3.12.
echo.
echo Si tienes Python Install Manager, abre Simbolo del sistema y ejecuta:
echo     py install 3.12
echo Al terminar, cierra esta ventana y abre CONFIGURAR_WINDOWS.bat otra vez.
echo No necesitas desinstalar otra version de Python.
echo Sin Install Manager, la instalacion oficial esta en:
echo https://www.python.org/downloads/
goto error

:error
echo.
echo No se completo la configuracion. Revisa el error anterior.
echo Las claves no deben aparecer en capturas ni mensajes.
if /i "%~1"=="--check-python" exit /b 1
pause
exit /b 1
