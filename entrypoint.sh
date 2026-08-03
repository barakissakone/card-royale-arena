#!/bin/sh
set -e

echo "Application des migrations..."
python manage.py migrate --noinput

echo "Demarrage : $@"
exec "$@"
