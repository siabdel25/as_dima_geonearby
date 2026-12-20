/**
 * Liens vers les applications de cartographie et partage.
 *
 * Les services et favoris reçoivent leurs liens (`links`) déjà construits par
 * l'API. ``mapsLinks`` ne sert que pour un point qui n'existe pas côté serveur
 * (position de l'utilisateur, point choisi sur la carte avant enregistrement) ;
 * il produit exactement les mêmes URL que ``backend/services/links.py``.
 */

function point(lat, lon) {
  return `${Number(lat).toFixed(6)},${Number(lon).toFixed(6)}`
}

/** Liens d'ouverture et d'itinéraire pour un point WGS84. */
export function mapsLinks(lat, lon) {
  const p = point(lat, lon)
  const google = (mode) =>
    `https://www.google.com/maps/dir/?api=1&destination=${p}&travelmode=${mode}`
  return {
    google_maps: `https://www.google.com/maps/search/?api=1&query=${p}`,
    google_directions: google('walking'),
    google_directions_driving: google('driving'),
    google_directions_transit: google('transit'),
    waze: `https://waze.com/ul?ll=${p}&navigate=yes`,
    apple_maps: `https://maps.apple.com/?daddr=${p}&dirflg=w`,
    geo: `geo:${p}?q=${p}`,
  }
}

/** Ouvre une URL dans un nouvel onglet, sans exposer ``window.opener``. */
export function openExternal(url) {
  window.open(url, '_blank', 'noopener,noreferrer')
}

/**
 * Partage un lien : feuille de partage native si disponible, sinon copie.
 *
 * @returns {Promise<'shared'|'copied'|'cancelled'|'failed'>}
 */
export async function shareLink({ title, url }) {
  if (navigator.share) {
    try {
      await navigator.share({ title, url })
      return 'shared'
    } catch (error) {
      if (error?.name === 'AbortError') return 'cancelled'
    }
  }
  try {
    await navigator.clipboard.writeText(url)
    return 'copied'
  } catch {
    return 'failed'
  }
}
