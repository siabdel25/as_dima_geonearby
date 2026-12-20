/**
 * Composable de géolocalisation.
 *
 * Encapsule `navigator.geolocation` avec :
 *   * une API réactive (position, erreur, chargement) ;
 *   * un repli sur une position par défaut si l'utilisateur refuse ;
 *   * un suivi continu optionnel (`watchPosition`).
 */

import { onUnmounted, readonly, ref } from 'vue'

// Position de repli : Paris centre (utilisée si la géolocalisation échoue).
const FALLBACK_POSITION = { lat: 48.8566, lon: 2.3522 }

/** Détermine un message lisible à partir du code d'erreur du navigateur. */
function describeError(error) {
  switch (error?.code) {
    case 1:
      return 'Accès à votre position refusé. Autorisez la géolocalisation ou saisissez une adresse.'
    case 2:
      return 'Position indisponible. Vérifiez votre connexion ou votre GPS.'
    case 3:
      return 'La localisation a expiré. Réessayez.'
    default:
      return 'La géolocalisation n’est pas disponible sur cet appareil.'
  }
}

export function useGeolocation(options = {}) {
  const { enableHighAccuracy = true, timeout = 10000, maximumAge = 60000 } = options

  const position = ref(null) // { lat, lon, accuracy }
  const error = ref(null)
  const isLoading = ref(false)
  const isSupported = ref(typeof navigator !== 'undefined' && 'geolocation' in navigator)

  let watchId = null

  /** Récupère la position courante (promesse). */
  function getCurrentPosition() {
    if (!isSupported.value) {
      error.value = 'La géolocalisation n’est pas supportée par ce navigateur.'
      position.value = { ...FALLBACK_POSITION, accuracy: null, isFallback: true }
      return Promise.resolve(position.value)
    }

    isLoading.value = true
    error.value = null

    return new Promise((resolve) => {
      navigator.geolocation.getCurrentPosition(
        (result) => {
          position.value = {
            lat: result.coords.latitude,
            lon: result.coords.longitude,
            accuracy: result.coords.accuracy,
            isFallback: false,
          }
          isLoading.value = false
          resolve(position.value)
        },
        (geoError) => {
          error.value = describeError(geoError)
          // Repli : l'application reste utilisable même sans autorisation.
          position.value = { ...FALLBACK_POSITION, accuracy: null, isFallback: true }
          isLoading.value = false
          resolve(position.value)
        },
        { enableHighAccuracy, timeout, maximumAge },
      )
    })
  }

  /** Suit la position en continu (utile pour la navigation). */
  function watchPosition() {
    if (!isSupported.value || watchId !== null) return

    watchId = navigator.geolocation.watchPosition(
      (result) => {
        position.value = {
          lat: result.coords.latitude,
          lon: result.coords.longitude,
          accuracy: result.coords.accuracy,
          isFallback: false,
        }
      },
      (geoError) => {
        error.value = describeError(geoError)
      },
      { enableHighAccuracy, timeout, maximumAge },
    )
  }

  /** Arrête le suivi continu. */
  function stopWatching() {
    if (watchId !== null && isSupported.value) {
      navigator.geolocation.clearWatch(watchId)
      watchId = null
    }
  }

  /** Fixe manuellement la position (saisie d'adresse, clic sur la carte). */
  function setPosition(lat, lon, extra = {}) {
    position.value = { lat, lon, accuracy: null, isFallback: false, ...extra }
    error.value = null
  }

  // Nettoyage automatique : évite une fuite si le composant est démonté.
  onUnmounted(stopWatching)

  return {
    position: readonly(position),
    error: readonly(error),
    isLoading: readonly(isLoading),
    isSupported: readonly(isSupported),
    getCurrentPosition,
    watchPosition,
    stopWatching,
    setPosition,
    FALLBACK_POSITION,
  }
}

export { FALLBACK_POSITION }
