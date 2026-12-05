#!/usr/bin/env python3
import os
import sys

def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    # Uso local: si no se definió DJANGO_DEBUG, manage.py (runserver, tests,
    # migrate) trabaja en modo desarrollo. El servidor de producción entra por
    # config/wsgi.py o config/asgi.py, que NO activan DEBUG. En producción,
    # definí DJANGO_DEBUG=0 también para los comandos de manage.py.
    os.environ.setdefault("DJANGO_DEBUG", "1")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "No se pudo importar Django. ¿Instalaste las dependencias con "
            "'python -m pip install -r requirements.txt' dentro del entorno virtual?"
        ) from exc
    execute_from_command_line(sys.argv)

if __name__ == "__main__":
    main()
