@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo No se encontro el entorno virtual.
    echo Ejecuta primero instalar_windows.bat.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" manage.py crear_usuario
if errorlevel 1 goto error

echo.
pause
exit /b 0

:error
echo.
echo No se pudo crear el usuario. Revisa el mensaje anterior.
pause
exit /b 1
