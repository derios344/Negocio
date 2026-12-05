web: DJANGO_DEBUG=0 python manage.py migrate --noinput && DJANGO_DEBUG=0 python manage.py collectstatic --noinput && DJANGO_DEBUG=0 gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
