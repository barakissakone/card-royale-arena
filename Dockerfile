# syntax=docker/dockerfile:1
FROM python:3.11-slim AS base

# Empeche Python d'ecrire des .pyc et force la sortie non bufferisee (logs Docker propres)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependances systeme minimales pour psycopg2 (client PostgreSQL)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Windows/Git peut parfois enregistrer entrypoint.sh avec des fins de ligne
# CRLF (\r\n) au lieu de LF - le script plante alors silencieusement des sa
# premiere ligne sous Linux (erreur "exit status 128" typique sur Render).
# On force la normalisation ici, quel que soit l'etat du fichier a l'arrivee.
RUN sed -i 's/\r$//' entrypoint.sh && chmod +x entrypoint.sh

# Utilisateur non-root pour l'execution de l'application (securite)
RUN groupadd -r django && useradd -r -g django django \
    && mkdir -p /app/staticfiles \
    && chown -R django:django /app

USER django

# Collecte des fichiers statiques a la construction de l'image (SECRET_KEY factice,
# suffisant car collectstatic ne touche pas a la base de donnees)
RUN SECRET_KEY=build-time-only DEBUG=False python manage.py collectstatic --noinput

# EXPOSE est indicatif seulement (Render/Heroku-style ignorent ce port fixe et
# imposent le leur via la variable PORT, geree dynamiquement par entrypoint.sh)
EXPOSE 8000

ENTRYPOINT ["./entrypoint.sh"]
