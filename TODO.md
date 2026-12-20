# TODO — GeoNearby

Tâches concrètes, par priorité. La vision et les jalons sont dans
[ROADMAP.md](ROADMAP.md). Cocher une case quand c'est livré **et** vérifié.

Dernière mise à jour : 2026-11-25, après la refonte « parking, étiquettes,
historique, liens de carte ».

---

## Fait (refonte du 2026-11-25)

- [x] Revue d'architecture : index GiST dupliqués supprimés, `is_active` des
      favoris remplacé par `archived_at`, `Favorite.category` complété par un
      vrai modèle `Tag`.
- [x] API de proximité : `q`, `ordering`, `facets`, `nearest`, `walking_minutes`.
- [x] Liens Google Maps / Waze / Apple Plans (`links`) sur services et favoris.
- [x] Étiquettes personnelles (`tag_names`, filtre `?tag=`, `/api/tags/`).
- [x] Parking : « Je me gare ici », un seul parking actif, archivage, historique,
      restauration.
- [x] Refonte visuelle du frontend (tokens `--gn-*`, marqueurs-panneaux, carte
      « Ma voiture », tiroir mobile, onglets Explorer / Mes lieux / Historique).
- [x] Cache API du Service Worker vidé à la déconnexion.
- [x] 57 tests backend, `docs/API.md` et README à jour.

---

## P0 — À faire tout de suite

- [ ] **Reconstruire l'image du frontend** : `docker compose up -d --build backend frontend`.
      Le conteneur nginx (port 8081) sert encore l'ancienne interface, et
      `geonearby-backend` est resté bloqué à l'état « Created » après un
      incident du démon Docker.
- [ ] **Relancer les 57 tests dans Docker** après la reconstruction :
      `docker compose exec backend python manage.py test services`.
- [ ] **Appliquer la migration `0002`** dans chaque environnement
      (`docker compose exec backend python manage.py migrate`) : elle supprime
      `Favorite.is_active` après avoir converti les favoris inactifs en archivés.
- [ ] Vérifier de bout en bout sur un **vrai téléphone en HTTPS** : GPS réel,
      « Je me gare ici », itinéraire, installation PWA. Les essais ont eu lieu
      sur la position de repli (Paris), donc la distance de retour à la voiture
      n'a jamais été observée avec un vrai GPS.

## P1 — Qualité et fiabilité

### Tests
- [ ] **Aucun test frontend aujourd'hui.** Ajouter Vitest + Vue Test Utils :
      `favoritesStore` (`applyNewParking`, archivage/restauration),
      `utils/format.js`, `utils/geo.js`, `ParkingCard`, `TagInput`.
- [ ] Test e2e Playwright du parcours : connexion → « Je me gare ici » →
      nouveau parking → Historique → Restaurer.
- [ ] Test de non-régression du cache SW : après déconnexion, les favoris ne
      sont plus servis hors-ligne.
- [ ] Brancher backend + frontend dans une CI (lint, tests, build).

### Accessibilité
- [ ] Piéger le focus dans `SaveSpotSheet` et `AuthModal` (Tab ne doit pas
      sortir de la boîte de dialogue) et le rendre à l'élément déclencheur.
- [ ] Passage au lecteur d'écran (VoiceOver / TalkBack) sur la carte parking
      et le tiroir mobile ; vérifier les contrastes avec l'outil Lighthouse.
- [ ] Alternative clavier au glissement du tiroir mobile (la poignée répond
      déjà à Entrée / Espace, à tester).

### Interface
- [ ] **Mode sombre** : les tokens `--gn-*` sont prêts, il reste les variantes
      et le fond de carte.
- [ ] Géolocalisation : bouton « Réessayer » explicite et message plus clair que
      « La localisation a expiré » quand le GPS tarde (timeout actuel 10 s).
- [ ] `AuthModal` : le texte dit encore « favoris » ; l'aligner sur « lieux » et
      reprendre le style (champs, erreurs, mot de passe oublié).
- [ ] Le champ `Favorite.color` n'est plus utilisé par l'interface (la couleur
      vient du type de lieu) : le réutiliser ou le déprécier.
- [ ] Afficher la précision GPS dans la carte « Ma voiture » quand elle est
      mauvaise (> 50 m) pour éviter une fausse impression d'exactitude.

### Backend
- [ ] **Géocodage inverse** pour remplir `Favorite.address` (tâche Celery +
      Nominatim, 1 requête/s, cache Redis) : aujourd'hui le champ reste vide
      sauf pour les services enregistrés.
- [ ] `RegisterView` : appliquer les validateurs de mot de passe de Django et un
      throttle dédié à `login` / `register`.
- [ ] Throttle `proximity` (240/min) : une recherche déclenche 3 requêtes
      (liste, `facets`, `nearest`) ; vérifier que la saisie au clavier ne
      l'épuise pas, sinon passer à une réponse combinée.
- [ ] `ServiceViewSet` renvoie un queryset **tranché** (`[:limit]`) : fragile
      si un filtre DRF est ajouté un jour. Plafonner dans la pagination.
- [ ] Schéma OpenAPI : avertissements `drf-spectacular` (champ `location`,
      `LoginView`/`MeView`/`RegisterView`/`GeocodeView` sans serializer).
- [ ] Ajouter `TagAdmin` dans l'admin Django.
- [ ] Pagination côté client des favoris (le client demande `page_size=200`).
- [ ] Formatage `black` / `isort` : plusieurs lignes dépassent 88 colonnes.

### Docs
- [ ] `CLAUDE.md` : mentionner `Tag`, l'archivage (`archived_at`), la règle du
      parking unique et `links.py`.
- [ ] README : documenter le mode « développement avec proxy Vite »
      (`VITE_DEV_PROXY`) tel qu'utilisé pour les vérifications visuelles.

## P2 — Améliorations

- [ ] « Ouvert maintenant » : analyser `opening_hours` (format OSM) au lieu du
      texte libre.
- [ ] Photo du parking (étage, pilier) en pièce jointe d'un favori.
- [ ] Rappel d'échéance de parking (voir ROADMAP v1.3) : `expires_at` est
      stocké et affiché, aucun rappel n'est envoyé.
- [ ] Export de l'historique en GPX / GeoJSON.
- [ ] Partage d'un lieu par lien public en lecture seule.
- [ ] Import Overpass périodique par ville (Celery Beat) et indicateur de
      fraîcheur des données.
- [ ] Internationalisation (français, anglais, arabe avec RTL).

---

## Points de vigilance connus

- La position de **repli** (Paris) ne produit jamais de distance de retour à la
  voiture : c'est voulu, ne pas « corriger ».
- Le cache `geonearby-api` est indexé par URL : toute nouvelle donnée privée
  servie par `/api/` doit rester couverte par la purge à la déconnexion.
- `.env` n'est pas sourçable en shell (parenthèses non quotées dans
  `GEO_USER_AGENT`) : lire les valeurs avec `grep`, ou quoter la variable.
- Le JS de Bootstrap n'est pas chargé : ne pas utiliser `data-bs-*`.
