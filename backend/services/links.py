"""
Construction des liens d'ouverture dans les applications de cartographie.

Un seul endroit produit ces URL : les serializers les exposent dans le champ
``links`` de chaque service et favori, ce qui permet au frontend (ou à tout
autre client) de proposer « Ouvrir dans Google Maps » ou « Itinéraire » sans
reconstruire d'URL.

Les liens utilisent les schémas documentés publiquement :
  * Google Maps URLs : https://developers.google.com/maps/documentation/urls
  * Waze deep links  : https://developers.google.com/waze/deeplinks
  * Apple Plans      : paramètres ``daddr`` / ``dirflg``

Sans paramètre ``origin``, Google Maps part de la position courante de
l'appareil : l'itinéraire est donc toujours « d'ici jusqu'au lieu ».
"""

from urllib.parse import urlencode


def _coords(latitude: float, longitude: float) -> str:
    """Formate ``lat,lon`` avec 6 décimales (~11 cm), suffisant pour un lien."""
    return f"{latitude:.6f},{longitude:.6f}"


def map_links(latitude: float, longitude: float) -> dict[str, str]:
    """
    Retourne les liens d'ouverture et d'itinéraire pour un point WGS84.

    Les clés sont stables (contrat d'API) :
      * ``google_maps``               — fiche du lieu sur Google Maps ;
      * ``google_directions``         — itinéraire à pied ;
      * ``google_directions_driving`` — itinéraire en voiture ;
      * ``google_directions_transit`` — itinéraire en transports en commun ;
      * ``waze``                      — navigation Waze ;
      * ``apple_maps``                — itinéraire Apple Plans (à pied) ;
      * ``geo``                       — URI ``geo:`` ouvrant l'app de carte par défaut (Android).
    """
    point = _coords(latitude, longitude)

    def google_dir(mode: str) -> str:
        query = urlencode({"api": 1, "destination": point, "travelmode": mode}, safe=",")
        return f"https://www.google.com/maps/dir/?{query}"

    return {
        "google_maps": "https://www.google.com/maps/search/?"
        + urlencode({"api": 1, "query": point}, safe=","),
        "google_directions": google_dir("walking"),
        "google_directions_driving": google_dir("driving"),
        "google_directions_transit": google_dir("transit"),
        "waze": "https://waze.com/ul?" + urlencode({"ll": point, "navigate": "yes"}, safe=","),
        "apple_maps": "https://maps.apple.com/?" + urlencode({"daddr": point, "dirflg": "w"}, safe=","),
        "geo": f"geo:{point}?q={point}",
    }


# Vitesse de marche moyenne : 80 m/min (~4,8 km/h).
WALKING_METERS_PER_MINUTE = 80


def walking_minutes(distance_m: float | None) -> int | None:
    """Durée de marche estimée en minutes (au moins 1), ``None`` si inconnue."""
    if distance_m is None:
        return None
    return max(1, round(distance_m / WALKING_METERS_PER_MINUTE))
