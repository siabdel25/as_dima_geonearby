# ROADMAP — GeoNearby

Vision et jalons du produit. Les tâches concrètes sont dans [TODO.md](TODO.md).
Les jalons sont ordonnés, **non datés** : chacun commence quand le précédent est
vérifié sur un vrai appareil.

## Vision

GeoNearby répond à deux questions de tous les jours, vite et hors-ligne si
besoin :

1. **« Qu'y a-t-il près de moi ? »** — le service utile le plus proche, trié par
   distance réelle, avec l'itinéraire en un tap.
2. **« Où ai-je laissé / retenu quelque chose ? »** — ma voiture, mon domicile,
   un lieu à retrouver, avec son historique.

L'application se juge à la rapidité du geste : enregistrer sa voiture doit
tenir en **un tap**, la retrouver en **un tap**.

## Principes

- **Vie privée d'abord** : pas de suivi continu de la position ; la position
  n'est lue que sur action de l'utilisateur. Les lieux sont privés par défaut,
  isolés par utilisateur côté serveur.
- **Le serveur calcule, le client affiche** : distances, tri et liens viennent
  de PostGIS et de l'API ; le client ne reconstruit pas ces règles.
- **Hors-ligne honnête** : ce qui est affiché hors-ligne est identifié comme
  tel ; aucune donnée d'un compte ne survit à sa déconnexion.
- **Données ouvertes, usage poli** : OpenStreetMap, Overpass et Nominatim dans
  le respect de leurs politiques (cache, 1 requête/s, attribution).
- **Aucun secret dans le code** : tout passe par l'environnement.

## État actuel — v1.1 « Mes lieux » (livrée)

- Proximité PostGIS : `dwithin` puis `Distance`, recherche texte, compteurs par
  catégorie (`facets`), le plus proche par catégorie (`nearest`).
- Lieux personnels typés (lieu, parking, domicile, travail), étiquettes,
  archivage, historique restaurable.
- « Je me gare ici » : un seul parking actif, ancien parking archivé, temps
  écoulé, distance et direction de retour, échéance affichée.
- Liens Google Maps, Waze, Apple Plans et partage sur chaque lieu.
- PWA installable, cache hors-ligne partiel, interface refondue (desktop et
  mobile).

## v1.2 — Fiabilité et qualité

*Objectif : pouvoir livrer sans crainte.*

- Tests frontend (Vitest) et parcours e2e (Playwright) ; CI backend + frontend.
- Accessibilité : focus piégé dans les boîtes de dialogue, passage au lecteur
  d'écran, contrastes vérifiés.
- Mode sombre complet (interface et fond de carte).
- Vérification sur appareils réels en HTTPS (GPS, installation, hors-ligne).
- Déploiement de production documenté : HTTPS, `sw.js` en `no-store`, sauvegarde
  de la base, supervision de Celery.
- Durcissement de l'authentification : validateurs de mot de passe, throttling
  de la connexion, réinitialisation du mot de passe.

**Terminé quand** la CI est verte sur chaque changement et qu'un parcours
« garer → retrouver » a été joué sur un téléphone réel.

## v1.3 — Rappels et usage sans réseau

*Objectif : ne jamais perdre sa voiture, même sans connexion.*

- **Enregistrer son parking hors-ligne** : file d'attente locale (Background
  Sync) rejouée au retour du réseau — un sous-sol de parking n'a souvent pas de
  réception, c'est le cas d'usage le plus critique.
- **Rappel d'échéance** du stationnement (notification locale / Web Push) :
  `expires_at` est déjà stocké et affiché.
- Parking actif et lieux disponibles hors-ligne de façon fiable, avec un
  indicateur « données de il y a X min ».
- Photo du parking et note vocale facultatives.

**Terminé quand** un parking enregistré sans réseau apparaît sur le serveur au
retour de la connexion, et qu'un rappel est reçu app fermée.

## v1.4 — Des données plus utiles

*Objectif : des résultats plus pertinents que « le plus proche ».*

- « Ouvert maintenant » (analyse des horaires OSM), tri et filtre associés.
- Import Overpass périodique par ville (Celery Beat) et fraîcheur affichée.
- Géocodage inverse pour remplir l'adresse des lieux enregistrés.
- Catégories supplémentaires (recharge électrique, distributeur, toilettes…) et
  sous-catégories.
- Signalement d'une donnée erronée (service fermé, mauvaise position).

**Terminé quand** un service fermé n'est plus proposé comme « ouvert » et que
les données d'une ville se rafraîchissent sans intervention.

## v2.0 — Partage

*Objectif : sortir du cadre purement individuel, sans sacrifier la vie privée.*

- Partager un lieu ou la position de sa voiture par lien en lecture seule, avec
  expiration.
- Listes de lieux partagées (famille, équipe) avec droits de lecture/écriture.
- Plusieurs véhicules (voiture, vélo, moto) avec un parking actif par véhicule.
- Export / import de l'historique (GPX, GeoJSON).
- Internationalisation : anglais, arabe (RTL).

**À trancher avant** : le modèle de partage (qui voit quoi, révocation) et la
règle « un seul parking actif » qui deviendra « un par véhicule ».

## Non-objectifs

- Navigation guidée tour par tour : on **délègue** à Google Maps, Waze ou Apple
  Plans via les liens.
- Suivi permanent de la position ou historique de déplacements.
- Avis, notes et contenu généré par les utilisateurs sur les services.
- Application native : la PWA reste le seul client tant qu'elle suffit.

## Risques et questions ouvertes

| Sujet | Risque | Piste |
| --- | --- | --- |
| Instances publiques Overpass / Nominatim | Limites d'usage, indisponibilité | Cache Redis, import hors-ligne, instance dédiée si le trafic le justifie |
| Fonds de carte OSM | Politique d'usage des tuiles | URL configurable (`VITE_TILE_URL`), fournisseur dédié en production |
| Cache hors-ligne partagé entre comptes | Fuite de données sur appareil partagé | Purge à la déconnexion (en place) ; test automatisé à écrire |
| Web Push sur iOS | Support limité hors PWA installée | Dégrader vers un rappel visible à l'ouverture |
| Distances à pied | Estimation à 80 m/min, sans réseau piéton réel | Acceptable jusqu'à 3 km ; routage piéton si besoin |
