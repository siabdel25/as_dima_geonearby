/**
 * Store Pinia d'authentification.
 *
 * Gère le token DRF (persisté en localStorage) et le profil utilisateur.
 * Le token est injecté automatiquement dans les requêtes par `services/api.js`.
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { authApi, getToken, setToken } from '@/services/api'

export const useAuthStore = defineStore('auth', () => {
  const user = ref(null)
  const token = ref(getToken())
  const isLoading = ref(false)
  const error = ref(null)

  /** Indique si un utilisateur est authentifié. */
  const isAuthenticated = computed(() => Boolean(token.value))

  /** Initiales pour l'avatar de l'interface. */
  const initials = computed(() => {
    if (!user.value) return '?'
    const source = user.value.first_name || user.value.username || '?'
    return source.slice(0, 2).toUpperCase()
  })

  /** Applique un token et le persiste. */
  function applyToken(newToken, newUser = null) {
    token.value = newToken
    setToken(newToken)
    if (newUser) user.value = newUser
  }

  /** Connexion par identifiants. */
  async function login(username, password) {
    isLoading.value = true
    error.value = null
    try {
      const data = await authApi.login(username, password)
      applyToken(data.token, data.user)
      return true
    } catch (err) {
      error.value = err.userMessage || 'Connexion impossible.'
      return false
    } finally {
      isLoading.value = false
    }
  }

  /** Création de compte (renvoie un token immédiatement). */
  async function register(username, password, email = '') {
    isLoading.value = true
    error.value = null
    try {
      const data = await authApi.register(username, password, email)
      applyToken(data.token, data.user)
      return true
    } catch (err) {
      error.value = err.userMessage || 'Inscription impossible.'
      return false
    } finally {
      isLoading.value = false
    }
  }

  /**
   * Vide le cache API du Service Worker (stratégie NetworkFirst).
   *
   * Sans cela, les favoris du compte déconnecté resteraient lisibles hors-ligne
   * par la personne suivante sur le même appareil : le cache est indexé par URL,
   * pas par utilisateur.
   */
  async function purgeApiCache() {
    try {
      if ('caches' in window) await caches.delete('geonearby-api')
    } catch {
      // Le cache est une commodité : on ne bloque jamais la déconnexion.
    }
  }

  /** Déconnexion : révoque le token côté serveur puis purge le client. */
  async function logout() {
    try {
      if (token.value) await authApi.logout()
    } catch {
      // Même si l'appel échoue (hors-ligne), on purge localement.
    } finally {
      applyToken(null, null)
      user.value = null
      await purgeApiCache()
    }
  }

  /** Recharge le profil à partir du token stocké (au démarrage de l'app). */
  async function fetchProfile() {
    if (!token.value) return null
    try {
      user.value = await authApi.me()
      return user.value
    } catch {
      // Token invalide ou expiré : on nettoie silencieusement.
      applyToken(null, null)
      return null
    }
  }

  return {
    user,
    token,
    isLoading,
    error,
    isAuthenticated,
    initials,
    login,
    register,
    logout,
    fetchProfile,
    applyToken,
  }
})
