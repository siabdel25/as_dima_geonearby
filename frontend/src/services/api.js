/**
 * Client HTTP de GeoNearby.
 *
 * Unique point d'entrée vers l'API DRF : centralise l'URL de base (variable
 * d'environnement), l'injection du token, la gestion des erreurs et
 * l'annulation des requêtes de proximité obsolètes.
 */

import axios from 'axios'

// L'URL de l'API vient exclusivement de l'environnement (jamais en dur).
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api'

const http = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: { 'Content-Type': 'application/json' },
})

// Clé de stockage du token dans le navigateur.
const TOKEN_STORAGE_KEY = 'geonearby.token'

/** Lit le token d'authentification stocké localement. */
export function getToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY)
}

/** Enregistre (ou efface) le token d'authentification. */
export function setToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
  }
}

// --- Intercepteur de requête : injecte le token ---------------------------
http.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Token ${token}`
  }
  return config
})

// --- Intercepteur de réponse : normalise les erreurs ----------------------
http.interceptors.response.use(
  (response) => response,
  (error) => {
    // Token expiré ou invalide : on purge le stockage pour éviter une boucle.
    if (error.response?.status === 401) {
      setToken(null)
    }
    // Message exploitable directement par l'interface.
    const data = error.response?.data
    let message = error.message

    if (data) {
      if (typeof data === 'string') {
        message = data
      } else if (data.detail) {
        message = data.detail
      } else if (typeof data === 'object') {
        // Concatène les erreurs par champ renvoyées par DRF.
        message = Object.entries(data)
          .map(([field, errors]) => {
            const text = Array.isArray(errors) ? errors.join(', ') : errors
            return field === 'non_field_errors' ? text : `${field} : ${text}`
          })
          .join(' — ')
      }
    }

    error.userMessage = message
    return Promise.reject(error)
  },
)

// ---------------------------------------------------------------------------
// API Cartographie / Catégories
// ---------------------------------------------------------------------------
export const categoriesApi = {
  /** Liste le référentiel des catégories actives. */
  list: () => http.get('/categories/').then((r) => r.data),
}

// ---------------------------------------------------------------------------
// API Services (géospatial)
// ---------------------------------------------------------------------------
export const servicesApi = {
  /**
   * Recherche les services proches d'un point.
   *
   * @param {Object} params
   * @param {number} params.lat      Latitude WGS84.
   * @param {number} params.lon      Longitude WGS84.
   * @param {number} [params.radius] Rayon en mètres (borné par le serveur).
   * @param {string} [params.category] Slugs séparés par des virgules.
   * @param {number} [params.limit]  Nombre max de résultats.
   * @param {AbortSignal} [signal]   Permet d'annuler une requête obsolète.
   */
  nearby: ({ lat, lon, radius, category, limit, q, signal } = {}) =>
    http
      .get('/services/', {
        params: {
          lat,
          lon,
          radius,
          // Une chaîne vide est ignorée par l'API (pas de filtre).
          category: category || undefined,
          limit,
          q: q || undefined,
        },
        signal,
      })
      .then((r) => r.data),

  /** Compteurs par catégorie dans le rayon (alimentent les filtres). */
  facets: ({ lat, lon, radius, q, signal } = {}) =>
    http
      .get('/services/facets/', { params: { lat, lon, radius, q: q || undefined }, signal })
      .then((r) => r.data),

  /** Le service le plus proche de chaque catégorie. */
  nearest: ({ lat, lon, radius, perCategory = 1, signal } = {}) =>
    http
      .get('/services/nearest/', {
        params: { lat, lon, radius, per_category: perCategory },
        signal,
      })
      .then((r) => r.data),

  /** Récupère un service par son identifiant. */
  detail: (id) => http.get(`/services/${id}/`).then((r) => r.data),

  /** Statistiques globales (volumétrie par catégorie). */
  stats: () => http.get('/services/stats/').then((r) => r.data),
}

// ---------------------------------------------------------------------------
// API Favoris (authentifiée)
// ---------------------------------------------------------------------------
export const favoritesApi = {
  /** Liste les favoris de l'utilisateur connecté. */
  list: (params = {}) => http.get('/favorites/', { params }).then((r) => r.data),

  /** Nombre de favoris actifs (badge de l'interface). */
  count: () => http.get('/favorites/count/').then((r) => r.data),

  /**
   * Crée un favori.
   * @param {Object} payload {label, latitude, longitude, notes?, category_id?}
   */
  create: (payload) => http.post('/favorites/', payload).then((r) => r.data),

  /** Met à jour partiellement un favori. */
  update: (id, payload) => http.patch(`/favorites/${id}/`, payload).then((r) => r.data),

  /** Supprime définitivement un favori (l'archivage garde la trace). */
  remove: (id) => http.delete(`/favorites/${id}/`).then((r) => r.data),

  /**
   * « Je me gare ici » : enregistre le parking et archive le précédent.
   * @param {Object} payload {latitude, longitude, accuracy_m?, notes?, expires_at?}
   */
  park: (payload) => http.post('/favorites/park/', payload).then((r) => r.data),

  /** Parking actif, ou `null` (l'API répond 204 quand il n'y en a pas). */
  parking: (params = {}) =>
    http.get('/favorites/parking/', { params }).then((r) => (r.status === 204 ? null : r.data)),

  /** Historique : favoris archivés, du plus récent au plus ancien. */
  history: (params = {}) => http.get('/favorites/history/', { params }).then((r) => r.data),

  /** Range un favori dans l'historique. */
  archive: (id) => http.post(`/favorites/${id}/archive/`).then((r) => r.data),

  /** Sort un favori de l'historique. */
  restore: (id) => http.post(`/favorites/${id}/restore/`).then((r) => r.data),
}

// ---------------------------------------------------------------------------
// API Étiquettes personnelles (authentifiée)
// ---------------------------------------------------------------------------
export const tagsApi = {
  list: () => http.get('/tags/').then((r) => r.data),
  update: (id, payload) => http.patch(`/tags/${id}/`, payload).then((r) => r.data),
  remove: (id) => http.delete(`/tags/${id}/`).then((r) => r.data),
}

// ---------------------------------------------------------------------------
// API Authentification
// ---------------------------------------------------------------------------
export const authApi = {
  /** Échange identifiants contre token. */
  login: (username, password) =>
    http.post('/auth/login/', { username, password }).then((r) => r.data),

  /** Crée un compte et renvoie directement un token. */
  register: (username, password, email = '') =>
    http.post('/auth/register/', { username, password, email }).then((r) => r.data),

  /** Invalide le token courant. */
  logout: () => http.post('/auth/logout/').then((r) => r.data),

  /** Profil de l'utilisateur connecté. */
  me: () => http.get('/auth/me/').then((r) => r.data),
}

// ---------------------------------------------------------------------------
// API Géocodage (via le backend, pour respecter la politique Nominatim)
// ---------------------------------------------------------------------------
export const geocodingApi = {
  /** Convertit une adresse en coordonnées (endpoint exposé par le backend). */
  search: (query) =>
    http.get('/geocode/', { params: { q: query } }).then((r) => r.data),
}

export default http
