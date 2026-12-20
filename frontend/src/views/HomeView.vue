<script setup>
/**
 * HomeView — explorer : carte plein écran + panneau de services.
 *
 * Disposition :
 *   * desktop : panneau flottant à gauche de la carte ;
 *   * mobile  : tiroir en bas (replié / mi-hauteur / plein), à tirer du pouce.
 *
 * Le panneau répond aux trois questions de l'application, dans cet ordre :
 *   1. où est ma voiture ?      -> ParkingCard
 *   2. qu'y a-t-il près de moi ? -> le plus proche, filtres, liste
 *   3. que veux-je retenir ?     -> enregistrer un lieu
 *
 * L'état (position, services, filtres) vient des stores : aucun appel API ici.
 */

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import CategoryChips from '@/components/CategoryChips.vue'
import MapView from '@/components/MapView.vue'
import NearestStrip from '@/components/NearestStrip.vue'
import ParkingCard from '@/components/ParkingCard.vue'
import PlaceCard from '@/components/PlaceCard.vue'
import SaveSpotSheet from '@/components/SaveSpotSheet.vue'
import { useGeolocation } from '@/composables/useGeolocation'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/authStore'
import { useFavoritesStore } from '@/stores/favoritesStore'
import { RADIUS_OPTIONS, useMapStore } from '@/stores/mapStore'

const emit = defineEmits(['request-login'])

const mapStore = useMapStore()
const favoritesStore = useFavoritesStore()
const authStore = useAuthStore()
const toast = useToast()
const route = useRoute()
const router = useRouter()
const { position, error: geoError, isLoading: geoLoading, getCurrentPosition } = useGeolocation()

// --- État local de l'interface ---------------------------------------------
const mapRef = ref(null)
const sheetState = ref('half') // 'peek' | 'half' | 'full' (mobile)
const selectionMode = ref(false)
const parkBusy = ref(false)
const addressBusy = ref(false)
const saveOpen = ref(false)
const saveDraft = ref(null)
const saveBusy = ref(false)

const SHEET_HEIGHTS = { peek: '7.5rem', half: '54%', full: 'calc(100% - 0.75rem)' }
const desktop = window.matchMedia('(min-width: 992px)')

// --- Position --------------------------------------------------------------
/** Demande la position au navigateur et la range dans le store. */
async function locateUser() {
  await getCurrentPosition()
  const p = position.value
  if (!p) return null
  mapStore.setUserPosition(p.lat, p.lon, { accuracy: p.accuracy, isFallback: p.isFallback })
  return p
}

async function locateAndRefresh() {
  if (await locateUser()) await mapStore.refresh()
}

async function onLocateMe() {
  await locateAndRefresh()
  mapRef.value?.recenter()
}

// --- Cycle de vie ----------------------------------------------------------
onMounted(async () => {
  await mapStore.fetchCategories()
  await locateAndRefresh()

  // Raccourci PWA « Je me gare ici » (/?park=1).
  if (route.query.park) {
    router.replace({ query: {} })
    await parkHere()
  }
})

// Rayon : tout est recalculé. Catégorie : la liste seulement.
watch(
  () => mapStore.radius,
  () => mapStore.userPosition && mapStore.refresh(),
)
watch(
  () => mapStore.selectedCategorySlugs.join(','),
  () => mapStore.userPosition && mapStore.fetchNearbyServices(),
)

// Texte : recherche serveur, retardée pour ne pas interroger à chaque lettre.
let queryTimer = null
let skipNextQuery = false
watch(
  () => mapStore.searchQuery,
  (value) => {
    clearTimeout(queryTimer)
    if (skipNextQuery) {
      skipNextQuery = false
      return
    }
    const text = value.trim()
    if (text.length === 1) return // une seule lettre : trop large pour être utile
    queryTimer = setTimeout(() => mapStore.userPosition && mapStore.fetchNearbyServices(), 350)
  },
)
onBeforeUnmount(() => clearTimeout(queryTimer))

// --- Données affichées -----------------------------------------------------
/** Services de la carte : la sélection reste visible même hors filtre. */
const mapServices = computed(() => {
  const list = mapStore.filteredServices
  const selected = mapStore.selectedService
  return selected && !list.some((service) => service.id === selected.id) ? [...list, selected] : list
})

const mapFavorites = computed(() => (authStore.isAuthenticated ? favoritesStore.favorites : []))
const showNearest = computed(
  () => mapStore.nearest.length > 0 && !mapStore.searchQuery.trim() && mapStore.selectedCategorySlugs.length === 0,
)
const canSearchAddress = computed(() => mapStore.searchQuery.trim().length >= 3)
const radiusLabel = computed(() => RADIUS_OPTIONS.find((o) => o.value === mapStore.radius)?.label ?? '')
const summary = computed(() => {
  const n = mapStore.filteredServices.length
  return `${n} service${n > 1 ? 's' : ''} · ${radiusLabel.value}`
})
const geoWarning = computed(() => (mapStore.userPosition?.isFallback ? geoError.value : null))
const positionLabel = computed(() => {
  const p = mapStore.userPosition
  if (!p || p.isFallback) return ''
  return p.label ? p.label.split(',').slice(0, 2).join(',') : ''
})

// --- Tiroir mobile ---------------------------------------------------------
const ORDER = ['peek', 'half', 'full']
const moveSheet = (step) => {
  const next = Math.min(2, Math.max(0, ORDER.indexOf(sheetState.value) + step))
  sheetState.value = ORDER[next]
}

let gestureStartY = null
let gestureHandled = false
function onHandleDown(event) {
  gestureStartY = event.clientY
}
function onHandleUp(event) {
  if (gestureStartY === null) return
  const dy = event.clientY - gestureStartY
  gestureStartY = null
  gestureHandled = true
  if (dy < -30) moveSheet(1)
  else if (dy > 30) moveSheet(-1)
  else sheetState.value = sheetState.value === 'peek' ? 'half' : sheetState.value === 'half' ? 'peek' : 'half'
}
/** Clavier : Entrée / Espace déclenchent `click` sans événement pointeur. */
function onHandleClick() {
  if (gestureHandled) {
    gestureHandled = false
    return
  }
  sheetState.value = sheetState.value === 'peek' ? 'half' : 'peek'
}

/** Sur mobile, replie le tiroir pour laisser voir la carte. */
function revealMap() {
  if (!desktop.matches) sheetState.value = 'peek'
}

// --- Services --------------------------------------------------------------
function onServiceSelect(service) {
  mapStore.selectService(service.id)
  mapRef.value?.flyTo(service.latitude, service.longitude)
  revealMap()
}

async function goToAddress() {
  const query = mapStore.searchQuery.trim()
  addressBusy.value = true
  skipNextQuery = true // le texte devient une adresse, plus un filtre
  mapStore.searchQuery = ''
  try {
    await mapStore.searchAddress(query)
    mapRef.value?.recenter()
    toast.info('Recherche recentrée sur cette adresse.')
  } catch (err) {
    mapStore.searchQuery = query
    toast.error(err.userMessage || 'Adresse introuvable. Précisez la ville ou le code postal.')
  } finally {
    addressBusy.value = false
  }
}

// --- Parking ---------------------------------------------------------------
async function parkHere() {
  if (!authStore.isAuthenticated) return emit('request-login')
  parkBusy.value = true
  try {
    const p = await locateUser()
    if (!p || p.isFallback) {
      // Sans GPS, on ne devine pas : l'utilisateur désigne l'endroit sur la carte.
      toast.error('Position introuvable. Touchez la carte à l’endroit où vous êtes garé.')
      saveDraft.value = { kind: 'parking', label: 'Ma voiture' }
      selectionMode.value = true
      revealMap()
      return
    }
    await favoritesStore.park({
      latitude: p.lat,
      longitude: p.lon,
      ...(p.accuracy ? { accuracy_m: p.accuracy } : {}),
    })
    toast.success('Voiture enregistrée. Ajoutez le niveau ou la place si besoin.')
    mapRef.value?.flyTo(p.lat, p.lon, 17)
  } catch {
    toast.error(favoritesStore.error || 'Enregistrement impossible. Réessayez.')
  } finally {
    parkBusy.value = false
  }
}

function locateParking() {
  const parking = favoritesStore.parking
  if (!parking) return
  mapRef.value?.flyTo(parking.latitude, parking.longitude, 17)
  revealMap()
}

/** Bouton « P » de la carte : retrouver la voiture, ou l'enregistrer. */
function onParkFab() {
  return favoritesStore.parking ? locateParking() : parkHere()
}

async function updateParkingNotes(notes) {
  try {
    await favoritesStore.updateFavorite(favoritesStore.parking.id, { notes })
    toast.success('Note enregistrée.')
  } catch {
    toast.error(favoritesStore.error || 'Note non enregistrée. Réessayez.')
  }
}

async function leaveParking() {
  const { id } = favoritesStore.parking
  try {
    await favoritesStore.archiveFavorite(id)
    toast.success('Parking rangé dans l’historique.', {
      action: { label: 'Annuler', handler: () => favoritesStore.restoreFavorite(id) },
    })
  } catch {
    toast.error(favoritesStore.error || 'Action impossible. Réessayez.')
  }
}

// --- Enregistrer un lieu ---------------------------------------------------
function openSave(draft) {
  if (!authStore.isAuthenticated) return emit('request-login')
  saveDraft.value = draft
  saveOpen.value = true
}

function toggleSelectionMode() {
  if (!authStore.isAuthenticated) return emit('request-login')
  selectionMode.value = !selectionMode.value
  if (selectionMode.value) revealMap()
}

function saveHere() {
  const p = mapStore.userPosition
  if (p) openSave({ kind: 'place', latitude: p.lat, longitude: p.lon })
}

function saveService(service) {
  openSave({
    label: service.name,
    kind: 'place',
    latitude: service.latitude,
    longitude: service.longitude,
    address: [service.address, service.city].filter(Boolean).join(', '),
    category_id: service.category?.id ?? null,
  })
}

/** Clic sur la carte : place le point d'un lieu, seulement en mode sélection. */
function onMapClick({ lat, lon }) {
  if (!selectionMode.value) return
  selectionMode.value = false
  favoritesStore.setPendingCoordinates(lat, lon)
  openSave({ kind: 'place', ...saveDraft.value, latitude: lat, longitude: lon })
}

/** Le formulaire demande à choisir l'emplacement : on le masque, on garde ses valeurs. */
function onPickOnMap(snapshot) {
  saveDraft.value = snapshot
  saveOpen.value = false
  selectionMode.value = true
  revealMap()
}

function closeSave() {
  saveOpen.value = false
  saveDraft.value = null
  favoritesStore.clearPendingCoordinates()
}

async function submitSave(payload) {
  saveBusy.value = true
  try {
    await favoritesStore.createFavorite(payload)
    closeSave()
    toast.success(`« ${payload.label} » enregistré.`, {
      action: { label: 'Voir mes lieux', handler: () => router.push({ name: 'favorites' }) },
    })
  } catch {
    toast.error(favoritesStore.error || 'Enregistrement impossible. Réessayez.')
  } finally {
    saveBusy.value = false
  }
}
</script>

<template>
  <div class="home" :class="`home--${sheetState}`" :style="{ '--sheet-h': SHEET_HEIGHTS[sheetState] }">
    <div class="home__map">
      <MapView
        ref="mapRef"
        :user-position="mapStore.userPosition"
        :services="mapServices"
        :favorites="mapFavorites"
        :highlighted-service-id="mapStore.selectedServiceId"
        :selection-mode="selectionMode"
        :pending-point="favoritesStore.pendingCoordinates"
        @map-click="onMapClick"
        @service-click="onServiceSelect"
        @park-here="parkHere"
        @save-here="saveHere"
      />
    </div>

    <!-- Contrôles flottants -->
    <div class="home__fabs">
      <button
        type="button"
        class="gn-fab"
        :class="{ 'gn-fab--active': selectionMode }"
        :aria-pressed="selectionMode"
        aria-label="Enregistrer un lieu sur la carte"
        title="Enregistrer un lieu"
        @click="toggleSelectionMode"
      >
        <i class="bi bi-bookmark-plus" aria-hidden="true"></i>
      </button>
      <button type="button" class="gn-fab" :disabled="geoLoading" aria-label="Centrer sur ma position" title="Ma position" @click="onLocateMe">
        <span v-if="geoLoading" class="spinner-border spinner-border-sm" aria-hidden="true"></span>
        <i v-else class="bi bi-crosshair" aria-hidden="true"></i>
      </button>
      <button
        type="button"
        class="gn-fab gn-fab--signal"
        :disabled="parkBusy"
        :aria-label="favoritesStore.parking ? 'Retrouver ma voiture sur la carte' : 'Je me gare ici'"
        :title="favoritesStore.parking ? 'Retrouver ma voiture' : 'Je me gare ici'"
        @click="onParkFab"
      >
        <span v-if="parkBusy" class="spinner-border spinner-border-sm" aria-hidden="true"></span>
        <span v-else class="gn-picto__p">P</span>
      </button>
    </div>

    <!-- Panneau : flottant (desktop) ou tiroir (mobile) -->
    <section class="panel" aria-label="Services à proximité">
      <button
        type="button"
        class="panel__handle"
        :aria-label="sheetState === 'peek' ? 'Agrandir la liste des services' : 'Réduire la liste des services'"
        @pointerdown="onHandleDown"
        @pointerup="onHandleUp"
        @click="onHandleClick"
      >
        <span class="panel__grip" aria-hidden="true"></span>
        <span class="panel__summary gn-num">{{ summary }}</span>
      </button>

      <div class="panel__scroll">
        <form class="search" role="search" @submit.prevent="canSearchAddress ? goToAddress() : null">
          <i class="bi bi-search search__icon" aria-hidden="true"></i>
          <input
            v-model="mapStore.searchQuery"
            type="search"
            class="search__input"
            placeholder="Pharmacie, garage, adresse…"
            aria-label="Rechercher un service ou une adresse"
            enterkeyhint="search"
            autocomplete="off"
          />
          <label class="visually-hidden" for="radius">Rayon de recherche</label>
          <select id="radius" class="search__radius" :value="mapStore.radius" @change="mapStore.setRadius($event.target.value)">
            <option v-for="option in RADIUS_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
        </form>

        <button v-if="canSearchAddress" type="button" class="addr" :disabled="addressBusy" @click="goToAddress">
          <span v-if="addressBusy" class="spinner-border spinner-border-sm" aria-hidden="true"></span>
          <i v-else class="bi bi-geo-alt" aria-hidden="true"></i>
          Chercher autour de l’adresse « {{ mapStore.searchQuery.trim() }} »
        </button>

        <p v-if="positionLabel" class="where">
          <i class="bi bi-pin-map" aria-hidden="true"></i>
          Autour de {{ positionLabel }}
          <button type="button" class="where__back" @click="onLocateMe">Revenir à ma position</button>
        </p>
        <p v-if="geoWarning" class="warn" role="status">
          <i class="bi bi-exclamation-triangle-fill" aria-hidden="true"></i>
          {{ geoWarning }}
        </p>

        <ParkingCard
          :parking="favoritesStore.parking"
          :user-position="mapStore.userPosition"
          :busy="parkBusy"
          @park="parkHere"
          @locate="locateParking"
          @leave="leaveParking"
          @update-notes="updateParkingNotes"
        />

        <NearestStrip v-if="showNearest" :items="mapStore.nearest" @select="onServiceSelect" />

        <CategoryChips v-model="mapStore.selectedCategorySlugs" :categories="mapStore.categories" :facets="mapStore.facets" />

        <section aria-labelledby="list-title" class="list">
          <h3 id="list-title" class="gn-eyebrow">À proximité</h3>

          <div v-if="mapStore.isLoading && !mapStore.services.length" class="list__loading" aria-busy="true">
            <span v-for="n in 3" :key="n" class="skeleton"></span>
          </div>

          <div v-else-if="mapStore.error" class="list__empty" role="alert">
            <p>{{ mapStore.error }}</p>
            <button type="button" class="btn btn-sm btn-primary" @click="mapStore.refresh()">Réessayer</button>
          </div>

          <div v-else-if="!mapStore.filteredServices.length" class="list__empty">
            <p>
              Aucun service dans ce rayon<template v-if="mapStore.searchQuery || mapStore.selectedCategorySlugs.length">
                pour ces filtres
              </template>.
            </p>
            <button
              v-if="mapStore.searchQuery || mapStore.selectedCategorySlugs.length"
              type="button"
              class="btn btn-sm btn-outline-secondary"
              @click="mapStore.clearFilters()"
            >
              Effacer les filtres
            </button>
            <button v-else-if="mapStore.radius < 50000" type="button" class="btn btn-sm btn-outline-secondary" @click="mapStore.setRadius(Math.min(50000, mapStore.radius * 2))">
              Élargir à {{ Math.min(50000, mapStore.radius * 2) / 1000 }} km
            </button>
          </div>

          <ul v-else class="list__items">
            <li v-for="service in mapStore.filteredServices" :key="service.id">
              <PlaceCard :service="service" :active="service.id === mapStore.selectedServiceId" @select="onServiceSelect" @save="saveService" />
            </li>
          </ul>
        </section>
      </div>
    </section>

    <SaveSpotSheet
      :open="saveOpen"
      :draft="saveDraft"
      :suggestions="favoritesStore.tags"
      :busy="saveBusy"
      :user-position="mapStore.userPosition"
      @submit="submitSave"
      @close="closeSave"
      @pick-on-map="onPickOnMap"
    />
  </div>
</template>

<style scoped>
.home {
  position: relative;
  height: 100%;
  overflow: hidden;
}

.home__map {
  position: absolute;
  inset: 0;
}

/* --- Contrôles flottants -------------------------------------------------- */
.home__fabs {
  position: absolute;
  right: 0.75rem;
  bottom: calc(var(--sheet-h) + 0.75rem);
  z-index: 450;
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  transition: bottom 0.25s ease;
}

.home--full .home__fabs {
  display: none;
}

/* --- Panneau -------------------------------------------------------------- */
.panel {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 500;
  display: flex;
  flex-direction: column;
  height: var(--sheet-h);
  border-radius: var(--gn-r-lg) var(--gn-r-lg) 0 0;
  background: var(--gn-paper);
  box-shadow: 0 -8px 28px rgba(15, 37, 64, 0.18);
  transition: height 0.25s ease;
}

.panel__handle {
  flex: none;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.35rem;
  width: 100%;
  padding: 0.6rem 1rem 0.35rem;
  border: 0;
  background: transparent;
  color: var(--gn-ink-2);
  touch-action: none;
}

.panel__grip {
  width: 2.5rem;
  height: 0.3rem;
  border-radius: 999px;
  background: #b9c4d2;
}

.panel__summary {
  font-size: 0.8125rem;
}

.panel__scroll {
  display: flex;
  flex-direction: column;
  flex: 1;
  gap: 0.85rem;
  min-height: 0;
  padding: 0.25rem 1rem 1.5rem;
  overflow-y: auto;
  overscroll-behavior: contain;
}

/* Les blocs gardent leur hauteur naturelle : c'est le panneau qui défile, jamais eux qui s'écrasent. */
.panel__scroll > :deep(*) {
  flex: none;
}

@media (min-width: 992px) {
  .home__fabs {
    bottom: 1.5rem;
    right: 1rem;
  }

  .panel {
    top: 1rem;
    bottom: 1rem;
    left: 1rem;
    right: auto;
    width: 25.5rem;
    height: auto;
    border-radius: var(--gn-r-lg);
    box-shadow: var(--gn-shadow-2);
  }

  .panel__handle {
    display: none;
  }

  .panel__scroll {
    padding-top: 1rem;
  }
}

/* --- Recherche ------------------------------------------------------------ */
.search {
  position: relative;
  flex: none;
  display: flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0 0.35rem 0 0.9rem;
  border: 1px solid #c5cfdb;
  border-radius: var(--gn-r);
  background: #fff;
}

.search:focus-within {
  border-color: var(--gn-route);
  box-shadow: 0 0 0 0.2rem rgba(10, 124, 134, 0.2);
}

.search__icon {
  color: var(--gn-ink-3);
}

.search__input {
  flex: 1;
  min-width: 0;
  height: 2.9rem;
  border: 0;
  outline: 0;
  background: transparent;
}

.search__radius {
  width: auto;
  height: 2.2rem;
  padding: 0 1.6rem 0 0.6rem;
  border: 0;
  border-radius: var(--gn-r-sm);
  background-color: var(--gn-paper);
  font-family: var(--gn-font-display);
  font-weight: 600;
}

.addr {
  flex: none;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.6rem 0.8rem;
  border: 1px dashed var(--gn-route);
  border-radius: var(--gn-r);
  background: var(--gn-route-wash);
  color: var(--gn-route-strong);
  font-weight: 600;
  text-align: left;
}

.where {
  flex: none;
  margin: 0;
  font-size: 0.875rem;
  color: var(--gn-ink-2);
}

.where__back {
  margin-left: 0.4rem;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--gn-route-strong);
  font-weight: 700;
  text-decoration: underline;
}

.warn {
  flex: none;
  margin: 0;
  padding: 0.55rem 0.75rem;
  border-radius: var(--gn-r);
  background: var(--gn-signal-wash);
  color: var(--gn-signal-ink);
  font-size: 0.875rem;
}

/* --- Liste ---------------------------------------------------------------- */
.list__items {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  margin: 0.5rem 0 0;
  padding: 0;
  list-style: none;
}

.list__empty {
  margin-top: 0.5rem;
  padding: 1rem;
  border: 1px dashed #b9c4d2;
  border-radius: var(--gn-r);
  text-align: center;
  color: var(--gn-ink-2);
}

.list__empty p {
  margin-bottom: 0.6rem;
}

.list__loading {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  margin-top: 0.5rem;
}

.skeleton {
  height: 5.5rem;
  border-radius: var(--gn-r);
  background: linear-gradient(90deg, #e6ebf1, #f3f5f7, #e6ebf1);
  background-size: 200% 100%;
  animation: shimmer 1.4s linear infinite;
}

@keyframes shimmer {
  to {
    background-position: -200% 0;
  }
}
</style>
