/**
 * Store Pinia de la carte — état central de GeoNearby.
 *
 * Concentre, comme exigé par les règles d'architecture :
 *   * la position de l'utilisateur (GPS, adresse saisie ou clic sur la carte) ;
 *   * les catégories, leurs compteurs dans le rayon (`facets`) et les filtres ;
 *   * les services retournés par l'API et le « plus proche par catégorie » ;
 *   * l'état des requêtes en cours.
 *
 * Aucun composant ne doit appeler l'API de proximité directement : tout passe
 * par `fetchNearbyServices` / `refresh`, ce qui évite les appels dupliqués.
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { categoriesApi, geocodingApi, servicesApi } from '@/services/api'

// Paliers de rayon proposés dans l'interface (l'API accepte 100 m à 50 km).
export const RADIUS_OPTIONS = [
  { value: 500, label: '500 m' },
  { value: 1000, label: '1 km' },
  { value: 2000, label: '2 km' },
  { value: 5000, label: '5 km' },
  { value: 10000, label: '10 km' },
  { value: 25000, label: '25 km' },
  { value: 50000, label: '50 km' },
]

/** Centre de repli (Paris) tant qu'aucune position n'est connue. */
export const DEFAULT_CENTER = { lat: 48.8566, lon: 2.3522 }

function isCancel(err) {
  return err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED'
}

export const useMapStore = defineStore('map', () => {
  // --- État -----------------------------------------------------------------
  const userPosition = ref(null) // {lat, lon, accuracy, isFallback, label?, source?}
  const services = ref([]) // Services annotés de leur distance
  const categories = ref([]) // Référentiel des catégories
  const facets = ref([]) // Compteurs par catégorie dans le rayon
  const nearest = ref([]) // Le plus proche de chaque catégorie
  const selectedCategorySlugs = ref([]) // Filtres actifs
  const radius = ref(5000) // Rayon courant en mètres
  const searchQuery = ref('') // Texte cherché côté serveur (nom, adresse, ville)
  const selectedServiceId = ref(null) // Service mis en évidence sur la carte
  const isLoading = ref(false)
  const error = ref(null)
  const lastUpdated = ref(null)

  // Annulation de la requête précédente (évite les réponses dans le désordre).
  let abortController = null

  // --- Getters --------------------------------------------------------------
  /**
   * Services filtrés par catégorie côté client.
   *
   * Le filtre est aussi envoyé au serveur (`category`), mais on le rejoue ici
   * pour que la liste réagisse instantanément, même hors-ligne.
   */
  const filteredServices = computed(() => {
    if (selectedCategorySlugs.value.length === 0) return services.value
    const allowed = new Set(selectedCategorySlugs.value)
    return services.value.filter((service) => allowed.has(service.category?.slug))
  })

  /** Service sélectionné, cherché dans la liste puis dans « le plus proche ». */
  const selectedService = computed(
    () =>
      [...services.value, ...nearest.value].find((service) => service.id === selectedServiceId.value) ??
      null,
  )

  /** Compteur d'une catégorie dans le rayon courant (0 si absente). */
  const countFor = computed(() => {
    const map = new Map(facets.value.map((facet) => [facet.slug, facet.count]))
    return (slug) => map.get(slug) ?? 0
  })

  // --- Actions --------------------------------------------------------------

  /** Fixe la position de référence (GPS, adresse, clic sur la carte). */
  function setUserPosition(lat, lon, extra = {}) {
    userPosition.value = { lat, lon, ...extra }
  }

  /** Charge le référentiel des catégories (une seule fois). */
  async function fetchCategories(force = false) {
    if (categories.value.length > 0 && !force) return categories.value

    try {
      const data = await categoriesApi.list()
      // L'endpoint n'est pas paginé : la réponse est directement un tableau.
      categories.value = Array.isArray(data) ? data : (data.results ?? [])
      return categories.value
    } catch (err) {
      error.value = err.userMessage || 'Impossible de charger les catégories.'
      return []
    }
  }

  /** Paramètres spatiaux communs aux trois endpoints de proximité. */
  function spatialParams(signal) {
    return {
      lat: userPosition.value.lat,
      lon: userPosition.value.lon,
      radius: radius.value,
      signal,
    }
  }

  /** Une panne de `facets` ou `nearest` ne doit pas masquer la liste principale. */
  function soft(promise) {
    return promise.catch((err) => {
      if (isCancel(err)) throw err
      return null
    })
  }

  /**
   * Récupère les services du rayon et leurs compteurs par catégorie.
   *
   * @param {Object} [opts]
   * @param {boolean} [opts.withNearest] Recalcule aussi « le plus proche par
   *   catégorie » (inutile quand seul un filtre change).
   * @param {boolean} [opts.silent] Ne pas afficher l'indicateur de chargement.
   */
  async function fetchNearbyServices({ withNearest = false, silent = false } = {}) {
    if (!userPosition.value) {
      error.value = 'Position inconnue : impossible de rechercher les services.'
      return []
    }

    // Annule la requête précédente si l'utilisateur bouge ou tape rapidement.
    if (abortController) abortController.abort()
    abortController = new AbortController()
    const { signal } = abortController

    if (!silent) isLoading.value = true
    error.value = null
    const query = searchQuery.value.trim()

    try {
      const [list, facetData, nearestData] = await Promise.all([
        servicesApi.nearby({
          ...spatialParams(signal),
          // Filtres serveur : réduisent le volume transféré.
          category: selectedCategorySlugs.value.join(','),
          q: query,
        }),
        soft(servicesApi.facets({ ...spatialParams(signal), q: query })),
        withNearest ? soft(servicesApi.nearest(spatialParams(signal))) : Promise.resolve(null),
      ])

      services.value = list.results ?? list
      if (facetData) facets.value = facetData.results
      if (nearestData) nearest.value = nearestData
      lastUpdated.value = new Date()
      return services.value
    } catch (err) {
      // Une annulation volontaire n'est pas une erreur à afficher.
      if (isCancel(err)) return services.value

      error.value = err.userMessage || 'Impossible de charger les services à proximité.'
      services.value = []
      return []
    } finally {
      if (abortController?.signal === signal) isLoading.value = false
    }
  }

  /** Recharge tout : liste, compteurs et « le plus proche » (position ou rayon changés). */
  function refresh(opts = {}) {
    return fetchNearbyServices({ withNearest: true, ...opts })
  }

  /**
   * Centre la recherche sur une adresse saisie (géocodage par le backend).
   *
   * Lève l'erreur de l'API (adresse introuvable, service indisponible) : c'est
   * à l'appelant d'afficher le message et de proposer la saisie sur la carte.
   */
  async function searchAddress(query) {
    const result = await geocodingApi.search(query)
    setUserPosition(result.latitude, result.longitude, {
      accuracy: null,
      isFallback: false,
      source: 'address',
      label: result.display_name,
    })
    await refresh()
    return result
  }

  /** Met un service en évidence (liste <-> carte). */
  function selectService(id) {
    selectedServiceId.value = id ?? null
  }

  /** Bascule une catégorie dans les filtres actifs. */
  function toggleCategory(slug) {
    const index = selectedCategorySlugs.value.indexOf(slug)
    if (index === -1) {
      selectedCategorySlugs.value.push(slug)
    } else {
      selectedCategorySlugs.value.splice(index, 1)
    }
  }

  /** Réinitialise les filtres. */
  function clearFilters() {
    selectedCategorySlugs.value = []
    searchQuery.value = ''
  }

  /** Change le rayon de recherche (100 m minimum imposé par l'API). */
  function setRadius(value) {
    const numeric = Number(value)
    if (Number.isFinite(numeric) && numeric >= 100) {
      radius.value = numeric
    }
  }

  return {
    // état
    userPosition,
    services,
    categories,
    facets,
    nearest,
    selectedCategorySlugs,
    radius,
    searchQuery,
    selectedServiceId,
    isLoading,
    error,
    lastUpdated,
    // getters
    filteredServices,
    selectedService,
    countFor,
    // actions
    setUserPosition,
    fetchCategories,
    fetchNearbyServices,
    refresh,
    searchAddress,
    selectService,
    toggleCategory,
    clearFilters,
    setRadius,
  }
})
