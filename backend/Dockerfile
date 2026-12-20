# ---------------------------------------------------------------------------
# GeoNearby — image backend (Django + GeoDjango + Celery)
# ---------------------------------------------------------------------------
# L'image de base `postgis/postgis` n'est pas adaptée : on part d'une image
# Python et on installe les bibliothèques GEOS/GDAL/PROJ requises par GeoDjango.
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS base

# --- Bibliothèques géospatiales ---------------------------------------------
# libgdal  : lecture/écriture des formats géographiques (GeoJSON, Shapefile...)
# libgeos  : opérations géométriques (utilisées par dwithin / Distance)
# libproj  : reprojection entre systèmes de coordonnées
# binutils : requis par certaines roues binaires
RUN apt-get update && apt-get install -y --no-install-recommends \
        binutils \
        libgdal-dev \
        libgeos-dev \
        libproj-dev \
        gdal-bin \
        proj-bin \
        curl \
        # psycopg (driver PostgreSQL) en mode binaire n'exige pas de compilation,
        # mais libpq reste utile pour les outils de diagnostic.
        libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Variables d'environnement Python.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# --- Dépendances Python ------------------------------------------------------
# Copiées seules d'abord pour tirer parti du cache de couches Docker.
COPY requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install -r requirements.txt

# --- Code applicatif ---------------------------------------------------------
COPY . /app

# Répertoires d'exécution (statiques collectés, médias, imports GeoJSON).
RUN mkdir -p /app/staticfiles /app/media && \
    useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Sonde de disponibilité utilisée par docker-compose.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://localhost:8000/health/ || exit 1

# Commande par défaut : serveur de développement.
# En production, surcharger par gunicorn (voir docker-compose.yml).
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
