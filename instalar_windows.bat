@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    echo No se encontro el lanzador de Python "py".
    echo Instala Python 3 desde https://www.python.org/downloads/windows/
    echo y marca la opcion "Add python.exe to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto error
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto error
".venv\Scripts\python.exe" manage.py migrate
if errorlevel 1 goto error
".venv\Scripts\python.exe" manage.py createsuperuser
if errorlevel 1 goto error
".venv\Scripts\python.exe" manage.py check
if errorlevel 1 goto error

echo.
echo Instalacion completada. Para iniciar el sistema, ejecuta iniciar_windows.bat.
pause
exit /b 0

:error
echo.
echo Ocurrio un error. Revisa el mensaje anterior y vuelve a ejecutar este archivo.
pause
exit /b 1
