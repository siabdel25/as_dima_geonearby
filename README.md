# GeoNearby

**PWA géospatiale de localisation de services de proximité.**

GeoNearby affiche sur une carte interactive les services les plus proches de
l'utilisateur (pharmacies, hôtels, restaurants, garages, hôpitaux, commerces,
etc.), triés par distance calculée côté serveur par PostGIS. L'application
permet également à un utilisateur authentifié d'enregistrer ses propres points
favoris (« Ma voiture est garée ici ») et de les retrouver d'une session à
l'autre. Installable sur mobile, elle reste partiellement utilisable hors
ligne grâce à son Service Worker.

Le projet est composé d'une API Django REST géospatiale (GeoDjango), d'un
frontend Vue 3 progressif et d'une chaîne de traitement asynchrone Celery pour
les imports de données OpenStreetMap.

---

## Aperçu et fonctionnalités

Les fonctionnalités sont organisées selon les exigences fonctionnelles du
cahier des charges.

### F1 — Localisation et recherche de proximité

- Position de l'utilisateur obtenue via l'API de géolocalisation du navigateur
  (`useGeolocation.js`), avec repli sur le centre de Paris et saisie manuelle
  par clic sur la carte.
- Affichage des services sur une carte Leaflet, regroupés par catégories
  prédéfinies : commerce de proximité, hôtel, restaurant, garage, pharmacie,
  clinique/hôpital, stade, police, banque, école, station-service, parking.
- Distance de chaque service calculée et **triée côté serveur** par PostGIS
  (`ST_DWithin` puis `ST_Distance`), exprimée en mètres.
- Rayon de recherche ajustable de 500 m à 50 km.

### F2 — CRUD des favoris personnels

- Ajout d'un point sur la carte avec libellé, catégorie personnalisée
  facultative, notes et couleur.
- Liste, modification et suppression de ses propres favoris.
- Chaque favori est stocké avec ses coordonnées géographiques (Point WGS84) et
  rattaché à son utilisateur propriétaire.
- Isolation stricte : le queryset est toujours filtré par `request.user`
  (`FavoriteQuerySet.for_user`), et `perform_create` impose le propriétaire.

### F3 — Filtrage dynamique

- Pastilles par catégorie (`CategoryChips.vue`) avec le nombre de services
  **du rayon courant** (`/api/services/facets/`).
- Filtrage appliqué à deux niveaux : côté serveur via le paramètre
  `category` (slugs séparés par des virgules) et côté client pour une réaction
  instantanée sans appel réseau.
- Recherche textuelle sur le nom, l'adresse et la ville.

### F4 — Fonctionnalités PWA

- **Installabilité** : manifeste web complet (nom, `short_name`, couleurs,
  icônes dont une icône *maskable*, raccourcis applicatifs « Autour de moi »
  et « Mes favoris »).
- **Mode hors ligne partiel** : precache de l'app shell, tuiles OSM déjà
  consultées conservées, réponses API servies depuis le cache en cas de
  coupure réseau.
- Mise à jour automatique du Service Worker (`registerType: 'autoUpdate'`).
- Raccourcis d'application : « Autour de moi », « Je me gare ici » (`/?park=1`)
  et « Mes lieux ».
- Le cache API du Service Worker est vidé à la déconnexion : il est indexé par
  URL et non par utilisateur, les favoris d'un compte ne doivent pas rester
  lisibles hors-ligne par le suivant.

### F5 — Mes lieux, étiquettes, parking et historique

- **Types de lieu** : lieu, parking, domicile, travail, autre — chacun avec son
  pictogramme (le parking est un « P » jaune, reconnaissable sur la carte).
- **Étiquettes personnelles** (`boulot`, `week-end`…) créées à la volée à la
  saisie, réutilisées en un tap, utilisables comme filtres.
- **« Je me gare ici »** : un geste enregistre la position GPS. La carte
  « Ma voiture » affiche le temps écoulé, la distance de retour (recalculée en
  direct), la direction, le niveau/la place saisis et l'échéance du
  stationnement payé. Un seul parking est actif : en enregistrer un nouveau
  archive le précédent.
- **Historique (« traces »)** : ranger un lieu ne le supprime pas ; il rejoint
  l'historique, regroupé par jour, restaurable, et visible estompé sur la carte.
  La suppression définitive reste une action distincte, confirmée.

### F6 — Itinéraire dans les applications de cartographie

- Chaque service et chaque favori expose un objet `links` construit côté
  serveur : fiche Google Maps, itinéraire à pied / en voiture / en transports,
  Waze, Apple Plans et URI `geo:`.
- Le bouton principal « Itinéraire » ouvre Google Maps ; un menu propose les
  autres applications et le partage (feuille de partage native, sinon copie).

### F7 — Exploration enrichie

- **Le plus proche, par catégorie** (`/api/services/nearest/`) : la réponse
  directe à « où est la pharmacie la plus proche ? ».
- **Compteurs dans le rayon** (`/api/services/facets/`) sur les filtres.
- Recherche texte côté serveur (`q`) et recherche d'adresse (géocodage via le
  backend) pour explorer autour d'un autre endroit.

---

## Architecture

```
                        +--------------------------------------+
                        |      Navigateur (mobile / desktop)   |
                        |  PWA Vue 3 + Leaflet + Bootstrap 5   |
                        |  Service Worker (Workbox)            |
                        +------------------+-------------------+
                                           |
                        HTTPS / JSON (axios, token DRF)
                                           |
                                           v
                        +------------------+-------------------+
                        |       API Django REST (DRF)          |
                        |  GeoDjango — /api/services/          |
                        |  Auth Token — /api/auth/             |
                        +----+---------------------------+-----+
                             |                           |
              SQL / psycopg 3|                           | tâches .delay()
                             v                           v
          +------------------+--------+      +-----------+--------------+
          |  PostgreSQL 16 + PostGIS  |      |   Redis 7 (broker +      |
          |  3.4                      |      |   backend de résultats   |
          |  geography(Point,4326)    |      |   + cache applicatif)    |
          |  index GiST               |      +-----------+--------------+
          +---------------------------+                  |
                                                         v
                                        +----------------+----------------+
                                        |        Celery 5.4               |
                                        |  worker  : imports GeoJSON,     |
                                        |            Overpass, géocodage  |
                                        |  beat    : purge nocturne 03h30 |
                                        +----------------+----------------+
                                                         |
                                                         v
                                        +----------------+----------------+
                                        |  Sources externes OSM           |
                                        |  Overpass API / Nominatim       |
                                        +---------------------------------+
```

Le flux d'une recherche de proximité :

1. le navigateur obtient la position GPS (ou un clic sur la carte) ;
2. `mapStore.fetchNearbyServices()` appelle `GET /api/services/?lat&lon&radius` ;
3. Django valide les bornes (`ProximityQuerySerializer`), construit le
   `QuerySet` : `dwithin` (filtre indexé GiST) → `Distance` (annotation) →
   filtres métier → tri par distance → plafond de résultats ;
4. PostGIS exécute la requête sur l'index spatial et renvoie les services
   annotés de leur distance en mètres ;
5. Leaflet affiche les marqueurs, la liste latérale affiche les résultats.

### Arborescence du dépôt

```
dimaGeoNearby/
├── backend/
│   ├── config/
│   │   ├── settings.py            # PostGIS, DRF, Celery, CORS, cache Redis
│   │   ├── urls.py                # /api/, /api/docs/, /admin/, /health/
│   │   ├── celery.py              # Application Celery
│   │   ├── asgi.py / wsgi.py
│   │   └── __init__.py
│   ├── services/
│   │   ├── models.py              # Category, Service, Favorite
│   │   ├── views.py               # Vues DRF (proximité, favoris, auth)
│   │   ├── serializers.py         # Entrées/sorties lat/lon, distance
│   │   ├── urls.py                # Routeur DRF
│   │   ├── tasks.py               # Tâches Celery (imports, géocodage, purge)
│   │   ├── permissions.py         # IsAdminOrReadOnly, IsOwner
│   │   ├── pagination.py
│   │   ├── admin.py / signals.py / apps.py
│   │   ├── migrations/
│   │   ├── management/commands/
│   │   │   ├── seed_categories.py
│   │   │   └── import_services.py
│   │   └── tests/                 # 57 tests (test_api.py, test_features.py)
│   ├── scripts/init-db.sql        # Activation des extensions PostGIS
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── Dockerfile
│   └── manage.py
├── frontend/
│   ├── src/
│   │   ├── components/            # MapView, ParkingCard, PlaceCard, FavoriteCard,
│   │   │                          # CategoryChips, NearestStrip, SaveSpotSheet,
│   │   │                          # TagInput, MapLinksMenu, ToastHost, AuthModal
│   │   ├── views/                 # HomeView.vue, FavoritesView.vue (lieux + historique)
│   │   ├── stores/                # mapStore, authStore, favoritesStore
│   │   ├── composables/           # useGeolocation.js, useToast.js
│   │   ├── utils/                 # format, kinds, maps, geo
│   │   ├── services/api.js        # Client axios centralisé
│   │   ├── router/index.js
│   │   ├── assets/main.css
│   │   ├── App.vue / main.js
│   ├── public/icons/              # 192, 512, maskable, favicon
│   ├── vite.config.js             # Configuration PWA + Workbox
│   ├── nginx.conf                 # Service SPA, sw.js en no-store
│   ├── package.json
│   ├── Dockerfile
│   └── .env.example
├── docker-compose.yml             # db, redis, backend, worker, beat, frontend
├── .env.example
├── CLAUDE.md
└── README.md
```

---

## Stack technique

| Couche | Technologie | Version | Rôle |
| --- | --- | --- | --- |
| Backend | Django | 5.1.4 | Framework web, ORM, admin |
| Backend | GeoDjango | (inclus) | Champs et requêtes géospatiaux |
| Backend | Django REST Framework | 3.15.2 | API REST, pagination, throttling |
| Backend | drf-spectacular | 0.28.0 | Schéma OpenAPI 3 + Swagger UI |
| Backend | psycopg | 3.2.3 | Driver PostgreSQL (recommandé Django 5) |
| Base de données | PostgreSQL + PostGIS | 16 / 3.4 | Stockage géospatial, index GiST |
| Asynchrone | Celery | 5.4.0 | Imports, géocodage, maintenance |
| Asynchrone | Redis | 7 (alpine) | Broker Celery, résultats, cache |
| Asynchrone | django-celery-beat | 2.7.0 | Planification des tâches périodiques |
| Frontend | Vue | 3.5.13 | Interface (Composition API) |
| Frontend | Vite | 6.0.7 | Build, HMR, découpage des chunks |
| Frontend | @vue-leaflet/vue-leaflet | 0.10.1 | Intégration Leaflet déclarative |
| Frontend | Leaflet | 1.9.4 | Carte interactive |
| Frontend | Bootstrap + Bootstrap Icons | 5.3.3 / 1.11.3 | Mise en page responsive, icônes |
| Frontend | Pinia | 2.3.0 | État global (carte, auth, favoris) |
| Frontend | vue-router | 4.5.0 | Routage SPA (lazy loading) |
| Frontend | axios | 1.7.9 | Client HTTP, intercepteurs |
| PWA | vite-plugin-pwa + Workbox | 0.21.1 / 7.3.0 | Manifeste et Service Worker |
| Production | gunicorn / WhiteNoise | 23.0.0 / 6.8.2 | Serveur WSGI, fichiers statiques |
| Données carto | OpenStreetMap / Overpass / Nominatim | — | Tuiles, POI, géocodage |

---

## Prérequis

### Avec Docker (recommandé)

- **Docker Engine** 24 ou supérieur
- **Docker Compose** v2 (`docker compose`, commande intégrée)
- Environ 4 Go d'espace disque disponible pour les images et les volumes

### Pour un développement local sans Docker

- **Python** 3.12 ou supérieur
- **Node.js** 20 ou supérieur et **npm**
- **Bibliothèques géospatiales** requises par GeoDjango :
  - Debian/Ubuntu : `sudo apt install binutils libgdal-dev libgeos-dev libproj-dev gdal-bin proj-bin`
  - macOS (Homebrew) : `brew install gdal geos proj`
- **PostgreSQL 16** avec l'extension **PostGIS 3.4** installée
- **Redis 7** accessible en local (broker Celery et cache applicatif)

---

## Démarrage rapide avec Docker

```bash
# 1. Cloner le dépôt
git clone <url-du-depot> dimaGeoNearby
cd dimaGeoNearby

# 2. Créer le fichier d'environnement
cp .env.example .env

# 3. Construire et démarrer l'ensemble des services
docker compose up -d --build

# 4. Appliquer les migrations (PostGIS active les extensions via init-db.sql)
docker compose exec backend python manage.py migrate

# 5. Initialiser les catégories et un jeu de services de démonstration
docker compose exec backend python manage.py seed_categories --with-services
docker compose exec backend python manage.py ensure_postgis   # vérifie/active PostGIS

# 6. Créer un compte administrateur (pour l'admin Django et les imports)
docker compose exec backend python manage.py createsuperuser
```

Les migrations sont également appliquées automatiquement au démarrage du
conteneur `backend` (voir `command` dans [docker-compose.yml](docker-compose.yml)).

### Points d'accès

Les ports ci-dessous sont les valeurs **par défaut**. Ils sont configurables via
`*_HOST_PORT` dans `.env` (voir [Conflits de ports](#conflits-de-ports)).

| Service | URL | Description |
| --- | --- | --- |
| API | <http://localhost:8000/api/> | Racine de l'API REST browseable |
| Swagger | <http://localhost:8000/api/docs/> | Documentation OpenAPI interactive |
| Schéma OpenAPI | <http://localhost:8000/api/schema/> | Schéma brut (YAML/JSON) |
| Admin Django | <http://localhost:8000/admin/> | Gestion des catégories, services, utilisateurs |
| PWA | <http://localhost:8080/> | Application Vue servie par nginx |
| Santé | <http://localhost:8000/health/> | Sonde de disponibilité |
| PostgreSQL | `localhost:5432` | Base `geonearby` (exposée pour `manage.py` hors conteneur) |
| Redis | `localhost:6379` | Broker et cache |

### Conflits de ports

Si `docker compose up` échoue avec :

```text
failed to bind host port 0.0.0.0:6379/tcp: address already in use
```

c'est qu'un autre projet occupe le port sur votre machine. **Cela ne concerne
que l'accès depuis l'hôte** : les conteneurs communiquent entre eux via le
réseau Docker interne (noms `db` et `redis`, ports 5432/6379) et ne sont pas
affectés par ce changement.

Repérez le port occupé puis décalez-le :

```bash
# 1. Identifier ce qui occupe le port
ss -ltnp | grep ':6379'

# 2. Choisir des ports libres, par exemple :
#    PostgreSQL 5434, Redis 6381, API 8001, PWA 8081
```

Renseignez ensuite ces valeurs dans `.env` :

```dotenv
POSTGRES_HOST_PORT=5434
REDIS_HOST_PORT=6381
BACKEND_HOST_PORT=8001
FRONTEND_HOST_PORT=8081

# Important : aligner CORS, CSRF et l'URL d'API sur le nouveau port du backend.
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://localhost:8081
DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://localhost:8081
VITE_API_BASE_URL=http://localhost:8001/api
```

Puis relancez :

```bash
docker compose up -d
```

> **Note** : `VITE_API_BASE_URL` est compilé dans le bundle au moment du build
> du frontend. Après l'avoir modifié, reconstruisez l'image :
> `docker compose up -d --build frontend`.

### Commandes Docker utiles

```bash
docker compose ps                       # état des services
docker compose logs -f backend worker   # journaux en direct
docker compose exec backend python manage.py shell
docker compose exec worker celery -A config inspect active
docker compose down                     # arrêt (les volumes sont conservés)
docker compose down -v                  # arrêt + suppression des données
```

---

## Installation locale sans Docker

### 1. Base de données et Redis

Assurez-vous qu'une instance PostgreSQL avec PostGIS et un serveur Redis sont
accessibles. Créez la base et activez l'extension :

```bash
sudo -u postgres psql -c "CREATE DATABASE geonearby;"
sudo -u postgres psql -d geonearby -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

### 2. Backend Django

```bash
cd backend

# Environnement virtuel
python3.12 -m venv ../.venv
source ../.venv/bin/activate        # Windows : ..\.venv\Scripts\activate

# Dépendances
pip install --upgrade pip
pip install -r requirements.txt
```

Configurez ensuite le fichier `.env` à la racine du dépôt en adaptant les
paramètres de connexion à votre installation locale :

```dotenv
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
REDIS_URL=redis://localhost:6379/2
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Puis lancez la migration et le serveur :

```bash
python manage.py migrate
python manage.py seed_categories --with-services
python manage.py createsuperuser
python manage.py runserver          # http://localhost:8000
```

### 3. Worker Celery (second terminal)

```bash
cd backend
source ../.venv/bin/activate
celery -A config worker -l info --concurrency=2
```

### 4. Planificateur Celery Beat (troisième terminal, optionnel)

```bash
cd backend
source ../.venv/bin/activate
celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
```

> Pour développer sans worker, positionnez `CELERY_TASK_ALWAYS_EAGER=True` dans
> `.env` : les tâches sont alors exécutées de manière synchrone dans le
> processus appelant.

### 5. Frontend

```bash
cd frontend
cp .env.example .env.local     # adapter VITE_API_BASE_URL si nécessaire
npm install
npm run dev                    # http://localhost:5173
```

Autres scripts disponibles :

```bash
npm run build      # build de production dans dist/ (génère le Service Worker)
npm run preview    # prévisualisation du build sur le port 4173
npm run lint       # analyse ESLint
npm run format     # formatage Prettier
```

---

## Variables d'environnement

### Backend et orchestration (`.env`, voir [.env.example](.env.example))

| Variable | Défaut | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | — | Clé secrète Django (à changer impérativement en production) |
| `DJANGO_DEBUG` | `False` | Mode debug (active l'API browseable et le service des médias) |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hôtes autorisés (liste séparée par des virgules) |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | — | Origines de confiance pour le CSRF |
| `TOKEN_TTL_SECONDS` | `0` | Durée de vie des tokens DRF en secondes (`0` = illimité) |
| `POSTGRES_DB` | `geonearby` | Nom de la base |
| `POSTGRES_USER` | `geonearby` | Utilisateur PostgreSQL |
| `POSTGRES_PASSWORD` | `geonearby` | Mot de passe PostgreSQL |
| `POSTGRES_HOST` | `db` | Hôte PostgreSQL (`localhost` hors Docker) |
| `POSTGRES_PORT` | `5432` | Port PostgreSQL |
| `CELERY_BROKER_URL` | `redis://redis:6379/0` | Broker Celery |
| `CELERY_RESULT_BACKEND` | `redis://redis:6379/1` | Backend de résultats Celery |
| `CELERY_TASK_ALWAYS_EAGER` | `False` | Exécution synchrone des tâches (tests, dev sans worker) |
| `REDIS_URL` | `redis://redis:6379/2` | Cache applicatif (Overpass, géocodage) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Origines autorisées pour le frontend |
| `OVERPASS_API_URL` | `https://overpass-api.de/api/interpreter` | Instance Overpass interrogée |
| `NOMINATIM_API_URL` | `https://nominatim.openstreetmap.org` | Instance Nominatim interrogée |
| `GEO_USER_AGENT` | `GeoNearby/1.0 (contact@example.org)` | User-Agent identifiable exigé par OSM |
| `OVERPASS_CACHE_TTL` | `900` | Durée de cache des réponses Overpass (secondes) |
| `MAX_SEARCH_RADIUS_M` | `50000` | Rayon maximal accepté par l'API (mètres) |
| `MAX_SERVICES_PER_REQUEST` | `200` | Nombre maximal de services renvoyés |
| `VITE_API_BASE_URL` | `http://localhost:8000/api` | URL de l'API compilée dans le bundle frontend |

### Frontend (`frontend/.env.local`, voir [frontend/.env.example](frontend/.env.example))

| Variable | Défaut | Description |
| --- | --- | --- |
| `POSTGRES_HOST_PORT` | `5432` | Port hôte publié pour PostgreSQL (à changer en cas de conflit) |
| `REDIS_HOST_PORT` | `6379` | Port hôte publié pour Redis (à changer en cas de conflit) |
| `BACKEND_HOST_PORT` | `8000` | Port hôte publié pour l'API Django |
| `FRONTEND_HOST_PORT` | `8080` | Port hôte publié pour la PWA nginx |
| `VITE_API_BASE_URL` | `http://localhost:8000/api` | URL de base de l'API DRF (axios + règles de cache PWA) |
| `VITE_DEV_PORT` | `5173` | Port du serveur de développement Vite |
| `VITE_DEV_PROXY` | `false` | Active le proxy `/api` pour éviter le CORS en développement |
| `VITE_DEV_PROXY_TARGET` | `http://localhost:8000` | Cible du proxy de développement |
| `VITE_BUILD_SOURCEMAP` | `false` | Génère les sourcemaps de production (déconseillé) |

> Toute variable préfixée par `VITE_` est **exposée au navigateur** : n'y placez
> jamais de secret.

---

## API — référence des endpoints

Toutes les routes métier sont exposées sous `/api/`. La pagination par défaut
est de 50 éléments (`StandardResultsPagination`). Les réponses de proximité
incluent un champ `distance` en mètres.

| Méthode | URL | Description | Authentification |
| --- | --- | --- | --- |
| `GET` | `/api/services/` | Liste paginée des services ; recherche de proximité si `lat` et `lon` sont fournis | Non |
| `GET` | `/api/services/near/` | Alias explicite de la proximité (`lat` et `lon` obligatoires) | Non |
| `GET` | `/api/services/facets/` | Compteurs par catégorie **dans le rayon** (`lat`, `lon`, `radius`, `q`) | Non |
| `GET` | `/api/services/nearest/` | Le plus proche de chaque catégorie (`per_category` 1 à 5) | Non |
| `GET` | `/api/services/stats/` | Volumétrie globale et répartition par catégorie | Non |
| `POST` | `/api/services/import/` | Déclenche un import Celery (GeoJSON ou Overpass) | Oui (staff) |
| `GET` | `/api/services/{id}/` | Détail d'un service | Non |
| `GET` | `/api/categories/` | Référentiel des catégories avec `service_count` | Non |
| `GET` | `/api/categories/{slug}/` | Détail d'une catégorie | Non |
| `GET` | `/api/favorites/` | Liste des favoris de l'utilisateur connecté | Oui (token) |
| `POST` | `/api/favorites/` | Création d'un favori (propriétaire imposé par le serveur) | Oui (token) |
| `GET` | `/api/favorites/{id}/` | Détail d'un favori possédé | Oui (token) |
| `PATCH` | `/api/favorites/{id}/` | Modification partielle d'un favori | Oui (token), propriétaire |
| `DELETE` | `/api/favorites/{id}/` | Suppression d'un favori | Oui (token), propriétaire |
| `GET` | `/api/favorites/count/` | Nombre de favoris courants (badge d'interface) | Oui (token) |
| `POST` | `/api/favorites/park/` | « Je me gare ici » : crée le parking et archive le précédent | Oui (token) |
| `GET` | `/api/favorites/parking/` | Parking actif (`204` s'il n'y en a pas) ; accepte `lat`/`lon` | Oui (token) |
| `GET` | `/api/favorites/history/` | Historique : favoris archivés (mêmes filtres que la liste) | Oui (token) |
| `POST` | `/api/favorites/{id}/archive/` | Range un favori dans l'historique | Oui (token), propriétaire |
| `POST` | `/api/favorites/{id}/restore/` | Sort un favori de l'historique | Oui (token), propriétaire |
| `GET` | `/api/tags/` | Étiquettes de l'utilisateur, avec `favorite_count` | Oui (token) |
| `PATCH` / `DELETE` | `/api/tags/{id}/` | Renommer, recolorer, supprimer une étiquette | Oui (token), propriétaire |
| `POST` | `/api/auth/login/` | Échange identifiants contre token | Non |
| `POST` | `/api/auth/register/` | Création de compte (renvoie un token immédiatement) | Non |
| `POST` | `/api/auth/logout/` | Invalide le token courant | Oui (token) |
| `GET` | `/api/auth/me/` | Profil de l'utilisateur authentifié | Oui (token) |
| `GET` | `/api/tasks/{task_id}/` | État et résultat d'une tâche Celery | Oui (staff) |
| `GET` | `/health/` | Sonde de disponibilité de l'API | Non |
| `GET` | `/api/docs/` | Interface Swagger UI | Non |
| `GET` | `/api/schema/` | Schéma OpenAPI 3 | Non |

### Paramètres de proximité

| Paramètre | Type | Obligatoire | Description |
| --- | --- | --- | --- |
| `lat` | float | Oui | Latitude WGS84 (`-90` à `90`) |
| `lon` | float | Oui | Longitude WGS84 (`-180` à `180`) |
| `radius` | entier | Non | Rayon en mètres (minimum 100, maximum `MAX_SEARCH_RADIUS_M`, 5 000 par défaut) |
| `category` | chaîne | Non | Un slug ou plusieurs séparés par des virgules (`pharmacie,hotel`) |
| `limit` | entier | Non | Nombre maximum de résultats (1 à 500, plafonné à `MAX_SERVICES_PER_REQUEST`) |
| `q` | chaîne | Non | Texte cherché dans le nom, l'adresse et la ville — appliqué **après** le filtre spatial |
| `ordering` | chaîne | Non | `distance` (défaut) ou `name` |

Les réponses ajoutent `walking_minutes` (80 m/min) et `links` (Google Maps,
Waze, Apple Plans…). Le détail complet — favoris, étiquettes, parking,
historique — est dans [docs/API.md](docs/API.md).

### Exemples `curl`

**1. Recherche de proximité** — les pharmacies et hôtels dans un rayon de 2 km
autour de la Bastille, triés par distance croissante :

```bash
curl -s "http://localhost:8000/api/services/?lat=48.8532&lon=2.3697&radius=2000&category=pharmacie,hotel" \
  | jq '.results[] | {name, distance, category: .category.slug}'
```

Réponse (extrait) :

```json
{
  "count": 2,
  "results": [
    {
      "id": 1,
      "name": "Pharmacie de la Bastille",
      "latitude": 48.8532,
      "longitude": 2.3697,
      "distance": 0.0,
      "category": { "slug": "pharmacie", "name": "Pharmacie" }
    }
  ]
}
```

**2. Connexion et récupération d'un token** :

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "alice", "password": "motdepasse123"}' \
  | jq -r '.token')

echo "$TOKEN"
```

Réponse :

```json
{
  "token": "9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b",
  "user": { "id": 1, "username": "alice", "email": "alice@example.org" }
}
```

**3. Création d'un favori authentifié** :

```bash
curl -s -X POST http://localhost:8000/api/favorites/ \
  -H "Authorization: Token $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "label": "Ma voiture",
        "latitude": 48.8566,
        "longitude": 2.3522,
        "notes": "Niveau -2, place 42",
        "color": "#dc3545"
      }' | jq
```

Réponse (`201 Created`) :

```json
{
  "id": 7,
  "label": "Ma voiture",
  "latitude": 48.8566,
  "longitude": 2.3522,
  "distance": null,
  "notes": "Niveau -2, place 42",
  "color": "#dc3545",
  "is_active": true
}
```

Les coordonnées peuvent également être transmises sous forme de géométrie
GeoJSON produite par Leaflet, via le champ `coordinate_source` :

```json
{ "label": "Point de rendez-vous", "coordinate_source": { "type": "Point", "coordinates": [2.3522, 48.8566] } }
```

---

## Import de données

Deux sources sont supportées, toutes deux idempotentes : le couple
`(source, external_id)` est unique, ce qui permet de relancer un import sans
créer de doublons.

### Depuis un fichier GeoJSON

Le fichier peut contenir une `FeatureCollection`, une `Feature` isolée ou une
géométrie seule. Les géométries `Polygon` et `MultiPolygon` sont réduites à leur
centroïde.

```bash
# Via la commande de gestion (délègue à Celery par défaut)
docker compose exec backend python manage.py import_services \
  --geojson /app/media/imports/poi.geojson \
  --category pharmacie

# Exécution synchrone, sans worker (développement ou CI)
docker compose exec backend python manage.py import_services \
  --geojson ./data/poi.geojson --category pharmacie --sync
```

Une propriété `category` (ou `category_slug`) sur chaque entité prime sur
l'option `--category`. À défaut de catégorie, une catégorie générique
« import » est créée à la volée.

### Depuis l'API Overpass (OpenStreetMap)

L'emprise est exprimée dans l'ordre `sud,ouest,nord,est` en degrés décimaux.
Les presets disponibles sont : `pharmacie`, `hopital`, `restaurant`, `hotel`,
`garage`, `commerce`, `stade`, `police`, `banque`, `ecole`,
`station-service`, `parking`.

```bash
# Import des pharmacies sur une emprise parisienne
docker compose exec backend python manage.py import_services \
  --overpass --bbox 48.80,2.25,48.90,2.45 --preset pharmacie

# Filtre OSM brut, exécution synchrone
docker compose exec backend python manage.py import_services \
  --overpass --bbox 48.80,2.25,48.90,2.45 --amenity shop=supermarket --sync
```

### Import via l'API HTTP

Réservé au personnel (`is_staff`). La réponse est immédiate (`202 Accepted`) et
contient l'identifiant de tâche à interroger.

```bash
# Fichier GeoJSON
curl -s -X POST http://localhost:8000/api/services/import/ \
  -H "Authorization: Token $TOKEN" \
  -F "source=geojson" \
  -F "file=@./data/poi.geojson" \
  -F "category_slug=pharmacie"

# Emprise Overpass
curl -s -X POST http://localhost:8000/api/services/import/ \
  -H "Authorization: Token $TOKEN" \
  -F "source=overpass" \
  -F "bbox=48.80,2.25,48.90,2.45" \
  -F "category_slug=pharmacie"

# Suivi de la tâche
curl -s http://localhost:8000/api/tasks/<task_id>/ -H "Authorization: Token $TOKEN"
```

### Tâches Celery

| Identifiant de tâche | Rôle | Déclenchement |
| --- | --- | --- |
| `services.import_geojson_file` | Import d'un fichier GeoJSON local | Commande, API, appel direct |
| `services.import_overpass_bbox` | Import de POI OSM via Overpass sur une emprise | Commande, API, appel direct |
| `services.geocode_address` | Géocodage d'adresse via Nominatim (cache 24 h, cadence 1 req/s) | Appel applicatif |
| `services.purge_inactive_services` | Suppression des services désactivés depuis plus de 30 jours | Celery Beat, chaque nuit à 03h30 |

La tâche de purge est planifiée dans `CELERY_BEAT_SCHEDULE`
(voir [backend/config/settings.py](backend/config/settings.py)). Pour ajouter un
rafraîchissement Overpass récurrent, passez par l'admin « Periodic Tasks »
(`django_celery_beat`) plutôt que de coder l'intervalle en dur.

### Initialisation du référentiel

```bash
python manage.py seed_categories                  # catégories seules
python manage.py seed_categories --with-services  # + POI de démonstration (Paris)
python manage.py seed_categories --with-services --flush-services
```

---

## Modèles de données

### `Category`

Référentiel des catégories de services (pharmacie, hôtel, restaurant…).

- `name`, `slug` (identifiant d'API, généré automatiquement depuis le nom),
  `icon` (nom d'icône Bootstrap Icons), `color` (couleur hexadécimale du
  marqueur), `description`, `display_order`, `is_active`.
- Compteur de services exposé par `CategoryQuerySet.with_service_counts()`.
- Index `(is_active, display_order)` pour l'affichage ordonné.

### `Service`

Point d'intérêt géolocalisé rattaché à une catégorie.

- `location` : `PointField(srid=4326, geography=True, spatial_index=True)` — le
  mode `geography` fait exprimer `ST_DWithin` et `ST_Distance` directement en
  **mètres**, sans reprojection.
- Champs descriptifs : `name`, `address`, `city`, `postal_code`, `phone`,
  `website`, `opening_hours`, `description`.
- Traçabilité d'import : `external_id` (ex. `node/123456` pour OSM) et
  `source` (`manual`, `demo`, `geojson`, `overpass`).
- Index spatiaux et métier : index GiST sur `location`, index
  `(category, is_active)`, index `(source, external_id)` et contrainte
  d'unicité `(source, external_id)` pour l'idempotence des imports.
- Propriétés `latitude` / `longitude` en lecture seule pour la sérialisation.

### `Favorite`

Lieu personnel appartenant à un utilisateur (domicile, travail, parking…).

- Clé étrangère `user` (`on_delete=CASCADE`, `related_name="favorites"`).
- `label`, `kind` (`place`, `parking`, `home`, `work`, `other`), `address`,
  `notes`, `color`, `accuracy_m` (précision GPS), `expires_at` (fin d'un
  stationnement payé), `tags` (ManyToMany vers `Tag`) et `category` facultative
  (`SET_NULL`, nature du lieu quand il correspond à un service).
- `location` : même configuration géographique que `Service`
  (`geography=True`, un seul index GiST — celui de `spatial_index=True`).
- **Historique** : `archived_at` (nul = courant). `archive()` / `restore()` sont
  idempotents ; `FavoriteQuerySet.active()` / `.archived()` filtrent.
- **Un seul parking actif par utilisateur** : contrainte d'unicité partielle
  `one_active_parking_per_user` (`kind = 'parking'` et `archived_at` nul). Les
  vues archivent l'ancien parking avant d'en enregistrer un nouveau.
- Index `(user, -created_at)` et `(user, archived_at, kind)`.
- Accès exclusivement via `FavoriteQuerySet.for_user()` : c'est le garde-fou
  d'isolation entre utilisateurs.

### `Tag`

Étiquette personnelle (`boulot`, `week-end`…), distincte du référentiel partagé
`Category`.

- `user`, `name`, `slug` (déduit du nom, accents conservés), `color`.
- Contrainte `(user, slug)` unique : une étiquette par nom et par utilisateur.
- `TagQuerySet.for_user()` et `with_favorite_counts()` (favoris courants).
- Écrite depuis un favori par `tag_names` : les étiquettes inconnues sont créées.

> Règle d'architecture : toute localisation est stockée dans un unique
> `PointField` géographique. Ne jamais stocker latitude et longitude dans deux
> champs séparés — cela rendrait les requêtes `ST_DWithin` non indexables.

---

## Tests

Les tests backends couvrent le tri par distance, le filtrage par rayon et par
catégorie, l'isolation des favoris entre utilisateurs, l'authentification par
token, les compteurs de catégories et l'idempotence de l'import GeoJSON
(57 tests au total, dans [backend/services/tests/test_api.py](backend/services/tests/test_api.py)
et [backend/services/tests/test_features.py](backend/services/tests/test_features.py)).
Le second fichier couvre les liens de carte, `facets`, `nearest`, les
étiquettes, le parking unique, l'archivage et l'historique.

### Backend

```bash
cd backend

# Avec le lanceur Django (nécessite une base PostGIS accessible)
python manage.py test services

# Avec pytest
pytest
pytest services/tests -v
pytest --cov=services --cov-report=term-missing
```

En environnement Docker :

```bash
docker compose exec backend python manage.py test services
docker compose exec backend pytest -v
```

La configuration pytest ([backend/pytest.ini](backend/pytest.ini)) force
`CELERY_TASK_ALWAYS_EAGER=True` afin de ne jamais dépendre d'un worker pendant
les tests. Les marqueurs `slow` et `geodjango` sont disponibles.

### Frontend

```bash
cd frontend
npm run lint     # ESLint sur .vue et .js
npm run build    # vérifie que le build de production passe
npm run preview  # prévisualise le build (port 4173)
```

---

## PWA

La PWA est générée par `vite-plugin-pwa` (Workbox) ; la configuration complète
se trouve dans [frontend/vite.config.js](frontend/vite.config.js).

### Stratégie de cache

| Ressource | Stratégie | Cache | Limites | Justification |
| --- | --- | --- | --- | --- |
| App shell (HTML/JS/CSS/icônes) | **Precache** (28 entrées) | `workbox-precache` | Versionné par build | L'interface se charge instantanément, même hors ligne |
| Tuiles OpenStreetMap | **StaleWhileRevalidate** | `osm-tiles` | 3 000 entrées, 14 jours | Les zones déjà visitées restent consultables, rafraîchies en arrière-plan |
| Fonds de carte alternatifs (Carto, OpenFreeMap) | **StaleWhileRevalidate** | `map-tiles-alternate` | 1 500 entrées, 7 jours | Repli de fond de carte hors ligne |
| Données API (GET `/api/`) | **NetworkFirst** | `geonearby-api` | Timeout 5 s, 300 entrées, 24 h | Données fraîches prioritaires, cache de secours en cas de coupure |
| Icônes, polices, images statiques | **CacheFirst** | `static-assets` | 400 entrées, 30 jours | Ressources rarement modifiées |
| Google Fonts (si activé) | **CacheFirst** | `google-fonts` | 30 entrées, 365 jours | Polices immuables |

Seules les réponses HTTP `200` sont conservées pour l'API. Une file de
synchronisation en arrière-plan (`geonearby-api-queue`, rétention 24 h) est
configurée pour les requêtes GET. `skipWaiting`, `clientsClaim` et
`cleanupOutdatedCaches` garantissent qu'une nouvelle version prend la main
immédiatement.

### Manifeste

Nom `GeoNearby — Services de proximité`, `short_name` `GeoNearby`, affichage
`standalone`, orientation `portrait-primary`, couleurs `#ffffff` /
`#0d6efd`, icônes 192 px, 512 px, une icône **maskable** 512 px et un favicon
SVG, ainsi que deux raccourcis applicatifs : « Autour de moi » (`/?action=nearby`)
et « Mes favoris » (`/favorites`).

### Installabilité

> L'installation sur l'écran d'accueil exige un contexte sécurisé : **HTTPS**
> ou **`localhost`**. Sur `http://localhost:8080` le Service Worker
> s'enregistre normalement ; sur une adresse IP ou un domaine en HTTP simple,
> l'installation sera refusée par le navigateur.

Le Service Worker est désactivé pendant `vite dev` (`devOptions.enabled: false`).
Pour tester le comportement hors ligne, utilisez `npm run build` puis
`npm run preview`, ou l'image nginx (port 8080).

Le fichier `sw.js` ne doit **jamais** être mis en cache par le reverse proxy :
la configuration nginx le sert avec `Cache-Control: no-store`
(voir [frontend/nginx.conf](frontend/nginx.conf)), sans quoi les mises à jour
de l'application ne seraient pas détectées.

---

## Performance et bonnes pratiques

### Index spatial et ordre des opérations

- Toute recherche de proximité suit strictement la séquence
  **`dwithin` → `Distance` → `order_by`** :
  1. `ServiceQuerySet.nearby()` applique `location__dwithin=(point, D(m=radius))`,
     qui génère un `ST_DWithin` exploitable par l'index GiST ;
  2. `annotate_distance()` ajoute l'annotation `Distance` en mètres ;
  3. `closest_first()` trie enfin sur `distance`.
- **Ne jamais** exécuter un `order_by('distance')` sans filtre spatial
  préalable : cela provoquerait un parcours complet de table et un calcul de
  distance sur chaque ligne.
- Le champ `geography=True` évite toute reprojection et garantit des distances
  en mètres.
- Les index `(category, is_active)` et `(source, external_id)` couvrent les
  filtres combinés les plus fréquents.

### Bornes et garde-fous

- Rayon maximal borné par `MAX_SEARCH_RADIUS_M` (50 km par défaut), validé par
  `ProximityQuerySerializer` avant toute requête.
- Nombre de résultats plafonné par `MAX_SERVICES_PER_REQUEST` (200 par défaut).
- Pagination DRF à 50 éléments.
- Limitation de débit : 120 requêtes/min pour les clients anonymes,
  600/min pour les utilisateurs authentifiés et une portée dédiée
  `proximity` à 240/min sur les recherches de proximité (requêtes coûteuses).
- Le frontend annule les requêtes de proximité obsolètes (`AbortController`)
  lorsque l'utilisateur se déplace rapidement.

### Politique d'usage Overpass et Nominatim

Les instances publiques sont des services bénévoles : leur usage abusif est
susceptible d'entraîner un blocage de l'IP.

- **User-Agent identifiable obligatoire** : `GEO_USER_AGENT` doit contenir le
  nom de l'application et une adresse de contact. Ne déployez jamais en
  production avec la valeur d'exemple.
- **Cache systématique** : les réponses Overpass sont mises en cache dans Redis
  pendant `OVERPASS_CACHE_TTL` secondes (900 s par défaut, soit 15 minutes) ;
  les géocodages Nominatim sont mis en cache 24 h.
- **Cadence** : la tâche `geocode_address` applique elle-même un délai d'une
  seconde entre deux requêtes, conformément à la politique de Nominatim.
- **Requêtes ciblées** : privilégiez les presets ou un filtre `amenity=` précis
  plutôt que le repli `["name"]`, très volumineux.
- Pour un usage intensif, hébergez votre propre instance Overpass et
  renseignez `OVERPASS_API_URL` en conséquence.

### Attribution

Toute donnée dérivée d'OpenStreetMap doit conserver l'attribution
`© OpenStreetMap contributors`, présente dans l'interface et dans les
métadonnées renvoyées par les tâches d'import.

---

## Dépannage

### `GDALException` / `Could not find the GDAL library` (ou GEOS, PROJ)

GeoDjango requiert les bibliothèques natives. Installez-les puis vérifiez :

```bash
# Debian / Ubuntu
sudo apt install binutils libgdal-dev libgeos-dev libproj-dev gdal-bin proj-bin

# Vérification
python -c "from django.contrib.gis import gdal; print(gdal.HAS_GDAL)"
gdalinfo --version
```

Si les bibliothèques sont installées dans un chemin non standard, définissez
`GDAL_LIBRARY_PATH` et `GEOS_LIBRARY_PATH` dans `config/settings.py` ou via
l'environnement. L'image Docker du backend installe déjà ces dépendances.

### `django.db.utils.OperationalError: could not open extension control file "postgis.control"`

L'extension PostGIS n'est pas disponible sur le serveur. Sur l'image officielle
`postgis/postgis`, elle est préinstallée. Sur une installation PostgreSQL
classique :

```bash
sudo apt install postgresql-16-postgis-3
sudo -u postgres psql -d geonearby -c "CREATE EXTENSION IF NOT EXISTS postgis;"
sudo -u postgres psql -d geonearby -c "SELECT postgis_version();"
```

Le script [backend/scripts/init-db.sql](backend/scripts/init-db.sql) active
automatiquement `postgis`, `postgis_topology`, `pg_trgm` et `uuid-ossp` au
premier démarrage du conteneur ; il n'est pas rejoué sur un volume existant.

### La géolocalisation est bloquée par le navigateur

- L'API `navigator.geolocation` exige un contexte sécurisé : **HTTPS** ou
  **`localhost`**. Une adresse IP en HTTP provoquera un échec silencieux.
- Vérifiez que la permission « Localisation » n'a pas été refusée pour le site
  (icône de cadenas dans la barre d'adresse).
- L'application prévoit un repli : en cas d'échec, un avertissement s'affiche
  et la carte se centre sur Paris. Un clic sur la carte permet de définir
  manuellement sa position.

### Erreurs CORS dans la console du navigateur

Ajoutez l'origine exacte du frontend (schéma, hôte et port compris) à
`CORS_ALLOWED_ORIGINS` dans `.env` :

```dotenv
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080
```

Redémarrez le backend après modification. En développement, vous pouvez
également activer le proxy Vite pour éviter complètement le CORS :

```dotenv
VITE_DEV_PROXY=true
VITE_DEV_PROXY_TARGET=http://localhost:8000
```

### Le Service Worker sert une version obsolète de l'application

- `sw.js` doit être servi avec `Cache-Control: no-store` (déjà configuré dans
  nginx) ; un proxy intermédiaire qui le met en cache empêche toute mise à jour.
- Dans les DevTools : onglet **Application** → **Service Workers** →
  *Unregister*, puis videz le stockage (**Clear site data**) et rechargez.
- Côté serveur : `skipWaiting: true` et `clientsClaim: true` sont actifs, une
  nouvelle version prend donc la main dès qu'elle est détectée.

### Les recherches de proximité sont lentes

- Vérifiez la présence de l'index spatial :
  `SELECT indexname FROM pg_indexes WHERE tablename = 'services_service';`
  L'index `service_location_gist_idx` doit apparaître.
- Analysez la requête avec `EXPLAIN ANALYZE` : un `Seq Scan` sur
  `services_service` indique que l'index n'est pas utilisé — vérifiez que
  `dwithin` est bien appliqué avant le tri.
- Réduisez le rayon demandé : une emprise large génère beaucoup de candidats
  avant le tri.

### Les tâches d'import restent bloquées en `PENDING`

- Vérifiez que le worker tourne : `docker compose logs -f worker` et
  `docker compose exec worker celery -A config inspect ping`.
- Contrôlez que `CELERY_BROKER_URL` est identique côté backend et worker.
- Pour ignorer Celery en développement, positionnez
  `CELERY_TASK_ALWAYS_EAGER=True` afin d'exécuter les tâches dans le processus
  appelant.

### `npm run lint` échoue sur des fichiers non concernés

Le script ESLint cible explicitement `.vue` et `.js` avec
`--report-unused-disable-directives`. Exécutez-le depuis le dossier
`frontend/`, où se trouve `eslint.config.js`.

---

## Structure du projet

```
dimaGeoNearby/
├── backend/                          # API Django + GeoDjango
│   ├── config/
│   │   ├── settings.py               # PostGIS, DRF, Celery, CORS, cache, logs
│   │   ├── urls.py                   # /api/, /api/docs/, /api/schema/, /admin/, /health/
│   │   ├── celery.py                 # Application Celery partagée
│   │   ├── asgi.py, wsgi.py
│   ├── services/                     # Application métier
│   │   ├── models.py                 # Category, Service, Tag, Favorite + QuerySets géospatiaux
│   │   ├── views.py                  # Proximité (facets, nearest), favoris (parking, historique),
│   │   │                             # étiquettes, authentification, suivi de tâches
│   │   ├── serializers.py            # lat/lon en écriture, distance, links, tag_names
│   │   ├── links.py                  # Liens Google Maps / Waze / Apple Plans, durée de marche
│   │   ├── tasks.py                  # Imports GeoJSON/Overpass, géocodage, purge
│   │   ├── permissions.py            # IsAdminOrReadOnly, IsOwner
│   │   ├── pagination.py             # StandardResultsPagination
│   │   ├── urls.py                   # Routeur DRF
│   │   ├── admin.py, signals.py, apps.py
│   │   ├── migrations/               # 0001 initiale, 0002 étiquettes + parking + historique
│   │   ├── management/commands/
│   │   │   ├── seed_categories.py    # Catégories + services de démonstration
│   │   │   └── import_services.py    # Import GeoJSON / Overpass en CLI
│   │   └── tests/                    # 57 tests
│   │       ├── test_api.py           # Proximité, favoris, auth, import
│   │       └── test_features.py      # Liens, facets, nearest, étiquettes, parking, historique
│   ├── scripts/init-db.sql           # Extensions PostGIS, pg_trgm, uuid-ossp
│   ├── requirements.txt              # Dépendances Python épinglées
│   ├── pytest.ini                    # Configuration pytest + couverture
│   ├── Dockerfile                    # python:3.12-slim + GDAL/GEOS/PROJ
│   └── manage.py
├── frontend/                         # PWA Vue 3 + Vite
│   ├── src/
│   │   ├── components/
│   │   │   ├── MapView.vue           # Carte Leaflet : services, lieux, parking, historique estompé
│   │   │   ├── ParkingCard.vue       # « Ma voiture » : temps, distance, direction, itinéraire
│   │   │   ├── PlaceCard.vue         # Un service : distance, durée à pied, itinéraire
│   │   │   ├── FavoriteCard.vue      # Un lieu personnel (courant ou archivé)
│   │   │   ├── CategoryChips.vue     # Filtres par catégorie avec compteurs du rayon
│   │   │   ├── NearestStrip.vue      # « Le plus proche » par catégorie
│   │   │   ├── SaveSpotSheet.vue     # Enregistrer / modifier un lieu
│   │   │   ├── TagInput.vue          # Saisie d'étiquettes avec suggestions
│   │   │   ├── MapLinksMenu.vue      # Itinéraire + autres apps + partage
│   │   │   ├── ToastHost.vue         # Notifications (useToast)
│   │   │   └── AuthModal.vue         # Connexion / inscription
│   │   ├── views/
│   │   │   ├── HomeView.vue          # Explorer : carte + panneau (tiroir sur mobile)
│   │   │   └── FavoritesView.vue     # « Mes lieux » et « Historique » (deux onglets)
│   │   ├── stores/
│   │   │   ├── mapStore.js           # Position, services, facets, nearest, filtres, rayon
│   │   │   ├── authStore.js          # Session et token (purge du cache API à la déconnexion)
│   │   │   └── favoritesStore.js     # Lieux, étiquettes, parking actif, historique
│   │   ├── composables/              # useGeolocation.js, useToast.js
│   │   ├── utils/                    # format.js (distances, dates), kinds.js, maps.js, geo.js
│   │   ├── services/api.js           # Client axios (token, erreurs, catégories,
│   │   │                             # services, favoris, étiquettes, auth, géocodage)
│   │   ├── router/index.js           # Routes /, /favorites, /history + garde d'auth
│   │   ├── assets/main.css           # Tokens de design (--gn-*), marqueurs, thème Bootstrap
│   │   ├── App.vue, main.js
│   ├── public/icons/                 # icon-192, icon-512, maskable-512, favicon
│   ├── vite.config.js                # PWA, Workbox, chunks, proxy, alias @/
│   ├── nginx.conf                    # SPA, gzip, sw.js en no-store
│   ├── package.json                  # Scripts dev/build/preview/lint/format
│   ├── eslint.config.js
│   ├── Dockerfile                    # Build Node 20 + runtime nginx 1.27
│   └── .env.example
├── docker-compose.yml                # db, redis, backend, worker, beat, frontend
├── .env.example                      # Variables backend et orchestration
├── .gitignore
├── docs/API.md                       # Guide d'utilisation de l'API
├── ROADMAP.md                        # Vision et jalons
├── TODO.md                           # Tâches concrètes, par priorité
├── CLAUDE.md                         # Instructions projet pour assistants
├── Application DimaGeoNearBy ... .md # Cahier des charges
└── README.md
```

---

## Feuille de route

La vision et les jalons sont dans [ROADMAP.md](ROADMAP.md) ; les tâches
concrètes, classées par priorité, dans [TODO.md](TODO.md).

---

## Licence et attribution

Le code source de GeoNearby est distribué sous licence **MIT**. Reportez-vous
au fichier `LICENSE` du dépôt ; en son absence, considérez les conditions MIT
comme applicables.

Les données cartographiques et les points d'intérêt proviennent
d'OpenStreetMap et restent soumis à la licence **ODbL**. L'attribution
suivante est obligatoire et doit rester visible dans toute interface
réutilisant ces données :

**© OpenStreetMap contributors** — <https://www.openstreetmap.org/copyright>

Les tuiles sont servies par les serveurs de tuiles OpenStreetMap, les POI par
l'API Overpass et le géocodage par Nominatim. Chacun de ces services applique
sa propre politique d'usage ; adaptez `GEO_USER_AGENT` et, en production,
envisagez une instance auto-hébergée ou un fournisseur de tuiles commercial.

Bibliothèques principales et leurs licences : Django (BSD-3-Clause), Django REST
Framework (BSD-3-Clause), PostGIS (GPL-2.0), Celery (BSD-3-Clause), Vue.js
(MIT), Leaflet (BSD-2-Clause), Bootstrap (MIT), Pinia (MIT).
# as_dima_geonearby
