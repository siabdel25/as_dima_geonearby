/**
 * Store Pinia des lieux personnels : favoris, étiquettes, parking, historique.
 *
 * Toutes les opérations supposent un utilisateur authentifié : le store ne
 * stocke que les données de l'utilisateur courant, l'isolation définitive étant
 * garantie côté serveur (`FavoriteQuerySet.for_user`).
 *
 * Vocabulaire :
 *   * un favori *archivé* sort de la liste courante et rejoint l'historique
 *     (« traces ») ; il n'est supprimé que sur demande explicite ;
 *   * il n'existe qu'un seul parking actif : en enregistrer un nouveau archive
 *     le précédent (le serveur applique la règle, le store la reflète).
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { favoritesApi, tagsApi } from '@/services/api'

/** Normalise une réponse paginée ou non en tableau. */
const toList = (data) => data?.results ?? data ?? []

export const useFavoritesStore = defineStore('favorites', () => {
  const favorites = ref([]) // lieux courants (non archivés), parking inclus
  const tags = ref([]) // étiquettes de l'utilisateur, avec favorite_count
  const parking = ref(null) // parking actif ou null
  const history = ref([]) // lieux archivés, du plus récent au plus ancien
  const isLoading = ref(false)
  const historyLoading = ref(false)
  const error = ref(null)
  const pendingCoordinates = ref(null) // Point choisi sur la carte, en attente de validation

  /** Nombre de favoris courants. */
  const count = computed(() => favorites.value.length)

  /** Étiquettes réellement utilisées (celles qui servent de filtre). */
  const usedTags = computed(() => tags.value.filter((tag) => tag.favorite_count > 0))

  // --- Chargements ----------------------------------------------------------

  /** Charge les favoris courants ; `reference` ({lat, lon}) annote les distances. */
  async function fetchFavorites(reference = null) {
    isLoading.value = true
    error.value = null
    try {
      const params = { page_size: 200 }
      if (reference) Object.assign(params, { lat: reference.lat, lon: reference.lon })
      favorites.value = toList(await favoritesApi.list(params))
      return favorites.value
    } catch (err) {
      error.value = err.userMessage || 'Impossible de charger vos lieux.'
      favorites.value = []
      return []
    } finally {
      isLoading.value = false
    }
  }

  /** Charge les étiquettes (utile après une création à la volée). */
  async function fetchTags() {
    try {
      tags.value = toList(await tagsApi.list())
    } catch {
      // Les étiquettes enrichissent l'écran : leur absence ne le bloque pas.
    }
    return tags.value
  }

  /** Charge le parking actif (null s'il n'y en a pas). */
  async function fetchParking(reference = null) {
    try {
      const params = reference ? { lat: reference.lat, lon: reference.lon } : {}
      parking.value = await favoritesApi.parking(params)
    } catch (err) {
      error.value = err.userMessage || 'Impossible de retrouver votre voiture.'
    }
    return parking.value
  }

  /** Charge l'historique (lieux archivés). */
  async function fetchHistory(reference = null, filters = {}) {
    historyLoading.value = true
    try {
      const params = { page_size: 200, ...filters }
      if (reference) Object.assign(params, { lat: reference.lat, lon: reference.lon })
      history.value = toList(await favoritesApi.history(params))
    } catch (err) {
      error.value = err.userMessage || 'Impossible de charger l’historique.'
      history.value = []
    } finally {
      historyLoading.value = false
    }
    return history.value
  }

  /** Charge d'un coup tout ce qu'affiche l'application une fois connecté. */
  function loadAll(reference = null) {
    return Promise.all([fetchFavorites(reference), fetchTags(), fetchParking(reference)])
  }

  // --- Écritures ------------------------------------------------------------

  /**
   * Reflète localement un nouveau parking actif.
   *
   * L'ancien parking est archivé par le serveur : on le déplace dans l'historique
   * pour que l'écran soit juste sans attendre un rechargement.
   */
  function applyNewParking(next) {
    const previous = parking.value
    if (previous && previous.id !== next.id) {
      favorites.value = favorites.value.filter((item) => item.id !== previous.id)
      history.value = [
        { ...previous, archived_at: new Date().toISOString(), is_active: false },
        ...history.value,
      ]
    }
    parking.value = next
    favorites.value = [next, ...favorites.value.filter((item) => item.id !== next.id)]
  }

  /**
   * Crée un lieu.
   * @param {Object} payload {label, latitude, longitude, kind?, notes?, tag_names?, ...}
   */
  async function createFavorite(payload) {
    error.value = null
    try {
      const created = await favoritesApi.create(payload)
      if (created.kind === 'parking') {
        applyNewParking(created)
      } else {
        favorites.value = [created, ...favorites.value]
      }
      pendingCoordinates.value = null
      if (payload.tag_names?.length) await fetchTags()
      return created
    } catch (err) {
      error.value = err.userMessage || 'Impossible d’enregistrer ce lieu.'
      throw err
    }
  }

  /** « Je me gare ici » : enregistre le parking à la position donnée. */
  async function park(payload) {
    error.value = null
    try {
      const created = await favoritesApi.park(payload)
      applyNewParking(created)
      if (payload.tag_names?.length) await fetchTags()
      return created
    } catch (err) {
      error.value = err.userMessage || 'Impossible d’enregistrer votre parking.'
      throw err
    }
  }

  /** Met à jour un lieu existant. */
  async function updateFavorite(id, payload) {
    error.value = null
    try {
      const updated = await favoritesApi.update(id, payload)
      if (payload.kind === 'parking') {
        // Le serveur a pu archiver l'ancien parking : on resynchronise.
        await Promise.all([fetchFavorites(), fetchParking()])
      } else {
        const index = favorites.value.findIndex((item) => item.id === id)
        if (index !== -1) favorites.value[index] = updated
        if (parking.value?.id === id) parking.value = updated
      }
      if (payload.tag_names) await fetchTags()
      return updated
    } catch (err) {
      error.value = err.userMessage || 'Impossible de modifier ce lieu.'
      throw err
    }
  }

  /** Range un lieu dans l'historique. */
  async function archiveFavorite(id) {
    error.value = null
    try {
      const archived = await favoritesApi.archive(id)
      favorites.value = favorites.value.filter((item) => item.id !== id)
      if (parking.value?.id === id) parking.value = null
      history.value = [archived, ...history.value.filter((item) => item.id !== id)]
      return archived
    } catch (err) {
      error.value = err.userMessage || 'Impossible de ranger ce lieu.'
      throw err
    }
  }

  /** Sort un lieu de l'historique. */
  async function restoreFavorite(id) {
    error.value = null
    try {
      const restored = await favoritesApi.restore(id)
      history.value = history.value.filter((item) => item.id !== id)
      if (restored.kind === 'parking') {
        applyNewParking(restored)
      } else {
        favorites.value = [restored, ...favorites.value]
      }
      return restored
    } catch (err) {
      error.value = err.userMessage || 'Impossible de restaurer ce lieu.'
      throw err
    }
  }

  /** Supprime définitivement un lieu (courant ou archivé). */
  async function deleteFavorite(id) {
    error.value = null
    try {
      await favoritesApi.remove(id)
      favorites.value = favorites.value.filter((item) => item.id !== id)
      history.value = history.value.filter((item) => item.id !== id)
      if (parking.value?.id === id) parking.value = null
      await fetchTags()
      return true
    } catch (err) {
      error.value = err.userMessage || 'Impossible de supprimer ce lieu.'
      return false
    }
  }

  /** Mémorise un point cliqué sur la carte, en attente de libellé. */
  function setPendingCoordinates(lat, lon) {
    pendingCoordinates.value = { lat, lon }
  }

  /** Abandonne le point en attente. */
  function clearPendingCoordinates() {
    pendingCoordinates.value = null
  }

  /** Vide l'état local (appelé à la déconnexion). */
  function reset() {
    favorites.value = []
    tags.value = []
    parking.value = null
    history.value = []
    pendingCoordinates.value = null
    error.value = null
  }

  return {
    favorites,
    tags,
    parking,
    history,
    isLoading,
    historyLoading,
    error,
    pendingCoordinates,
    count,
    usedTags,
    fetchFavorites,
    fetchTags,
    fetchParking,
    fetchHistory,
    loadAll,
    createFavorite,
    park,
    updateFavorite,
    archiveFavorite,
    restoreFavorite,
    deleteFavorite,
    setPendingCoordinates,
    clearPendingCoordinates,
    reset,
  }
})
