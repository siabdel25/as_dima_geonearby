<script setup>
/**
 * FavoritesView — « Mes lieux » et « Historique » (deux onglets, une vue).
 *
 *   * Mes lieux  : les lieux courants, filtrables par type, étiquette et texte ;
 *   * Historique : les lieux archivés — notamment les anciens parkings — du plus
 *     récent au plus ancien, avec leur durée sur place.
 *
 * La carte montre exactement la liste filtrée (les lieux archivés estompés), ce
 * qui permet de retrouver « où je me garais d'habitude » d'un coup d'œil.
 * Filtrage côté client : instantané, et utilisable hors-ligne.
 */

import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import FavoriteCard from '@/components/FavoriteCard.vue'
import MapView from '@/components/MapView.vue'
import SaveSpotSheet from '@/components/SaveSpotSheet.vue'
import { useGeolocation } from '@/composables/useGeolocation'
import { useToast } from '@/composables/useToast'
import { useFavoritesStore } from '@/stores/favoritesStore'
import { useMapStore } from '@/stores/mapStore'
import { formatDate } from '@/utils/format'
import { KIND_ORDER, kindMeta } from '@/utils/kinds'

const route = useRoute()
const toast = useToast()
const favoritesStore = useFavoritesStore()
const mapStore = useMapStore()
const { position, getCurrentPosition } = useGeolocation()

const isHistory = computed(() => route.name === 'history')

// --- Filtres ---------------------------------------------------------------
const query = ref('')
const kindFilter = ref('')
const tagFilter = ref('')
const sort = ref('recent')

const mapRef = ref(null)
const mobileView = ref('list') // 'list' | 'map'
const highlightedId = ref(null)

const items = computed(() => (isHistory.value ? favoritesStore.history : favoritesStore.favorites))
const loading = computed(() => (isHistory.value ? favoritesStore.historyLoading : favoritesStore.isLoading))

const filtered = computed(() => {
  const text = query.value.trim().toLocaleLowerCase('fr')
  const list = items.value.filter((item) => {
    if (kindFilter.value && item.kind !== kindFilter.value) return false
    if (tagFilter.value && !item.tags?.some((tag) => tag.slug === tagFilter.value)) return false
    if (!text) return true
    const haystack = [item.label, item.notes, item.address, ...(item.tags || []).map((t) => t.name)]
    return haystack.some((value) => value?.toLocaleLowerCase('fr').includes(text))
  })

  const when = (item) => new Date((isHistory.value ? item.archived_at : item.created_at) || 0).getTime()
  const sorters = {
    recent: (a, b) => when(b) - when(a),
    oldest: (a, b) => when(a) - when(b),
    label: (a, b) => a.label.localeCompare(b.label, 'fr'),
    distance: (a, b) => (a.distance ?? Infinity) - (b.distance ?? Infinity),
  }
  return [...list].sort(sorters[sort.value])
})

/** Types réellement présents, avec leur effectif (jamais un filtre vide). */
const kindChips = computed(() =>
  KIND_ORDER.map((value) => ({ value, count: items.value.filter((i) => i.kind === value).length })).filter((c) => c.count),
)

/** Étiquettes des lieux affichés, avec effectif. */
const tagChips = computed(() => {
  const counts = new Map()
  for (const item of items.value) {
    for (const tag of item.tags || []) {
      const entry = counts.get(tag.slug) ?? { ...tag, count: 0 }
      entry.count += 1
      counts.set(tag.slug, entry)
    }
  }
  return [...counts.values()].sort((a, b) => a.name.localeCompare(b.name, 'fr'))
})

/** Historique : regroupé par jour de rangement. */
const groups = computed(() => {
  if (!isHistory.value || sort.value !== 'recent') return [{ label: '', items: filtered.value }]
  const byDay = new Map()
  for (const item of filtered.value) {
    const label = formatDate(item.archived_at)
    if (!byDay.has(label)) byDay.set(label, [])
    byDay.get(label).push(item)
  }
  return [...byDay].map(([label, list]) => ({ label, items: list }))
})

function clearFilters() {
  query.value = ''
  kindFilter.value = ''
  tagFilter.value = ''
}

// --- Chargement ------------------------------------------------------------
/** Cadre la carte sur les lieux affichés. */
function fitAll() {
  mapRef.value?.fitPoints(filtered.value.map((item) => [item.latitude, item.longitude]))
}

async function load() {
  const reference = mapStore.userPosition
  if (isHistory.value) await favoritesStore.fetchHistory(reference)
  else await favoritesStore.fetchFavorites(reference)
  await nextTick()
  fitAll()
}

onMounted(async () => {
  if (!mapStore.userPosition) {
    await getCurrentPosition()
    if (position.value) {
      mapStore.setUserPosition(position.value.lat, position.value.lon, {
        accuracy: position.value.accuracy,
        isFallback: position.value.isFallback,
      })
    }
  }
  await Promise.all([load(), favoritesStore.fetchTags()])
})

watch(isHistory, () => {
  clearFilters()
  highlightedId.value = null
  load()
})

async function locate(favorite) {
  highlightedId.value = favorite.id
  mobileView.value = 'map'
  await mapRef.value?.invalidateSize()
  mapRef.value?.flyTo(favorite.latitude, favorite.longitude, 17)
}

async function showMap() {
  mobileView.value = 'map'
  await mapRef.value?.invalidateSize()
  fitAll()
}

// --- Actions ---------------------------------------------------------------
async function archive(favorite) {
  try {
    await favoritesStore.archiveFavorite(favorite.id)
    toast.success(`« ${favorite.label} » rangé dans l’historique.`, {
      action: { label: 'Annuler', handler: () => favoritesStore.restoreFavorite(favorite.id) },
    })
  } catch {
    toast.error(favoritesStore.error || 'Action impossible. Réessayez.')
  }
}

async function restore(favorite) {
  try {
    await favoritesStore.restoreFavorite(favorite.id)
    toast.success(`« ${favorite.label} » est de retour dans vos lieux.`)
  } catch {
    toast.error(favoritesStore.error || 'Restauration impossible. Réessayez.')
  }
}

async function remove(favorite) {
  const ok = await favoritesStore.deleteFavorite(favorite.id)
  if (ok) toast.success(`« ${favorite.label} » supprimé.`)
  else toast.error(favoritesStore.error || 'Suppression impossible. Réessayez.')
}

// --- Modification ----------------------------------------------------------
const editOpen = ref(false)
const editDraft = ref(null)
const editingId = ref(null)
const editBusy = ref(false)
const selecting = ref(false)

function edit(favorite) {
  editingId.value = favorite.id
  editDraft.value = favorite
  editOpen.value = true
}

function closeEdit() {
  editOpen.value = false
  editDraft.value = null
  editingId.value = null
  favoritesStore.clearPendingCoordinates()
}

async function submitEdit(payload) {
  editBusy.value = true
  try {
    await favoritesStore.updateFavorite(editingId.value, payload)
    closeEdit()
    toast.success('Modifications enregistrées.')
  } catch {
    toast.error(favoritesStore.error || 'Modification impossible. Réessayez.')
  } finally {
    editBusy.value = false
  }
}

/** « Toucher la carte » : on masque le formulaire, le prochain clic fixe le point. */
async function pickOnMap(snapshot) {
  editDraft.value = { ...editDraft.value, ...snapshot }
  editOpen.value = false
  selecting.value = true
  mobileView.value = 'map'
  await mapRef.value?.invalidateSize()
}

function onMapClick({ lat, lon }) {
  if (!selecting.value) return
  selecting.value = false
  favoritesStore.setPendingCoordinates(lat, lon)
  editDraft.value = { ...editDraft.value, latitude: lat, longitude: lon }
  editOpen.value = true
}

const pageTitle = computed(() => (isHistory.value ? 'Historique' : 'Mes lieux'))
</script>

<template>
  <div class="page" :class="`page--${mobileView}`">
    <section class="page__list" :aria-label="pageTitle">
      <header>
        <h1 class="page__title">{{ pageTitle }}</h1>
        <p class="page__lead">
          <template v-if="isHistory">
            Les lieux que vous avez rangés et vos anciens parkings. Rien n’est perdu : vous pouvez les restaurer.
          </template>
          <template v-else>
            Vos lieux enregistrés : retrouvez-les par type ou étiquette, et ouvrez l’itinéraire dans Google Maps.
          </template>
        </p>
      </header>

      <div class="filters">
        <div class="filters__row">
          <label class="visually-hidden" for="fav-q">Rechercher dans vos lieux</label>
          <input id="fav-q" v-model="query" type="search" class="form-control" placeholder="Rechercher un nom, une note, une étiquette…" />
          <label class="visually-hidden" for="fav-sort">Trier</label>
          <select id="fav-sort" v-model="sort" class="form-select filters__sort">
            <option value="recent">{{ isHistory ? 'Rangés récemment' : 'Ajoutés récemment' }}</option>
            <option value="oldest">Plus anciens</option>
            <option value="label">Nom (A–Z)</option>
            <option v-if="!isHistory" value="distance">Plus proches</option>
          </select>
        </div>

        <div v-if="kindChips.length > 1" class="filters__chips" role="group" aria-label="Filtrer par type">
          <button
            v-for="chip in kindChips"
            :key="chip.value"
            type="button"
            class="gn-chip"
            :aria-pressed="kindFilter === chip.value"
            @click="kindFilter = kindFilter === chip.value ? '' : chip.value"
          >
            <span class="gn-picto gn-picto--sm" :style="{ '--c': kindMeta(chip.value).color, '--ink': kindMeta(chip.value).ink }">
              <span v-if="kindMeta(chip.value).glyph" class="gn-picto__p">{{ kindMeta(chip.value).glyph }}</span>
              <i v-else class="bi" :class="`bi-${kindMeta(chip.value).icon}`" aria-hidden="true"></i>
            </span>
            {{ kindMeta(chip.value).label }} <span class="gn-chip__count">{{ chip.count }}</span>
          </button>
        </div>

        <div v-if="tagChips.length" class="filters__chips" role="group" aria-label="Filtrer par étiquette">
          <button
            v-for="tag in tagChips"
            :key="tag.slug"
            type="button"
            class="gn-chip gn-chip--tag"
            :aria-pressed="tagFilter === tag.slug"
            @click="tagFilter = tagFilter === tag.slug ? '' : tag.slug"
          >
            <i class="bi bi-tag" aria-hidden="true"></i> {{ tag.name }} <span class="gn-chip__count">{{ tag.count }}</span>
          </button>
        </div>
      </div>

      <div v-if="loading && !items.length" class="stack" aria-busy="true">
        <span v-for="n in 3" :key="n" class="skeleton"></span>
      </div>

      <div v-else-if="!items.length" class="empty">
        <span class="gn-picto gn-picto--lg" aria-hidden="true">
          <i class="bi" :class="isHistory ? 'bi-clock-history' : 'bi-bookmark-star'"></i>
        </span>
        <h2>{{ isHistory ? 'Votre historique est vide' : 'Aucun lieu enregistré' }}</h2>
        <p v-if="isHistory">Quand vous rangez un lieu ou changez de parking, il apparaît ici avec sa date.</p>
        <p v-else>Enregistrez votre voiture, votre domicile ou un lieu à retenir depuis la carte.</p>
        <RouterLink class="btn btn-primary" :to="{ name: 'home' }">Ouvrir la carte</RouterLink>
      </div>

      <div v-else-if="!filtered.length" class="empty empty--small">
        <p>Aucun lieu ne correspond à ces filtres.</p>
        <button type="button" class="btn btn-sm btn-outline-secondary" @click="clearFilters">Effacer les filtres</button>
      </div>

      <template v-else>
        <section v-for="group in groups" :key="group.label" class="group">
          <h2 v-if="group.label" class="gn-eyebrow group__label">{{ group.label }}</h2>
          <ul class="stack">
            <li v-for="item in group.items" :key="item.id">
              <FavoriteCard
                :favorite="item"
                :archived="isHistory"
                :active="item.id === highlightedId"
                @locate="locate"
                @edit="edit"
                @archive="archive"
                @restore="restore"
                @delete="remove"
              />
            </li>
          </ul>
        </section>
      </template>
    </section>

    <section class="page__map" aria-label="Carte de vos lieux">
      <MapView
        ref="mapRef"
        :user-position="mapStore.userPosition"
        :favorites="filtered"
        :highlighted-favorite-id="highlightedId"
        :selection-mode="selecting"
        :pending-point="favoritesStore.pendingCoordinates"
        @map-click="onMapClick"
        @favorite-click="(f) => (highlightedId = f.id)"
      />
    </section>

    <!-- Bascule liste / carte (mobile) -->
    <div class="switch" role="group" aria-label="Affichage">
      <button type="button" :aria-pressed="mobileView === 'list'" @click="mobileView = 'list'">
        <i class="bi bi-list-ul" aria-hidden="true"></i> Liste
      </button>
      <button type="button" :aria-pressed="mobileView === 'map'" @click="showMap">
        <i class="bi bi-map" aria-hidden="true"></i> Carte
      </button>
    </div>

    <SaveSpotSheet
      editing
      :open="editOpen"
      :draft="editDraft"
      :suggestions="favoritesStore.tags"
      :busy="editBusy"
      :user-position="mapStore.userPosition"
      @submit="submitEdit"
      @close="closeEdit"
      @pick-on-map="pickOnMap"
    />
  </div>
</template>

<style scoped>
.page {
  position: relative;
  display: grid;
  height: 100%;
}

.page__list {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  padding: 1.25rem 1rem 5.5rem;
  overflow-y: auto;
}

.page__map {
  position: relative;
  min-height: 0;
}

.page__title {
  margin: 0;
  font-size: 1.75rem;
  font-weight: 800;
}

.page__lead {
  margin: 0.25rem 0 0;
  color: var(--gn-ink-2);
}

/* Mobile : une seule colonne à la fois. */
.page--list .page__map,
.page--map .page__list {
  display: none;
}

.switch {
  position: absolute;
  left: 50%;
  bottom: 1rem;
  z-index: 600;
  display: flex;
  padding: 0.25rem;
  border-radius: 999px;
  background: var(--gn-ink);
  box-shadow: var(--gn-shadow-2);
  transform: translateX(-50%);
}

.switch button {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  min-height: 2.5rem;
  padding: 0 1rem;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: rgba(255, 255, 255, 0.8);
  font-family: var(--gn-font-display);
  font-weight: 600;
}

.switch button[aria-pressed='true'] {
  background: #fff;
  color: var(--gn-ink);
}

@media (min-width: 992px) {
  .page {
    grid-template-columns: minmax(24rem, 30rem) 1fr;
  }

  .page__list {
    padding: 1.5rem 1.5rem 2rem;
    background: var(--gn-paper);
    border-right: 1px solid var(--gn-line);
  }

  .page--list .page__map,
  .page--map .page__map {
    display: block;
  }

  .page--list .page__list,
  .page--map .page__list {
    display: flex;
  }

  .switch {
    display: none;
  }
}

/* --- Filtres -------------------------------------------------------------- */
.filters {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
}

.filters__row {
  display: flex;
  gap: 0.5rem;
}

.filters__sort {
  flex: none;
  width: auto;
}

.filters__chips {
  display: flex;
  gap: 0.5rem;
  margin: 0 -1rem;
  padding: 0 1rem 0.15rem;
  overflow-x: auto;
  scrollbar-width: none;
}

.gn-chip--tag {
  padding-left: 0.8rem;
}

/* --- Liste ---------------------------------------------------------------- */
.stack {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.group__label {
  margin: 0.5rem 0 0.4rem;
}

.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  padding: 2rem 1rem;
  border: 1px dashed #b9c4d2;
  border-radius: var(--gn-r-lg);
  text-align: center;
  color: var(--gn-ink-2);
}

.empty h2 {
  margin: 0.25rem 0 0;
  font-size: 1.25rem;
  color: var(--gn-ink);
}

.empty p {
  max-width: 24rem;
  margin: 0;
}

.empty--small {
  padding: 1rem;
}

.skeleton {
  display: block;
  height: 6.5rem;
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
