"""
Configuration Django pour GeoNearby.

Toutes les valeurs sensibles ou dépendantes de l'environnement sont lues
depuis des variables d'environnement via ``django-environ`` (fichier `.env`
à la racine du dépôt, voir `.env.example`).

Points structurants :
  * base PostgreSQL/PostGIS (backend GeoDjango) ;
  * DRF avec authentification Token + Session ;
  * Celery/Redis pour les tâches longues (imports, géocodage) ;
  * CORS restreint au frontend Vue.
"""

from datetime import timedelta
from pathlib import Path

import environ
from celery.schedules import crontab

# ---------------------------------------------------------------------------
# Chemins
# ---------------------------------------------------------------------------
# BASE_DIR pointe sur backend/ (le dossier contenant manage.py).
BASE_DIR = Path(__file__).resolve().parent.parent
# La racine du dépôt contient le .env partagé avec docker-compose.
ROOT_DIR = BASE_DIR.parent

# ---------------------------------------------------------------------------
# Lecture des variables d'environnement
# ---------------------------------------------------------------------------
env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    DJANGO_CSRF_TRUSTED_ORIGINS=(list, []),
    CORS_ALLOWED_ORIGINS=(list, ["http://localhost:5173"]),
    TOKEN_TTL_SECONDS=(int, 0),
    MAX_SEARCH_RADIUS_M=(int, 50_000),
    MAX_SERVICES_PER_REQUEST=(int, 200),
    OVERPASS_CACHE_TTL=(int, 900),
    CELERY_TASK_ALWAYS_EAGER=(bool, False),
)

# Charge .env à la racine puis dans backend/ (le premier trouvé gagne).
for candidate in (ROOT_DIR / ".env", BASE_DIR / ".env"):
    if candidate.exists():
        env.read_env(str(candidate))
        break

# ---------------------------------------------------------------------------
# Sécurité
# ---------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-dev-key-change-me")
DEBUG = env("DJANGO_DEBUG")
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env("DJANGO_CSRF_TRUSTED_ORIGINS")

# En production, ces en-têtes sont posés par le reverse proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG:
    SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=False)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=31_536_000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # GeoDjango : indispensable pour les champs géospatiaux et les lookups GIS.
    "django.contrib.gis",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework.authtoken",  # Authentification par token pour /api/favorites/
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "django_celery_results",
    "django_celery_beat",
]

LOCAL_APPS = [
    "services",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",  # doit précéder CommonMiddleware
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ---------------------------------------------------------------------------
# Base de données — PostgreSQL + PostGIS
# ---------------------------------------------------------------------------
# Le backend `django.contrib.gis.db.backends.postgis` active les types
# geometry/geography et les opérateurs spatiaux (ST_DWithin, ST_Distance...).
DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": env("POSTGRES_DB", default="geonearby"),
        "USER": env("POSTGRES_USER", default="geonearby"),
        "PASSWORD": env("POSTGRES_PASSWORD", default="geonearby"),
        "HOST": env("POSTGRES_HOST", default="localhost"),
        "PORT": env("POSTGRES_PORT", default="5432"),
        # Ouvre une connexion par thread : nécessaire pour Celery en mode threads.
        "CONN_MAX_AGE": env.int("DB_CONN_MAX_AGE", default=60),
        "OPTIONS": {
            "connect_timeout": 10,
        },
        # Tests : la base de test est créée avec l'extension PostGIS activée.
        "TEST": {"NAME": env("POSTGRES_TEST_DB", default="test_geonearby")},
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Fichiers statiques et médias
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [d for d in (BASE_DIR / "static",) if d.exists()]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        # WhiteNoise : compression + cache long, adapté à la production.
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        # Lecture publique des services ; écriture réservée aux authentifiés
        # (surchargé au niveau des vues concernées).
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
    "DEFAULT_PAGINATION_CLASS": "services.pagination.StandardResultsPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", default="120/min"),
        "user": env("THROTTLE_USER", default="600/min"),
        # Portée dédiée aux recherches de proximité (requêtes coûteuses).
        "proximity": env("THROTTLE_PROXIMITY", default="240/min"),
    },
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        *(["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    ],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "GeoNearby API",
    "DESCRIPTION": (
        "API géospatiale de proximité : services classés par distance "
        "(PostGIS `ST_DWithin` + `ST_Distance`) et favoris personnels."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

# ---------------------------------------------------------------------------
# CORS — autorise uniquement le frontend Vue
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/1")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = env.int("CELERY_TASK_TIME_LIMIT", default=30 * 60)
CELERY_TASK_SOFT_TIME_LIMIT = env.int("CELERY_TASK_SOFT_TIME_LIMIT", default=25 * 60)
# En tests / développement sans worker : exécution synchrone.
CELERY_TASK_ALWAYS_EAGER = env("CELERY_TASK_ALWAYS_EAGER")
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_RESULT_EXTENDED = True
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

# Tâches périodiques : maintenance du référentiel.
# Pour ajouter un rafraîchissement Overpass récurrent, passer par l'admin
# « Periodic Tasks » (django_celery_beat) plutôt que de coder l'intervalle ici.
CELERY_BEAT_SCHEDULE = {
    "purge-inactive-services": {
        "task": "services.purge_inactive_services",
        "schedule": crontab(hour=3, minute=30),  # chaque nuit à 03h30
        "kwargs": {"days": 30},
        "options": {"expires": 3600},
    },
}

# ---------------------------------------------------------------------------
# Cache — utilisé pour espacer les appels Overpass / Nominatim
# ---------------------------------------------------------------------------
REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/2")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "TIMEOUT": 300,
    }
}

# ---------------------------------------------------------------------------
# Paramètres métier GeoNearby
# ---------------------------------------------------------------------------
GEONEARBY = {
    # Rayon maximal accepté par l'API de proximité (garde-fou anti-requête large).
    "MAX_SEARCH_RADIUS_M": env("MAX_SEARCH_RADIUS_M"),
    # Rayon utilisé si le client ne fournit pas `radius`.
    "DEFAULT_SEARCH_RADIUS_M": env.int("DEFAULT_SEARCH_RADIUS_M", default=5_000),
    # Plafond de résultats renvoyés par requête.
    "MAX_SERVICES_PER_REQUEST": env("MAX_SERVICES_PER_REQUEST"),
    # TTL du cache des réponses Overpass (secondes).
    "OVERPASS_CACHE_TTL": env("OVERPASS_CACHE_TTL"),
    # Durée de vie des tokens d'API (0 = illimité).
    "TOKEN_TTL_SECONDS": env("TOKEN_TTL_SECONDS"),
    # Services cartographiques externes.
    "OVERPASS_API_URL": env("OVERPASS_API_URL", default="https://overpass-api.de/api/interpreter"),
    "NOMINATIM_API_URL": env("NOMINATIM_API_URL", default="https://nominatim.openstreetmap.org"),
    "GEO_USER_AGENT": env("GEO_USER_AGENT", default="GeoNearby/1.0"),
}

# Taille maximale d'un import GeoJSON accepté par la tâche Celery (Mo).
DATA_UPLOAD_MAX_MEMORY_SIZE = env.int("DATA_UPLOAD_MAX_MEMORY_SIZE", default=20 * 1024 * 1024)

# ---------------------------------------------------------------------------
# Journalisation — sortie console structurée, captée par Docker/Celery
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{asctime}] {levelname} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.db.backends": {
            "level": env("SQL_LOG_LEVEL", default="WARNING"),
            "handlers": ["console"],
            "propagate": False,
        },
        "services": {
            "level": env("LOG_LEVEL", default="INFO"),
            "handlers": ["console"],
            "propagate": False,
        },
    },
}
