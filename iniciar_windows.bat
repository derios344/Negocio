@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Primero ejecuta instalar_windows.bat.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" manage.py migrate
if errorlevel 1 goto error

echo.
echo Negocio esta disponible en esta PC: http://127.0.0.1:8000/
echo Desde la red local, usa http://IP-DE-ESTA-PC:8000/
echo Deja esta ventana abierta mientras uses el sistema.
echo Para detener el servidor, presiona Ctrl+C.
echo.
".venv\Scripts\python.exe" manage.py runserver 0.0.0.0:8000 --noreload
exit /b %errorlevel%

:error
echo.
echo No se pudo iniciar. Revisa el error anterior.
pause
exit /b 1
