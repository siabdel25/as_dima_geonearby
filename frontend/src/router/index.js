/**
 * Routeur de l'application GeoNearby.
 *
 * Deux routes principales :
 *   * `/`          — carte + services de proximité (page centrale) ;
 *   * `/favorites` — gestion des favoris personnels (authentification requise).
 *
 * Les composants sont chargés en lazy-loading pour alléger le bundle initial.
 */

import { createRouter, createWebHistory } from 'vue-router'

import { getToken } from '@/services/api'

const routes = [
  {
    path: '/',
    name: 'home',
    component: () => import('@/views/HomeView.vue'),
    meta: { title: 'Carte des services' },
  },
  {
    path: '/favorites',
    name: 'favorites',
    component: () => import('@/views/FavoritesView.vue'),
    meta: { title: 'Mes lieux', requiresAuth: true },
  },
  {
    // Même vue que « Mes lieux », onglet des lieux archivés (anciens parkings…).
    path: '/history',
    name: 'history',
    component: () => import('@/views/FavoritesView.vue'),
    meta: { title: 'Historique', requiresAuth: true },
  },
  {
    // Toute route inconnue revient à la carte (cohérent avec le navigateFallback PWA).
    path: '/:pathMatch(.*)*',
    redirect: { name: 'home' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

/** Garde de navigation : protège les routes marquées `requiresAuth`. */
router.beforeEach((to) => {
  if (to.meta.requiresAuth && !getToken()) {
    // Redirige vers la carte en mémorisant l'intention de destination.
    return { name: 'home', query: { redirect: to.fullPath, auth: 'required' } }
  }
  return true
})

/** Met à jour le titre du document à chaque navigation. */
router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} — GeoNearby` : 'GeoNearby'
})

export default router
