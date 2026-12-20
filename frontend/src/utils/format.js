/**
 * Formatage des distances, durées et dates (français).
 *
 * Un seul endroit pour que « 350 m », « il y a 2 h » ou « 14:30 » s'écrivent
 * de la même façon dans la liste, les popups et la carte de parking.
 */

const decimal = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1 })
const integer = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const relative = new Intl.RelativeTimeFormat('fr', { numeric: 'auto' })

/** Au-delà de ce seuil (mètres), une durée « à pied » n'a plus de sens. */
const WALKING_LIMIT_M = 3000

/** « 350 m », « 1,4 km », « 12 km » (chaîne vide si la distance est inconnue). */
export function formatDistance(meters) {
  if (meters === null || meters === undefined || Number.isNaN(Number(meters))) return ''
  const value = Number(meters)
  if (value < 1000) return `${Math.round(value)} m`
  const km = value / 1000
  return `${km < 10 ? decimal.format(km) : integer.format(km)} km`
}

/** « 5 min à pied » — vide si inconnu ou trop loin pour marcher. */
export function formatWalk(minutes, meters = null) {
  if (minutes === null || minutes === undefined) return ''
  if (meters !== null && meters > WALKING_LIMIT_M) return ''
  return `${minutes} min à pied`
}

/** « il y a 12 minutes », « hier », ou une date au-delà d'un mois. */
export function formatRelative(iso, now = Date.now()) {
  if (!iso) return ''
  const diffSeconds = Math.round((new Date(iso).getTime() - now) / 1000)
  const abs = Math.abs(diffSeconds)
  if (abs < 60) return 'à l’instant'
  if (abs < 3600) return relative.format(Math.round(diffSeconds / 60), 'minute')
  if (abs < 86400) return relative.format(Math.round(diffSeconds / 3600), 'hour')
  if (abs < 86400 * 30) return relative.format(Math.round(diffSeconds / 86400), 'day')
  return formatDate(iso)
}

/** « 25 nov. 2026 ». */
export function formatDate(iso) {
  if (!iso) return ''
  return new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' }).format(
    new Date(iso),
  )
}

/** « mer. 25 nov., 14:30 ». */
export function formatDateTime(iso) {
  if (!iso) return ''
  return new Intl.DateTimeFormat('fr-FR', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(iso))
}

/** Durée écoulée depuis ``iso`` : « 12 min », « 2 h 05 », « 3 j ». */
export function formatElapsed(iso, now = Date.now()) {
  if (!iso) return ''
  const minutes = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60000))
  if (minutes < 1) return 'moins d’une minute'
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) {
    const rest = minutes % 60
    return rest ? `${hours} h ${String(rest).padStart(2, '0')}` : `${hours} h`
  }
  return `${Math.floor(hours / 24)} j`
}

/**
 * Temps restant avant une échéance (stationnement payé).
 *
 * @returns {{text: string, expired: boolean, urgent: boolean} | null}
 */
export function describeRemaining(iso, now = Date.now()) {
  if (!iso) return null
  const minutes = Math.round((new Date(iso).getTime() - now) / 60000)
  if (minutes <= 0) return { text: 'Stationnement expiré', expired: true, urgent: true }
  const hours = Math.floor(minutes / 60)
  const text = hours ? `${hours} h ${String(minutes % 60).padStart(2, '0')} restantes` : `${minutes} min restantes`
  return { text, expired: false, urgent: minutes <= 15 }
}
