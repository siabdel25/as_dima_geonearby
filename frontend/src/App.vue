<script setup>
/**
 * App — coquille de l'application.
 *
 * Desktop : barre supérieure (marque, onglets, compte).
 * Mobile  : barre d'onglets en bas, à portée du pouce, comme une appli native.
 * Le JS de Bootstrap n'est pas chargé : aucun composant ne dépend de `data-bs-*`.
 */

import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'

import AuthModal from '@/components/AuthModal.vue'
import ToastHost from '@/components/ToastHost.vue'
import { useAuthStore } from '@/stores/authStore'
import { useFavoritesStore } from '@/stores/favoritesStore'

const authStore = useAuthStore()
const favoritesStore = useFavoritesStore()
const route = useRoute()

const showAuthModal = ref(false)
const isOffline = ref(!navigator.onLine)
const accountOpen = ref(false)

const tabs = [
  { name: 'home', label: 'Explorer', icon: 'compass' },
  { name: 'favorites', label: 'Mes lieux', icon: 'bookmark-star', badge: true },
  { name: 'history', label: 'Historique', icon: 'clock-history' },
]

/** « Mes lieux » et « Historique » restent actifs sur leurs sous-pages. */
const activeName = computed(() => route.name)

function updateOnlineStatus() {
  isOffline.value = !navigator.onLine
}

onMounted(async () => {
  window.addEventListener('online', updateOnlineStatus)
  window.addEventListener('offline', updateOnlineStatus)

  // Restaure la session à partir du token stocké.
  await authStore.fetchProfile()
  if (authStore.isAuthenticated) favoritesStore.loadAll()

  // Ouvre la modale si la garde de navigation l'a demandé.
  if (route.query.auth === 'required') showAuthModal.value = true
})

// Un lien « ?auth=required » peut arriver à tout moment (garde de navigation).
watch(
  () => route.query.auth,
  (value) => {
    if (value === 'required') showAuthModal.value = true
  },
)

function onAuthenticated() {
  favoritesStore.loadAll()
}

async function handleLogout() {
  accountOpen.value = false
  await authStore.logout()
  favoritesStore.reset()
}
</script>

<template>
  <div class="shell">
    <a class="visually-hidden-focusable skip" href="#main">Aller au contenu</a>

    <div v-if="isOffline" class="shell__offline" role="status">
      <i class="bi bi-wifi-off" aria-hidden="true"></i>
      Hors-ligne : vos lieux et la dernière recherche restent consultables.
    </div>

    <!-- Barre supérieure (desktop) et marque (mobile) -->
    <header class="topbar">
      <RouterLink class="brand" :to="{ name: 'home' }" aria-label="GeoNearby, retour à l’exploration">
        <span class="brand__mark" aria-hidden="true"><i class="bi bi-geo-alt-fill"></i></span>
        <span class="brand__name gn-display">GeoNearby</span>
      </RouterLink>

      <nav class="topbar__tabs" aria-label="Navigation principale">
        <RouterLink
          v-for="tab in tabs"
          :key="tab.name"
          :to="{ name: tab.name }"
          class="topbar__tab"
          :class="{ 'topbar__tab--on': activeName === tab.name }"
        >
          <i class="bi" :class="`bi-${tab.icon}`" aria-hidden="true"></i>
          {{ tab.label }}
          <span v-if="tab.badge && favoritesStore.count > 0" class="topbar__badge gn-num">{{ favoritesStore.count }}</span>
        </RouterLink>
      </nav>

      <div class="account">
        <template v-if="authStore.isAuthenticated">
          <button
            type="button"
            class="account__button"
            :aria-expanded="accountOpen"
            aria-haspopup="menu"
            @click="accountOpen = !accountOpen"
          >
            <span class="account__avatar gn-display" aria-hidden="true">{{ authStore.initials }}</span>
            <span class="account__name d-none d-sm-inline">{{ authStore.user?.username || 'Mon compte' }}</span>
          </button>
          <div v-if="accountOpen" class="account__menu" role="menu">
            <button type="button" role="menuitem" @click="handleLogout">
              <i class="bi bi-box-arrow-right" aria-hidden="true"></i> Se déconnecter
            </button>
          </div>
        </template>
        <button v-else type="button" class="btn btn-sm btn-primary" @click="showAuthModal = true">
          <i class="bi bi-person" aria-hidden="true"></i> Se connecter
        </button>
      </div>
    </header>

    <main id="main" class="shell__main">
      <RouterView v-slot="{ Component }">
        <component :is="Component" @request-login="showAuthModal = true" />
      </RouterView>
    </main>

    <!-- Barre d'onglets (mobile) -->
    <nav class="tabbar" aria-label="Navigation principale">
      <RouterLink
        v-for="tab in tabs"
        :key="tab.name"
        :to="{ name: tab.name }"
        class="tabbar__tab"
        :class="{ 'tabbar__tab--on': activeName === tab.name }"
      >
        <i class="bi" :class="`bi-${tab.icon}${activeName === tab.name ? '-fill' : ''}`" aria-hidden="true"></i>
        <span>{{ tab.label }}</span>
      </RouterLink>
    </nav>

    <AuthModal v-model="showAuthModal" @authenticated="onAuthenticated" />
    <ToastHost />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  flex-direction: column;
  height: 100dvh;
}

.skip {
  position: absolute;
  z-index: 4000;
  left: 0.5rem;
  top: 0.5rem;
  padding: 0.5rem 0.75rem;
  border-radius: var(--gn-r-sm);
  background: var(--gn-ink);
  color: #fff;
}

.shell__offline {
  padding: 0.35rem 1rem;
  background: var(--gn-signal);
  color: var(--gn-ink);
  font-size: 0.875rem;
  font-weight: 600;
  text-align: center;
}

.shell__main {
  position: relative;
  flex: 1;
  min-height: 0;
}

/* --- Barre supérieure ---------------------------------------------------- */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  height: var(--gn-topbar-h);
  padding: 0 1rem;
  background: var(--gn-ink);
  color: #fff;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 0.55rem;
  color: #fff;
  text-decoration: none;
}

.brand__mark {
  display: grid;
  place-items: center;
  width: 2rem;
  height: 2rem;
  border-radius: 0.55rem;
  background: var(--gn-signal);
  color: var(--gn-ink);
}

.brand__name {
  font-size: 1.2rem;
  font-weight: 750;
}

.topbar__tabs {
  display: none;
  gap: 0.25rem;
  margin-right: auto;
  margin-left: 1.5rem;
}

.topbar__tab {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  padding: 0.45rem 0.85rem;
  border-radius: 999px;
  color: rgba(255, 255, 255, 0.78);
  font-family: var(--gn-font-display);
  font-weight: 600;
  text-decoration: none;
}

.topbar__tab:hover {
  color: #fff;
  background: rgba(255, 255, 255, 0.08);
}

.topbar__tab--on {
  color: var(--gn-ink);
  background: #fff;
}

.topbar__badge {
  padding: 0 0.4rem;
  border-radius: 999px;
  background: var(--gn-signal);
  color: var(--gn-ink);
  font-size: 0.75rem;
}

/* --- Compte ---------------------------------------------------------------- */
.account {
  position: relative;
}

.account__button {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.2rem 0.6rem 0.2rem 0.2rem;
  border: 0;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.1);
  color: #fff;
}

.account__avatar {
  display: grid;
  place-items: center;
  width: 2rem;
  height: 2rem;
  border-radius: 50%;
  background: var(--gn-route);
  font-size: 0.8125rem;
  font-weight: 700;
}

.account__menu {
  position: absolute;
  right: 0;
  top: calc(100% + 0.4rem);
  z-index: 3000;
  min-width: 11rem;
  padding: 0.3rem;
  border-radius: var(--gn-r);
  background: var(--gn-surface);
  box-shadow: var(--gn-shadow-2);
}

.account__menu button {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  width: 100%;
  min-height: 2.75rem;
  padding: 0 0.7rem;
  border: 0;
  border-radius: var(--gn-r-sm);
  background: transparent;
  color: var(--gn-ink);
  text-align: left;
}

.account__menu button:hover {
  background: var(--gn-route-wash);
}

/* --- Barre d'onglets mobile ---------------------------------------------- */
.tabbar {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  height: calc(var(--gn-tabbar-h) + env(safe-area-inset-bottom, 0px));
  padding-bottom: env(safe-area-inset-bottom, 0px);
  border-top: 1px solid var(--gn-line);
  background: var(--gn-surface);
}

.tabbar__tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.1rem;
  color: var(--gn-ink-3);
  font-family: var(--gn-font-display);
  font-size: 0.75rem;
  font-weight: 600;
  text-decoration: none;
}

.tabbar__tab i {
  font-size: 1.35rem;
  line-height: 1;
}

.tabbar__tab--on {
  color: var(--gn-route-strong);
}

@media (min-width: 992px) {
  .topbar__tabs {
    display: flex;
  }

  .tabbar {
    display: none;
  }
}
</style>
