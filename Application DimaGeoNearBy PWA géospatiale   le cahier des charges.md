# Application DimaGeoNearBy PWA géospatiale :  le cahier des charges

> Created le 25 Nov 2026
>
> 

Voici une documentation complète pour votre application PWA géospatiale, structurée en quatre livrables : le cahier des charges, le fichier de spécifications techniques, le prompt de développement et le fichier `CLAUDE.md`.

---

## 1. Cahier des Charges Fonctionnel

### 1.1 Contexte et Objectif

L'application **GeoNearby** est une PWA (Progressive Web App) responsive qui permet à un utilisateur de localiser instantanément, sur une carte interactive, les services de proximité les plus proches de sa position, classés par distance. Elle offre également la possibilité de gérer ses propres points d'intérêt favoris (ex : emplacement de stationnement).

### 1.2 Acteurs

- **Utilisateur final** : Consulte les services à proximité, gère ses favoris.
- **Administrateur** : Gère le référentiel des services et des catégories via l'interface d'administration Django.

### 1.3 Exigences Fonctionnelles

**F1 — Localisation et Recherche de Proximité**
- L'application doit obtenir la position de l'utilisateur via l'API de géolocalisation du navigateur (ou une saisie manuelle d'adresse).
- Elle doit afficher sur une carte les services les plus proches, regroupés par catégories prédéfinies : Commerce de proximité, Hôtel, Restaurant, Garage, Pharmacie, Clinique/Hôpital, Stade, Police, etc.
- Chaque service affiché doit être accompagné de sa distance par rapport à l'utilisateur, calculée et triée côté serveur.

**F2 — CRUD des Favoris Personnels**
- L'utilisateur authentifié doit pouvoir ajouter un point sur la carte (ex : « Ma voiture est garée ici ») avec un libellé et une catégorie personnalisée.
- Il doit pouvoir lister, modifier et supprimer ses propres points favoris.
- Chaque favori est stocké avec ses coordonnées géographiques (Point) et est lié à l'utilisateur propriétaire.

**F3 — Filtrage Dynamique**
- L'utilisateur doit pouvoir filtrer l'affichage des services par catégorie via des contrôles sur la carte (cases à cocher ou boutons).

**F4 — Fonctionnalités PWA**
- **Installabilité** : L'application doit être installable sur l'écran d'accueil (manifeste web).
- **Mode hors-ligne partiel** : L'interface (app shell) et les tuiles de carte déjà consultées doivent être mises en cache pour rester consultables sans réseau. Les données de services peuvent être mises en cache avec une stratégie de type « stale-while-revalidate ».

### 1.4 Exigences Non Fonctionnelles

- **Responsive** : L'interface doit s'adapter aux mobiles, tablettes et desktops (Bootstrap 5).
- **Performance** : Les requêtes de proximité doivent être optimisées via des index spatiaux PostGIS et un rayon de recherche borné (ex : 50 km max).
- **Scalabilité** : Les tâches longues (import de données, géocodage en masse) doivent être déléguées à Celery.

---

## 2. Fichier de Spécifications Techniques

### 2.1 Architecture Globale

```
┌─────────────────┐      ┌──────────────────┐      ┌──────────────┐
│  Vue.js PWA     │─────▶│  Django REST API │─────▶│  PostgreSQL  │
│  (Leaflet/Boot) │◀─────│  (GeoDjango)     │◀─────│  + PostGIS   │
└─────────────────┘      └────────┬─────────┘      └──────────────┘
                                  │
                         ┌────────▼─────────┐
                         │  Celery + Redis  │
                         │  (tâches async)  │
                         └──────────────────┘
```

### 2.2 Backend : Django + GeoDjango + DRF

**Modèles de données clés**

Le cœur du modèle géospatial repose sur `PointField` avec `geography=True` pour des calculs de distance en mètres.

```python
from django.contrib.gis.db import models

class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    icon = models.CharField(max_length=50)  # nom d'icône pour le front

class Service(models.Model):
    name = models.CharField(max_length=200)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    location = models.PointField(srid=4326, geography=True, spatial_index=True)
    address = models.CharField(max_length=255, blank=True)
    # ... autres champs métier

class Favorite(models.Model):
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    label = models.CharField(max_length=100)
    location = models.PointField(srid=4326, geography=True, spatial_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
```

> **Note** : `spatial_index=True` est indispensable pour accélérer les requêtes de type BBox.

**Configuration de la base de données**

```python
DATABASES = {
    'default': {
        'ENGINE': 'django.contrib.gis.db.backends.postgis',
        'NAME': 'geonearby',
        # ...
    }
}
# INSTALLED_APPS doit inclure 'django.contrib.gis'
```


**Requête de proximité optimisée**

La clé est d'utiliser `dwithin` (très rapide, utilise `ST_DWithin`) pour borner le rayon, puis `Distance` pour le tri.

```python
from django.contrib.gis.geos import Point
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.measure import D

ref = Point(lon, lat, srid=4326)
services = (
    Service.objects
    .filter(location__dwithin=(ref, D(km=50)))
    .annotate(distance=Distance('location', ref))
    .order_by('distance')[:50]
)
```

**API DRF**

- `GET /api/services/?lat=..&lon=..&radius=50000&category=..` : renvoie les services proches avec leur distance.
- `GET /api/categories/` : liste des catégories.
- `CRUD /api/favorites/` : endpoints protégés par authentification (Token ou Session) pour les favoris de l'utilisateur connecté.

**Tâches Celery**

Celery est utilisé pour les opérations asynchrones :
- Import massif de données de services (ex : depuis un fichier OSM ou Overpass).
- Géocodage d'adresses en arrière-plan.
- Recalcul de zones ou d'agrégats spatiaux si nécessaire.

### 2.3 Frontend : Vue.js + Leaflet + Bootstrap 5

**Bibliothèques recommandées**

- **Vue 3** (Composition API) avec Vite.
- **vue-leaflet** (ou `@vue-leaflet/vue-leaflet`) pour les composants de carte. Il fournit des composants déclaratifs (`LMap`, `LMarker`, `LPopup`, `LGeojson`, etc.) compatibles Vue 3.
- **Leaflet** (1.9.x) comme moteur de carte sous-jacent.
- **Bootstrap 5** pour la mise en page responsive.

**Structure des composants principaux**

```
src/
├── components/
│   ├── MapView.vue          # Carte principale + marqueurs
│   ├── ServiceList.vue      # Liste des services triés par distance
│   ├── CategoryFilter.vue   # Filtres par catégorie
│   └── FavoriteForm.vue     # Formulaire d'ajout de favori
├── stores/
│   └── mapStore.js          # État global (position, services, filtres)
└── services/
    └── api.js               # Client Axios pour l'API DRF
```

**Intégration de la géolocalisation**

Le navigateur expose `navigator.geolocation.getCurrentPosition()`. Les coordonnées sont ensuite envoyées à l'API pour récupérer les services proches.

### 2.4 Données Géographiques et API Cartographiques Gratuites

Pour l'affichage de la carte et l'obtention de données de services, les solutions open source suivantes sont préconisées :

- **Fonds de carte** : Tuiles OpenStreetMap (gratuites, avec attribution obligatoire) ou un fournisseur comme OpenFreeMap.
- **Données de services (POI)** : **Overpass API** permet d'interroger les données OpenStreetMap par tags (ex : `amenity=pharmacy`, `amenity=hospital`, `shop=supermarket`) sur une zone géographique donnée. Utilisez le langage Overpass QL pour des requêtes ciblées.
- **Géocodage** : **Nominatim** pour convertir une adresse en coordonnées GPS.

> ⚠️ Les instances publiques d'Overpass et Nominatim ont des limites d'usage. Pour une application en production, envisagez de les interroger via un job Celery avec un cache (ex : Redis, 15 min) pour limiter la charge.

### 2.5 PWA : Stratégie de Cache

L'implémentation PWA repose sur `vite-plugin-pwa` qui génère un manifeste et un Service Worker via Workbox.

**Stratégies recommandées**

| Ressource               | Stratégie                             | Justification                                                |
| ----------------------- | ------------------------------------- | ------------------------------------------------------------ |
| App Shell (HTML/JS/CSS) | **Precache**                          | L'interface se charge instantanément, même hors ligne.       |
| Tuiles de carte (OSM)   | **Stale-While-Revalidate**            | Les zones déjà visitées restent consultables ; les mises à jour se font en arrière-plan. |
| Données API (services)  | **Network-First avec fallback cache** | Données fraîches prioritaires ; en cas d'échec réseau, on sert la dernière réponse connue. |
| Icônes / polices        | **Cache-First**                       | Ressources statiques rarement modifiées.                     |

---

## 3. Prompt de Développement (pour assistant IA ou génération de code)

```
Tu es un développeur full-stack expert en Django, GeoDjango, Vue.js et PWA.

Développe l'application "GeoNearby" selon les spécifications suivantes :

BACKEND (Django + GeoDjango + DRF + PostGIS + Celery) :
- Crée les modèles Category, Service (avec PointField geography=True et spatial_index=True) et Favorite (lié à User).
- Configure la base de données PostGIS.
- Implémente une API DRF :
  - GET /api/services/ acceptant lat, lon, radius (mètres) et category (slug) ; renvoie les services annotés de leur distance, triés par distance, en utilisant dwithin + Distance.
  - CRUD /api/favorites/ avec authentification par token ; les favoris sont filtrés par user.
- Écris une tâche Celery pour importer des données de services depuis un fichier GeoJSON ou via Overpass API.
- Ajoute les index spatiaux nécessaires.

FRONTEND (Vue 3 + Vite + vue-leaflet + Bootstrap 5) :
- Page principale : carte Leaflet centrée sur la position de l'utilisateur (navigator.geolocation).
- Affiche les services sous forme de marqueurs avec popups (nom, distance).
- Panneau latéral listant les services triés par distance, avec filtres par catégorie (cases à cocher).
- Formulaire pour ajouter un favori : clic sur la carte ou saisie manuelle, libellé, puis envoi à l'API.
- Liste des favoris de l'utilisateur avec actions de modification/suppression.

PWA :
- Configure vite-plugin-pwa avec :
  - Precache de l'app shell.
  - Runtime caching des tuiles OSM (StaleWhileRevalidate) et des réponses API (NetworkFirst avec cache de secours).
- Génère un manifeste web avec icônes, nom et couleurs.

Contraintes :
- Le code doit être modulaire, commenté et prêt pour la production.
- Utilise les variables d'environnement pour les clés et URLs d'API.
- Fournis les fichiers de configuration (settings.py, docker-compose.yml, package.json, vite.config.js).
```

---

## 4. Fichier `CLAUDE.md`

Le fichier `CLAUDE.md` est un fichier de mémoire projet qui est chargé à chaque session par Claude Code pour lui fournir un contexte persistant sur l'architecture, les conventions et les commandes du projet. Il doit être concis (max ~200 lignes) et se concentrer sur les informations non déductibles du code.

Voici un modèle adapté à votre application :

```markdown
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
```