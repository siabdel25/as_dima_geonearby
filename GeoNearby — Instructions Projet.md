# GeoNearby — Instructions Projet

## Vue d'ensemble
PWA géospatiale responsive : localisation de services de proximité sur carte Leaflet,
avec gestion de favoris personnels. Backend GeoDjango/PostGIS/DRF, frontend Vue 3,
tâches asynchrones Celery.

## Stack technique
- **Backend** : Django 5.x + GeoDjango, Django REST Framework, PostgreSQL/PostGIS, Celery + Redis.
- **Frontend** : Vue 3 (Composition API) + Vite, vue-leaflet (Leaflet 1.9.x), Bootstrap 5.
- **PWA** : vite-plugin-pwa (Workbox).
- **Données carto** : OpenStreetMap (tuiles), Overpass API (POI), Nominatim (géocodage).

## Commandes essentielles
- Démarrer le backend : `docker-compose up` (ou `python manage.py runserver` après activation venv).
- Migrations : `python manage.py makemigrations && python manage.py migrate`.
- Lancer Celery : `celery -A config worker -l info`.
- Frontend (dev) : `cd frontend && npm run dev`.
- Build PWA : `cd frontend && npm run build`.
- Tests backend : `python manage.py test`.

## Règles d'architecture
1. **Modèles géospatiaux** : toujours utiliser `PointField(srid=4326, geography=True, spatial_index=True)` pour les localisations. Ne jamais stocker lat/lon dans deux champs séparés.
2. **Requêtes de proximité** : utiliser `dwithin` (avec `D(km=...)`) pour borner le rayon, puis `Distance` pour le tri. Ne jamais faire un `order_by` sur `ST_Distance` sans filtre spatial préalable.
3. **API** : les endpoints de services acceptent `lat`, `lon`, `radius` (mètres) et `category` en query params. Les favoris sont toujours filtrés par `request.user`.
4. **Celery** : toute tâche dépassant quelques secondes (import, géocodage) doit être déléguée à Celery.
5. **Frontend** : la carte est le composant central. L'état de la position utilisateur et des services est géré dans un store Pinia unique. Ne pas dupliquer les appels API.

## Conventions de code
- Python : black (88 cols), isort, noms de modèles en CamelCase, noms de champs en snake_case.
- JavaScript/Vue : ESLint + Prettier, composants en PascalCase, stores Pinia en camelCase.
- Commits : conventional commits (`feat:`, `fix:`, `chore:`, `docs:`).

## Points d'attention PWA
- Le Service Worker ne doit pas mettre en cache les requêtes de géolocalisation (`/api/services/` avec lat/lon variables) sans stratégie de fallback.
- Les tuiles OSM doivent être mises en cache avec `StaleWhileRevalidate` pour un usage hors-ligne partiel.
- L'installation PWA nécessite HTTPS (ou localhost).

## Ressources externes
- Overpass API (instance publique) : `https://overpass-api.de/api/interpreter` — limiter la fréquence des appels (cache 15 min côté Celery).
- Nominatim : `https://nominatim.openstreetmap.org` — respecter la politique d'usage (User-Agent identifiable).
- Tuiles OSM : `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png` — attribution obligatoire.

## Fichiers clés
- `backend/config/settings.py` : configuration PostGIS et Celery.
- `backend/services/models.py` : modèles géospatiaux.
- `backend/services/views.py` : logique de proximité dans `get_queryset`.
- `frontend/src/components/MapView.vue` : carte Leaflet et marqueurs.
- `frontend/vite.config.js` : configuration PWA.