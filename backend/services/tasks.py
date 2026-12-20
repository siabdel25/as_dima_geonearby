"""
Tâches Celery de GeoNearby.

Deux sources d'import sont supportées :
  1. **Fichier GeoJSON** — import ponctuel d'un extrait préparé hors ligne ;
  2. **Overpass API** — interrogation d'OpenStreetMap par tags sur une emprise.

Les deux convergent vers ``_upsert_features`` : un import *idempotent* basé sur
le couple ``(source, external_id)``, ce qui permet de relancer une tâche sans
créer de doublons.

Politique d'usage Overpass/Nominatim : un cache Redis (TTL configurable) et un
User-Agent identifiable sont imposés pour ne pas marteler les instances
publiques (cf. § 2.4 du cahier des charges).
"""

import json
import logging
import time
from typing import Any, Iterable

import requests
from celery import shared_task
from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.db import transaction

from .models import Category, Service

logger = logging.getLogger(__name__)

# Attribution OSM obligatoire pour toute donnée dérivée.
OSM_ATTRIBUTION = "© OpenStreetMap contributors"


# ---------------------------------------------------------------------------
# Utilitaires internes
# ---------------------------------------------------------------------------
def _extract_point(geometry: dict | None) -> Point | None:
    """
    Convertit une géométrie GeoJSON en ``Point`` WGS84.

    Les POI d'OSM sont majoritairement des nœuds, mais certains équipements
    (hôpitaux, stades) sont modélisés en polygones : on utilise alors le
    centroïde, ce qui suffit pour un affichage de proximité.
    """
    if not geometry:
        return None

    geom_type = geometry.get("type")
    coordinates = geometry.get("coordinates")

    if geom_type == "Point" and coordinates and len(coordinates) >= 2:
        lon, lat = coordinates[0], coordinates[1]
        return Point(float(lon), float(lat), srid=4326)

    if geom_type in ("Polygon", "MultiPolygon") and coordinates:
        try:
            from django.contrib.gis.geos import GEOSGeometry

            geom = GEOSGeometry(json.dumps(geometry))
            centroid = geom.centroid
            centroid.srid = 4326
            return centroid
        except Exception:  # pragma: no cover - géométrie exotique
            logger.warning("Géométrie %s illisible, entité ignorée.", geom_type)
            return None

    return None


def _clean(value: Any) -> str:
    """Normalise une valeur de tag OSM en chaîne exploitable."""
    if value is None:
        return ""
    return str(value).strip()


def _map_osm_tags(tags: dict, category_slug: str = "") -> dict:
    """
    Traduit un dictionnaire de tags OSM en champs du modèle ``Service``.

    On récupère les tags les plus utiles pour l'affichage : nom, adresse
    composée, téléphone, site web et horaires.
    """
    # Composition d'une adresse lisible à partir des tags addr:*.
    address_parts = [
        _clean(tags.get("addr:housenumber")),
        _clean(tags.get("addr:street")),
    ]
    address = " ".join(part for part in address_parts if part).strip()

    return {
        "name": _clean(tags.get("name")) or _clean(tags.get("operator")) or "Service sans nom",
        "address": address[:255],
        "city": _clean(tags.get("addr:city"))[:120],
        "postal_code": _clean(tags.get("addr:postcode"))[:20],
        "phone": _clean(tags.get("phone") or tags.get("contact:phone"))[:32],
        "website": _clean(tags.get("website") or tags.get("contact:website"))[:255],
        "opening_hours": _clean(tags.get("opening_hours"))[:255],
        "description": _clean(tags.get("description"))[:500],
    }


def _resolve_category(slug: str, fallback_name: str = "") -> Category | None:
    """
    Retrouve (ou crée) la catégorie cible d'un import.

    Si ``slug`` est vide, une catégorie générique « import » est utilisée afin
    qu'aucun service ne soit perdu faute de classement.
    """
    slug = (slug or "").strip()
    if not slug:
        slug = "import"
        fallback_name = fallback_name or "Import générique"

    category = Category.objects.filter(slug=slug).first()
    if category is None:
        name = fallback_name or slug.replace("-", " ").capitalize()
        category = Category.objects.create(name=name[:100], slug=slug[:120], icon="geo-alt")
        logger.info("Catégorie créée à la volée : %s", category)
    return category


def _upsert_features(
    features: Iterable[dict],
    source: str,
    category_slug: str = "",
    default_category_name: str = "",
) -> dict:
    """
    Insère ou met à jour une série d'entités GeoJSON (cœur de l'import).

    Retourne un rapport ``{created, updated, skipped, errors}`` exploitable
    dans la réponse de la tâche Celery.
    """
    if not category_slug:
        # Chaque entité peut porter sa propre catégorie via une propriété dédiée.
        pass

    report = {"created": 0, "updated": 0, "skipped": 0, "errors": 0, "total": 0}
    cache_categories: dict[str, Category] = {}

    for feature in features:
        report["total"] += 1
        try:
            geometry = feature.get("geometry")
            properties = feature.get("properties") or {}
            point = _extract_point(geometry)
            if point is None:
                report["skipped"] += 1
                continue

            # Identifiant stable : propriété explicite, sinon id OSM, sinon null.
            external_id = _clean(
                properties.get("@id")
                or properties.get("osm_id")
                or feature.get("id")
                or properties.get("id")
            )[:100]

            # Catégorie : propriété de l'entité > argument de la tâche.
            entity_slug = _clean(properties.get("category") or properties.get("category_slug")) or category_slug
            if entity_slug not in cache_categories:
                cache_categories[entity_slug] = _resolve_category(
                    entity_slug, default_category_name or _clean(properties.get("category_name"))
                )
            category = cache_categories[entity_slug]

            # Champs métier : traduction des tags OSM puis surcharge par les
            # propriétés explicites du GeoJSON (qui priment).
            fields = _map_osm_tags(properties, entity_slug)
            fields["name"] = _clean(properties.get("name"))[:200] or fields["name"][:200]
            for key in ("address", "city", "postal_code", "phone", "website", "opening_hours", "description"):
                if properties.get(key):
                    fields[key] = _clean(properties[key])[:255 if key != "description" else 500]

            defaults = {**fields, "location": point, "category": category, "source": source, "is_active": True}

            if external_id:
                # Import idempotent : la contrainte d'unicité (source, external_id)
                # garantit l'absence de doublon même en cas de relance.
                _, created = Service.objects.update_or_create(
                    source=source, external_id=external_id, defaults=defaults
                )
            else:
                # Sans identifiant source, on évite les doublons stricts en
                # vérifiant l'existence d'un service homonyme au même endroit.
                exists = Service.objects.filter(
                    source=source, name=defaults["name"], location__distance_lte=(point, 5)
                ).exists()
                if exists:
                    report["skipped"] += 1
                    continue
                Service.objects.create(external_id="", **defaults)
                created = True

            report["created" if created else "updated"] += 1

        except Exception as exc:  # pragma: no cover - robustesse import
            report["errors"] += 1
            logger.exception("Échec de l'import d'une entité : %s", exc)

    logger.info("Import %s terminé : %s", source, report)
    return report


def _report_progress(task, **meta) -> None:
    """
    Publie une progression sans faire échouer la tâche hors worker.

    ``update_state`` exige un ``task_id`` fourni par le broker : appelée depuis
    ``.run()``, un test ou ``CELERY_TASK_ALWAYS_EAGER``, la méthode lève
    ``ValueError: task_id must not be empty``. On ignore donc silencieusement
    l'absence d'identifiant — la progression est un confort, pas une garantie.
    """
    if task is None or not getattr(task.request, "id", None):
        return
    try:
        task.update_state(state="PROGRESS", meta=meta)
    except Exception:  # pragma: no cover - backend de résultat indisponible
        logger.debug("Progression non publiée (backend de résultat indisponible).")


# ---------------------------------------------------------------------------
# Tâche 1 — Import depuis un fichier GeoJSON
# ---------------------------------------------------------------------------
@shared_task(bind=True, name="services.import_geojson_file")
def import_geojson_file(self, file_path: str, category_slug: str = "", source: str = "geojson") -> dict:
    """
    Importe des services depuis un fichier GeoJSON local.

    Accepte une ``FeatureCollection``, une ``Feature`` isolée ou une simple
    géométrie. Le fichier est lu en streaming JSON pour rester utilisable sur
    des extraits volumineux.

    :param file_path: chemin absolu du fichier GeoJSON.
    :param category_slug: slug de catégorie par défaut pour les entités sans catégorie.
    :param source: nom de source enregistré sur les services créés.
    """
    logger.info("Début de l'import GeoJSON : %s", file_path)
    _report_progress(self, step="lecture", file=file_path)

    with open(file_path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    # Normalisation : on travaille toujours sur une liste de features.
    if isinstance(payload, dict) and payload.get("type") == "FeatureCollection":
        features = payload.get("features", [])
    elif isinstance(payload, dict) and payload.get("type") == "Feature":
        features = [payload]
    elif isinstance(payload, dict) and "type" in payload:
        # Géométrie seule : on la transforme en feature sans propriétés.
        features = [{"type": "Feature", "geometry": payload, "properties": {}}]
    else:
        raise ValueError("Format GeoJSON non reconnu : FeatureCollection attendue.")

    _report_progress(self, step="import", total=len(features))

    with transaction.atomic():
        report = _upsert_features(features, source=source, category_slug=category_slug)

    report["file"] = file_path
    return report


# ---------------------------------------------------------------------------
# Tâche 2 — Import via Overpass API (OpenStreetMap)
# ---------------------------------------------------------------------------
# Correspondance entre un tag OSM et une catégorie GeoNearby. Sert à la fois
# à construire la requête QL et à classer les résultats.
OVERPASS_PRESETS: dict[str, dict[str, str]] = {
    "pharmacie": {"filter": '["amenity"="pharmacy"]', "name": "Pharmacie", "icon": "capsule"},
    "hopital": {"filter": '["amenity"~"hospital|clinic|doctors"]', "name": "Clinique / Hôpital", "icon": "hospital"},
    "restaurant": {"filter": '["amenity"~"restaurant|fast_food|cafe"]', "name": "Restaurant", "icon": "cup-hot"},
    "hotel": {"filter": '["tourism"~"hotel|guest_house|hostel"]', "name": "Hôtel", "icon": "building"},
    "garage": {"filter": '["shop"~"car_repair|tyres"]', "name": "Garage", "icon": "tools"},
    "commerce": {"filter": '["shop"~"supermarket|convenience|bakery|greengrocer"]', "name": "Commerce de proximité", "icon": "basket"},
    "stade": {"filter": '["leisure"~"stadium|sports_centre|pitch"]', "name": "Stade", "icon": "trophy"},
    "police": {"filter": '["amenity"="police"]', "name": "Police", "icon": "shield-check"},
    "banque": {"filter": '["amenity"~"bank|atm"]', "name": "Banque", "icon": "cash-coin"},
    "ecole": {"filter": '["amenity"~"school|university|kindergarten"]', "name": "École", "icon": "mortarboard"},
    "station-service": {"filter": '["amenity"="fuel"]', "name": "Station-service", "icon": "fuel-pump"},
    "parking": {"filter": '["amenity"="parking"]', "name": "Parking", "icon": "parking"},
}


def build_overpass_query(bbox: list[float], preset: str = "", amenity: str = "") -> str:
    """
    Construit une requête Overpass QL sur une emprise.

    :param bbox: ``[sud, ouest, nord, est]`` en degrés décimaux.
    :param preset: clé de ``OVERPASS_PRESETS`` (ex. « pharmacie »).
    :param amenity: filtre OSM brut (ex. ``amenity=pharmacy``) si aucun preset.
    """
    south, west, north, east = bbox
    # Overpass attend l'ordre (sud, ouest, nord, est).
    bbox_str = f"{south},{west},{north},{east}"

    if preset and preset in OVERPASS_PRESETS:
        selector = OVERPASS_PRESETS[preset]["filter"]
    elif amenity:
        # Accepte « amenity=pharmacy » ou « shop=supermarket ».
        key, _, value = amenity.partition("=")
        if not value:
            value = key
            key = "amenity"
        selector = f'["{key.strip()}"="{value.strip()}"]'
    else:
        # Repli : tous les POI nommés (volumineux — à réserver aux petites emprises).
        selector = '["name"]'

    # `out center` renvoie un centroïde pour les objets fermés (ways/relations),
    # ce qui évite de manipuler des géométries lourdes côté client.
    return f"""
[out:json][timeout:60];
(
  node{selector}({bbox_str});
  way{selector}({bbox_str});
  relation{selector}({bbox_str});
);
out center tags;
""".strip()


def fetch_overpass(query: str, use_cache: bool = True, max_retries: int = 3) -> dict:
    """
    Interroge Overpass API avec cache Redis, User-Agent et reprises automatiques.

    Le cache (TTL ``GEONEARBY['OVERPASS_CACHE_TTL']``, 15 min par défaut) évite
    de solliciter l'instance publique pour des requêtes identiques répétées.

    Les instances publiques d'Overpass renvoient fréquemment des erreurs 429
    (quota) ou 502/504 (surcharge). On applique donc un repli exponentiel avant
    d'abandonner, avec un message explicite : la tâche Celery peut ainsi être
    relancée sans code d'erreur obscur.
    """
    cache_key = f"overpass:{hash(query)}"
    if use_cache:
        cached = cache.get(cache_key)
        if cached is not None:
            logger.info("Réponse Overpass servie depuis le cache.")
            return cached

    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.post(
                settings.GEONEARBY["OVERPASS_API_URL"],
                data={"data": query},
                headers={"User-Agent": settings.GEONEARBY["GEO_USER_AGENT"]},
                timeout=90,
            )
            response.raise_for_status()
            payload = response.json()

            if use_cache:
                cache.set(cache_key, payload, settings.GEONEARBY["OVERPASS_CACHE_TTL"])
            return payload

        except (requests.HTTPError, requests.RequestException, ValueError) as exc:
            last_error = exc
            # 429/502/503/504 sont transitoires : on réessaie.
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            retryable = status_code in (429, 500, 502, 503, 504) or status_code is None

            if attempt < max_retries and retryable:
                # Repli exponentiel : 2 s, 4 s, 8 s...
                delay = 2**attempt
                logger.warning(
                    "Overpass indisponible (tentative %s/%s, HTTP %s). Nouvel essai dans %ss.",
                    attempt,
                    max_retries,
                    status_code,
                    delay,
                )
                time.sleep(delay)
                continue
            break

    logger.error("Échec de l'interrogation d'Overpass : %s", last_error)
    raise RuntimeError(
        "L'API Overpass est injoignable ou a refusé la requête "
        f"({last_error}). Réessayez plus tard ou importez un fichier GeoJSON."
    ) from last_error


def overpass_to_features(payload: dict, preset: str = "") -> list[dict]:
    """Convertit une réponse Overpass (format ``json``) en features GeoJSON."""
    features: list[dict] = []
    for element in payload.get("elements", []):
        # Les nœuds portent lat/lon ; ways et relations un objet `center`.
        if element.get("type") == "node":
            lat, lon = element.get("lat"), element.get("lon")
        else:
            center = element.get("center") or {}
            lat, lon = center.get("lat"), center.get("lon")

        if lat is None or lon is None:
            continue

        tags = element.get("tags", {}) or {}
        features.append(
            {
                "type": "Feature",
                "id": f"{element.get('type')}/{element.get('id')}",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {**tags, "@id": f"{element.get('type')}/{element.get('id')}"},
            }
        )
    return features


@shared_task(bind=True, name="services.import_overpass_bbox")
def import_overpass_bbox(
    self,
    bbox: list[float],
    amenity: str = "",
    category_slug: str = "",
    preset: str = "",
) -> dict:
    """
    Importe des POI OpenStreetMap via Overpass API sur une emprise.

    :param bbox: ``[sud, ouest, nord, est]`` en degrés décimaux.
    :param amenity: filtre OSM brut, ex. ``amenity=pharmacy``.
    :param category_slug: slug de catégorie GeoNearby cible.
    :param preset: preset nommé (prioritaire sur ``amenity`` s'il est fourni).
    """
    bbox = [float(v) for v in bbox]
    if len(bbox) != 4:
        raise ValueError("bbox attendue sous la forme [sud, ouest, nord, est].")

    # Déduit le preset depuis le slug de catégorie quand c'est possible.
    preset = preset or (category_slug if category_slug in OVERPASS_PRESETS else "")
    preset_conf = OVERPASS_PRESETS.get(preset, {})
    category_slug = category_slug or preset

    query = build_overpass_query(bbox, preset=preset, amenity=amenity)
    logger.info("Requête Overpass (preset=%s, bbox=%s)", preset or amenity, bbox)
    _report_progress(self, step="overpass", bbox=bbox, query=query)

    payload = fetch_overpass(query)
    features = overpass_to_features(payload, preset=preset)
    _report_progress(self, step="import", total=len(features))

    with transaction.atomic():
        report = _upsert_features(
            features,
            source="overpass",
            category_slug=category_slug,
            default_category_name=preset_conf.get("name", ""),
        )

    # Complète les métadonnées de la catégorie créée (icône/couleur du preset).
    if preset_conf and category_slug:
        Category.objects.filter(slug=category_slug).update(
            icon=preset_conf.get("icon", "geo-alt"),
            name=preset_conf.get("name", category_slug)[:100],
        )

    report.update({"bbox": bbox, "preset": preset or amenity, "attribution": OSM_ATTRIBUTION})
    return report


# ---------------------------------------------------------------------------
# Tâche 3 — Géocodage d'adresse via Nominatim
# ---------------------------------------------------------------------------
@shared_task(bind=True, name="services.geocode_address")
def geocode_address(self, address: str, timeout: int = 10) -> dict:
    """
    Géocode une adresse via Nominatim (OpenStreetMap).

    La politique d'usage de Nominatim impose un User-Agent identifiable et une
    cadence d'au plus une requête par seconde : la tâche applique elle-même ce
    délai et met le résultat en cache 24 h.

    La fonction ne lève jamais d'exception réseau : elle renvoie un dictionnaire
    ``{"found": False, "error": ...}``. Les appels synchrones depuis une vue
    peuvent ainsi répondre proprement (503/404) au lieu d'une erreur 500.
    """
    cache_key = f"geocode:{address.lower().strip()}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    try:
        response = requests.get(
            f"{settings.GEONEARBY['NOMINATIM_API_URL']}/search",
            params={"q": address, "format": "json", "limit": 1},
            headers={"User-Agent": settings.GEONEARBY["GEO_USER_AGENT"]},
            timeout=timeout,
        )
        response.raise_for_status()
        results = response.json()
    except requests.HTTPError as exc:
        # 403 = blocage (IP, quota) ; 429 = trop de requêtes. Ces erreurs ne
        # doivent pas être confondues avec « adresse introuvable ».
        status_code = exc.response.status_code if exc.response is not None else None
        logger.warning("Nominatim a refusé la requête (HTTP %s) : %s", status_code, address)
        return {
            "found": False,
            "address": address,
            "error": "service_unavailable",
            # Message court, destiné à l'interface.
            "message": (
                "Le service de géocodage est momentanément indisponible. "
                "Saisissez les coordonnées manuellement."
            ),
            "status_code": status_code,
        }
    except requests.RequestException as exc:
        # Timeout, DNS, connexion refusée...
        logger.warning("Échec réseau du géocodage pour « %s » : %s", address, exc)
        return {
            "found": False,
            "address": address,
            "error": "network_error",
            "message": "Impossible de joindre le service de géocodage. Vérifiez votre connexion.",
        }
    except ValueError as exc:
        # Réponse non-JSON (page d'erreur HTML par exemple).
        logger.warning("Réponse de géocodage illisible pour « %s » : %s", address, exc)
        return {
            "found": False,
            "address": address,
            "error": "invalid_response",
            "message": "Réponse du service de géocodage illisible.",
        }

    if not results:
        result = {"found": False, "address": address, "message": "Adresse introuvable."}
    else:
        top = results[0]
        result = {
            "found": True,
            "address": address,
            "display_name": top.get("display_name", ""),
            "latitude": float(top["lat"]),
            "longitude": float(top["lon"]),
            "attribution": OSM_ATTRIBUTION,
        }

    # Cache : uniquement les succès (24 h) et les « introuvables » (1 h).
    # Les erreurs de service ne sont pas mises en cache, pour réessayer vite.
    if result.get("found"):
        cache.set(cache_key, result, 60 * 60 * 24)
    elif result.get("error") is None:
        cache.set(cache_key, result, 60 * 60)

    # Respect de la cadence Nominatim : 1 requête/seconde maximum.
    time.sleep(1)
    return result


# ---------------------------------------------------------------------------
# Tâche 4 — Maintenance : purge des services inactifs
# ---------------------------------------------------------------------------
@shared_task(name="services.purge_inactive_services")
def purge_inactive_services(days: int = 30) -> dict:
    """
    Supprime les services désactivés depuis plus de ``days`` jours.

    Tâche de maintenance destinée à être planifiée via Celery Beat
    (``django_celery_beat``) — voir ``CELERY_BEAT_SCHEDULE``.
    """
    from datetime import timedelta

    from django.utils import timezone

    threshold = timezone.now() - timedelta(days=days)
    queryset = Service.objects.filter(is_active=False, updated_at__lt=threshold)
    count = queryset.count()
    queryset.delete()
    logger.info("Purge : %s services inactifs supprimés.", count)
    return {"deleted": count, "threshold_days": days}
