/**
 * Calculs géographiques côté client.
 *
 * Servent uniquement à garder une distance « vivante » (retour à la voiture
 * quand l'utilisateur marche) sans rappeler l'API à chaque déplacement. Les
 * distances de recherche, elles, restent calculées par PostGIS.
 */

const EARTH_RADIUS_M = 6371008.8
const toRad = (deg) => (deg * Math.PI) / 180
const toDeg = (rad) => (rad * 180) / Math.PI

/** Distance orthodromique en mètres entre deux points WGS84. */
export function haversine(lat1, lon1, lat2, lon2) {
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const a =
    Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(a)))
}

/** Cap initial (0–360°, 0 = nord) pour aller du point 1 au point 2. */
export function bearing(lat1, lon1, lat2, lon2) {
  const dLon = toRad(lon2 - lon1)
  const y = Math.sin(dLon) * Math.cos(toRad(lat2))
  const x =
    Math.cos(toRad(lat1)) * Math.sin(toRad(lat2)) -
    Math.sin(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.cos(dLon)
  return (toDeg(Math.atan2(y, x)) + 360) % 360
}

const CARDINALS = ['au nord', 'au nord-est', 'à l’est', 'au sud-est', 'au sud', 'au sud-ouest', 'à l’ouest', 'au nord-ouest']

/** Direction en toutes lettres : « au nord-est ». */
export function cardinal(degrees) {
  return CARDINALS[Math.round(degrees / 45) % 8]
}
