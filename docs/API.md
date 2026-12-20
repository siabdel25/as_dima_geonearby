# GeoNearby — Guide d'utilisation de l'API

Cette documentation décrit les points d'entrée de l'API REST. La référence
interactive complète est disponible sur `/api/docs/` (Swagger UI), générée
automatiquement par drf-spectacular depuis le schéma OpenAPI `/api/schema/`.

- **URL de base** : `http://localhost:8000/api` (dev) — configurable via `VITE_API_BASE_URL`.
- **Format** : JSON exclusivement.
- **Authentification** : token DRF dans l'en-tête `Authorization: Token <clé>`.

---

## 1. Authentification

### Obtenir un token

```bash
curl -X POST http://localhost:8000/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "demo", "password": "demo12345"}'
```

Réponse :

```json
{
  "token": "43ead30f687714264632b24733a001359ac04b98",
  "user": { "id": 1, "username": "demo", "email": "", "first_name": "", "last_name": "" }
}
```

Conservez le token : il identifie l'utilisateur pour toutes les requêtes
relatives aux favoris.

### Créer un compte

```bash
curl -X POST http://localhost:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username": "alice", "password": "motdepasse123", "email": "alice@example.org"}'
```

Renvoie directement un token (pas besoin de se reconnecter).

### Autres points d'entrée

| Méthode | URL                | Description                              | Auth |
| ------- | ------------------ | ---------------------------------------- | ---- |
| `POST`  | `/api/auth/login/` | Échange identifiants ↔ token             | Non  |
| `POST`  | `/api/auth/register/` | Crée un compte + token                | Non  |
| `POST`  | `/api/auth/logout/` | Révoque le token courant                | Oui  |
| `GET`   | `/api/auth/me/`    | Profil de l'utilisateur connecté         | Oui  |

---

## 2. Recherche de proximité

### `GET /api/services/`

C'est le point d'entrée central de l'application.

**Paramètres de requête**

| Paramètre  | Type    | Obligatoire | Description                                                              |
| ---------- | ------- | ----------- | ------------------------------------------------------------------------ |
| `lat`      | float   | Oui\*       | Latitude WGS84 (−90 à 90)                                                |
| `lon`      | float   | Oui\*       | Longitude WGS84 (−180 à 180)                                             |
| `radius`   | int     | Non         | Rayon en **mètres** (100 à 50 000). Défaut : 5 000                       |
| `category` | string  | Non         | Slug d'une catégorie, ou plusieurs séparés par des virgules              |
| `limit`    | int     | Non         | Nombre max de résultats (1 à 500, plafonné à 200 par configuration)      |
| `page`     | int     | Non         | Numéro de page                                                           |
| `page_size`| int     | Non         | Taille de page (max 200)                                                 |
| `q`        | string  | Non         | Texte cherché dans le nom, l'adresse et la ville (appliqué **après** le filtre spatial) |
| `ordering` | string  | Non         | `distance` (défaut) ou `name`                                            |

\* Sans `lat`/`lon`, l'API bascule en mode liste paginée (usage administrateur)
et accepte alors `is_active`, `city`, `source` et `search`.

**Exemple**

```bash
curl "http://localhost:8000/api/services/?lat=48.8566&lon=2.3522&radius=5000&category=pharmacie"
```

**Réponse** (extrait)

```json
{
  "count": 19,
  "num_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 42,
      "name": "Pharmacie de l'Île Saint-Louis",
      "category": {
        "id": 3,
        "name": "Pharmacie",
        "slug": "pharmacie",
        "icon": "capsule",
        "color": "#20c997",
        "service_count": 19
      },
      "address": "",
      "city": "Paris",
      "postal_code": "75004",
      "phone": "",
      "website": "",
      "opening_hours": "",
      "latitude": 48.8517,
      "longitude": 2.3567,
      "distance": 353.9,
      "source": "overpass",
      "is_active": true
    }
  ]
}
```

> **`distance` est toujours en mètres** et arrondie à deux décimales. Elle vaut
> `null` hors requête de proximité.

### Points d'entrée dérivés

| Méthode | URL                        | Description                                        | Auth |
| ------- | -------------------------- | -------------------------------------------------- | ---- |
| `GET`   | `/api/services/near/`      | Alias explicite (lat/lon obligatoires)             | Non  |
| `GET`   | `/api/services/facets/`    | Compteurs par catégorie **dans le rayon**          | Non  |
| `GET`   | `/api/services/nearest/`   | Le plus proche de chaque catégorie                 | Non  |
| `GET`   | `/api/services/stats/`     | Volumétrie globale par catégorie                   | Non  |
| `POST`  | `/api/services/import/`    | Lance un import asynchrone (GeoJSON ou Overpass)   | Oui (staff) |
| `GET`   | `/api/tasks/<task_id>/`    | État d'une tâche Celery                            | Oui (staff) |

---

### Liens Google Maps, Waze, Apple Plans (`links`)

Chaque service **et** chaque favori porte un objet `links`, construit côté serveur
(`backend/services/links.py`) : le client n'a aucune URL à fabriquer.

```json
"links": {
  "google_maps": "https://www.google.com/maps/search/?api=1&query=48.857000,2.353000",
  "google_directions": "https://www.google.com/maps/dir/?api=1&destination=48.857000,2.353000&travelmode=walking",
  "google_directions_driving": "…&travelmode=driving",
  "google_directions_transit": "…&travelmode=transit",
  "waze": "https://waze.com/ul?ll=48.857000,2.353000&navigate=yes",
  "apple_maps": "https://maps.apple.com/?daddr=48.857000,2.353000&dirflg=w",
  "geo": "geo:48.857000,2.353000?q=48.857000,2.353000"
}
```

Les itinéraires n'ont pas d'origine : l'application de carte part de la position de
l'appareil. Les réponses de proximité ajoutent aussi `walking_minutes` (80 m/min).

### `GET /api/services/facets/?lat&lon&radius&q`

Nombre de services **par catégorie dans le rayon** (et non dans toute la base). Ces
compteurs alimentent les filtres et ne changent pas quand une catégorie est cochée.

```json
{ "radius": 5000, "total": 10,
  "results": [{ "slug": "pharmacie", "name": "Pharmacie", "icon": "capsule", "color": "#20c997", "count": 1 }] }
```

### `GET /api/services/nearest/?lat&lon&radius&per_category=1&category=`

« Où est la pharmacie / l'hôpital / le garage le plus proche ? » en une requête : un
classement par distance est calculé **par catégorie** (fonction de fenêtre SQL), puis
seuls les `per_category` (1 à 5) premiers sont gardés. Réponse non paginée, triée par
distance.

---

## 3. Catégories

### `GET /api/categories/`

Renvoie le référentiel complet, annoté du nombre de services par catégorie.
Réponse **non paginée** (référentiel court).

```bash
curl "http://localhost:8000/api/categories/"
```

```json
[
  {
    "id": 1,
    "name": "Commerce de proximité",
    "slug": "commerce",
    "icon": "basket",
    "color": "#198754",
    "description": "",
    "display_order": 10,
    "is_active": true,
    "service_count": 1
  }
]
```

Ajouter `?include_inactive=1` pour inclure les catégories désactivées.

---

## 4. Favoris personnels

Toutes les routes exigent un token. **Les favoris sont systématiquement filtrés
par utilisateur** : il est impossible de lire ou modifier ceux d'un autre compte.

| Méthode  | URL                        | Description                     | Auth |
| -------- | -------------------------- | ------------------------------- | ---- |
| `GET`    | `/api/favorites/`          | Liste ses favoris               | Oui  |
| `POST`   | `/api/favorites/`          | Crée un favori                  | Oui  |
| `GET`    | `/api/favorites/<id>/`     | Détail d'un favori              | Oui  |
| `PATCH`  | `/api/favorites/<id>/`     | Modification partielle          | Oui  |
| `PUT`    | `/api/favorites/<id>/`     | Remplacement complet            | Oui  |
| `DELETE` | `/api/favorites/<id>/`     | Suppression                     | Oui  |
| `GET`    | `/api/favorites/count/`    | Nombre de favoris courants      | Oui  |
| `POST`   | `/api/favorites/park/`     | « Je me gare ici » (voir ci-dessous) | Oui |
| `GET`    | `/api/favorites/parking/`  | Parking actif (`204` s'il n'y en a pas) | Oui |
| `GET`    | `/api/favorites/history/`  | Historique : favoris archivés   | Oui  |
| `POST`   | `/api/favorites/<id>/archive/` | Range dans l'historique     | Oui  |
| `POST`   | `/api/favorites/<id>/restore/` | Sort de l'historique        | Oui  |
| `GET`    | `/api/tags/`               | Mes étiquettes (+ `favorite_count`) | Oui |
| `PATCH`/`DELETE` | `/api/tags/<id>/`  | Renommer, recolorer, supprimer  | Oui  |

**Champs d'un favori** : `label`, `kind` (`place`, `parking`, `home`, `work`, `other`),
`tags` (lecture) / `tag_names` (écriture, créées à la volée), `address`, `notes`,
`expires_at` (fin d'un stationnement payé), `accuracy_m`, `archived_at`, `links`.

**Filtres de liste** : `kind=parking,home`, `tag=boulot,week-end` (au moins une),
`q=texte`, `status=active|archived|all`, `ordering=recent|oldest|label|distance`
(`distance` exige `lat`/`lon`).

### Parking et historique (« retrouver mes traces »)

- Un favori n'est pas supprimé quand on n'en a plus besoin : il est **archivé**
  (`archived_at`) et rejoint l'historique. `DELETE` reste définitif.
- Il n'existe qu'**un seul parking actif** par utilisateur (contrainte unique en base).
  En enregistrer un nouveau archive automatiquement le précédent : la liste des
  anciens parkings est `GET /api/favorites/history/?kind=parking`.

```bash
# Je me gare ici (libellé par défaut : « Ma voiture »)
curl -X POST http://localhost:8000/api/favorites/park/ \
  -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" \
  -d '{"latitude": 48.857, "longitude": 2.353, "notes": "Niveau -2, place 42",
       "expires_at": "2026-11-25T18:30:00Z", "tag_names": ["boulot"]}'

# Où est ma voiture, et à quelle distance ?
curl "http://localhost:8000/api/favorites/parking/?lat=48.8566&lon=2.3522" \
  -H "Authorization: Token $TOKEN"
```

### Créer un favori

Deux formats de coordonnées sont acceptés.

**Format 1 — latitude / longitude**

```bash
TOKEN="43ead30f687714264632b24733a001359ac04b98"

curl -X POST http://localhost:8000/api/favorites/ \
  -H "Authorization: Token $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "label": "Ma voiture est garée ici",
        "latitude": 48.8570,
        "longitude": 2.3530,
        "notes": "Niveau -2, place 42",
        "color": "#dc3545"
      }'
```

**Format 2 — GeoJSON (envoi direct depuis Leaflet)**

```bash
curl -X POST http://localhost:8000/api/favorites/ \
  -H "Authorization: Token $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "label": "Point carte",
        "coordinate_source": {"type": "Point", "coordinates": [2.3600, 48.8600]}
      }'
```

> Le champ `coordinate_source` attend l'ordre GeoJSON : **[longitude, latitude]**.

### Modifier / supprimer

```bash
curl -X PATCH http://localhost:8000/api/favorites/1/ \
  -H "Authorization: Token $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"label": "Nouveau libellé"}'

curl -X DELETE http://localhost:8000/api/favorites/1/ \
  -H "Authorization: Token $TOKEN"
```

### Connaître les favoris à proximité

```bash
curl "http://localhost:8000/api/favorites/?lat=48.8566&lon=2.3522" \
  -H "Authorization: Token $TOKEN"
```

Les favoris sont alors triés par distance croissante et annotés d'un champ
`distance`.

---

## 5. Géocodage d'adresse

### `GET /api/geocode/?q=<adresse>`

Convertit une adresse en coordonnées via Nominatim. Le géocodage passe
**obligatoirement par le backend**, qui applique la politique d'usage
(User-Agent identifiable, 1 requête/seconde) et met le résultat en cache 24 h.

```bash
curl "http://localhost:8000/api/geocode/?q=Tour%20Eiffel%20Paris"
```

| Code  | Signification                                                          |
| ----- | ---------------------------------------------------------------------- |
| `200` | Adresse trouvée (renvoie `latitude`, `longitude`, `display_name`)      |
| `400` | Requête trop courte (3 caractères minimum)                             |
| `404` | Adresse introuvable                                                    |
| `503` | Service de géocodage indisponible — proposer la saisie manuelle        |

---

## 6. Codes d'erreur

| Code  | Signification                                                        |
| ----- | -------------------------------------------------------------------- |
| `400` | Paramètres invalides (rayon hors bornes, coordonnées manquantes…)     |
| `401` | Authentification requise ou token invalide                           |
| `403` | Authentifié mais non autorisé (action réservée au staff)             |
| `404` | Ressource inexistante ou n'appartenant pas à l'utilisateur           |
| `429` | Trop de requêtes (throttling : 120/min anonyme, 600/min authentifié) |
| `503` | Dépendance externe indisponible (Overpass, Nominatim)                |

Les erreurs de validation DRF renvoient un objet dont les clés sont les champs
fautifs :

```json
{ "radius": ["Le rayon ne peut pas dépasser 50000 mètres (50 km)."] }
```

---

## 7. Limites et quotas

| Limite                          | Valeur      | Variable d'environnement          |
| ------------------------------- | ----------- | --------------------------------- |
| Rayon de recherche maximal      | 50 000 m    | `MAX_SEARCH_RADIUS_M`             |
| Rayon par défaut                | 5 000 m     | `DEFAULT_SEARCH_RADIUS_M`         |
| Résultats max par requête       | 200         | `MAX_SERVICES_PER_REQUEST`        |
| Taille de page maximale         | 200         | —                                 |
| Throttling anonyme              | 120/min     | `THROTTLE_ANON`                   |
| Throttling authentifié          | 600/min     | `THROTTLE_USER`                   |
| Throttling proximité/géocodage  | 240/min     | `THROTTLE_PROXIMITY`              |
| Cache des réponses Overpass     | 900 s       | `OVERPASS_CACHE_TTL`              |
| Cache des géocodages réussis    | 24 h        | —                                 |
