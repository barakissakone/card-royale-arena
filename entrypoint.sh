#!/bin/sh
set -e

echo "Application des migrations..."
python manage.py migrate --noinput

# Render (et la plupart des PaaS) imposent leur propre port via la variable
# d'environnement PORT - en local avec docker-compose, elle n'est pas
# definie, donc on retombe sur 8000 comme avant.
PORT="${PORT:-8000}"

echo "Demarrage de gunicorn sur le port $PORT..."
exec gunicorn mysite.wsgi:application --bind "0.0.0.0:$PORT" --workers 3
