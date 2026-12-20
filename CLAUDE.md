# GeoNearby — Instructions Projet

## Vue d'ensemble

PWA géospatiale responsive : localisation de services de proximité sur carte
Leaflet, avec gestion de favoris personnels. Backend GeoDjango/PostGIS/DRF,
frontend Vue 3, tâches asynchrones Celery.

## Stack technique

- **Backend** : Django 5.1 + GeoDjango, Django REST Framework 3.15, PostgreSQL 16 / PostGIS 3.4, Celery 5.4 + Redis 7.
- **Frontend** : Vue 3.5 (Composition API) + Vite 6, `@vue-leaflet/vue-leaflet` (Leaflet 1.9.x), Bootstrap 5.3, Pinia 2.
- **PWA** : vite-plugin-pwa 0.21 (Workbox).
- **Données carto** : OpenStreetMap (tuiles), Overpass API (POI), Nominatim (géocodage).

## Commandes essentielles

```bash
# --- Docker (recommandé) ---
cp .env.example .env
docker compose up -d --build
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py seed_categories --with-services

# --- Backend en local ---
cd backend
python -m venv ../.venv && source ../.venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
celery -A config worker -l info          # worker
celery -A config beat -l info            # planificateur

# --- Frontend ---
cd frontend
npm install
npm run dev       # développement (port 5173)
npm run build     # build PWA (dist/)
npm run lint

# --- Tests ---
cd backend && python manage.py test services   # ou : pytest
```

## Règles d'architecture

1. **Modèles géospatiaux** : toujours utiliser
   `PointField(srid=4326, geography=True, spatial_index=True)`. Ne jamais
   stocker latitude et longitude dans deux champs séparés — cela rendrait les
   requêtes `ST_DWithin` non indexables.
2. **Requêtes de proximité** : utiliser `dwithin` (avec `D(km=...)` ou
   `D(m=...)`) pour borner le rayon, **puis** `Distance` pour l'annotation et
   le tri. Ne jamais faire un `order_by('distance')` sans filtre spatial
   préalable : cela provoquerait un parcours complet de table.
3. **API** : les endpoints de services acceptent `lat`, `lon`, `radius`
   (mètres) et `category` en query params. Les favoris sont **toujours**
   filtrés par `request.user` — passer obligatoirement par
   `FavoriteQuerySet.for_user()`.
4. **Celery** : toute tâche dépassant quelques secondes (import GeoJSON,
   Overpass, géocodage) doit être déléguée à Celery. Les tâches doivent rester
   exécutables hors worker (utiliser `_report_progress`, jamais
   `update_state` directement).
5. **Frontend** : la carte est le composant central. L'état de la position
   utilisateur, des services et des filtres est géré dans le store Pinia
   `mapStore`. Ne jamais dupliquer les appels API dans un composant.
6. **Secrets** : aucune clé ni URL d'API en dur. Tout passe par les variables
   d'environnement (`.env` côté backend, `VITE_*` côté frontend).

## Conventions de code

- **Python** : black (88 cols), isort, modèles en CamelCase, champs en
  snake_case. Commentaires et docstrings en français.
- **JavaScript/Vue** : ESLint + Prettier, composants en PascalCase, stores
  Pinia en camelCase, alias `@/` pour `src/`.
- **Commits** : conventional commits (`feat:`, `fix:`, `chore:`, `docs:`).

## Points d'attention PWA

- Le Service Worker met en cache les réponses API `GET` avec **NetworkFirst**
  (5 s de timeout) : les données fraîches priment, le cache sert de secours.
  Les requêtes de proximité (`lat`/`lon` variables) ne doivent pas être mises
  en cache de façon agressive — c'est pourquoi seules les réponses `200` sont
  conservées, avec une expiration de 24 h.
- Les tuiles OSM sont mises en cache avec **StaleWhileRevalidate** pour un
  usage hors-ligne partiel.
- `sw.js` ne doit **jamais** être mis en cache par nginx (`no-store`), sinon
  les mises à jour de l'application ne seraient pas détectées.
- L'installation PWA nécessite HTTPS (ou `localhost`).

## Ressources externes

- Overpass API : `https://overpass-api.de/api/interpreter` — limiter la
  fréquence (cache Redis 15 min via `OVERPASS_CACHE_TTL`).
- Nominatim : `https://nominatim.openstreetmap.org` — User-Agent identifiable
  obligatoire (`GEO_USER_AGENT`), 1 requête/seconde maximum.
- Tuiles OSM : `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png` —
  attribution « © OpenStreetMap contributors » obligatoire.

## Fichiers clés

- `backend/config/settings.py` : configuration PostGIS, DRF et Celery.
- `backend/services/models.py` : modèles géospatiaux (`ServiceQuerySet.nearby`).
- `backend/services/views.py` : logique de proximité dans `get_queryset`.
- `backend/services/tasks.py` : imports GeoJSON / Overpass, géocodage.
- `frontend/src/components/MapView.vue` : carte Leaflet et marqueurs.
- `frontend/src/stores/mapStore.js` : état global (position, services, filtres).
- `frontend/vite.config.js` : configuration PWA et stratégies de cache.
- `docker-compose.yml` : orchestration (db, redis, backend, worker, beat, frontend).
