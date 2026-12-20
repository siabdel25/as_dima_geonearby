<script setup>
/**
 * MapView — carte Leaflet principale.
 *
 * Responsabilités :
 *   * afficher la position de l'utilisateur (point bleu + cercle de précision) ;
 *   * afficher les services (pictogramme de leur catégorie) et les lieux
 *     personnels (parking jaune « P », domicile, travail…), les lieux archivés
 *     apparaissant estompés ;
 *   * permettre le choix d'un point par clic (enregistrement d'un lieu).
 *
 * Le composant ne recentre jamais la carte tout seul : le parent appelle
 * `flyTo` / `recenter` / `fitPoints`. Ainsi, déplacer la carte à la main n'est
 * jamais contrarié par un rafraîchissement de données.
 */

import L from 'leaflet'
import { computed, nextTick, ref } from 'vue'
import { LCircle, LControlZoom, LMap, LMarker, LPopup, LTileLayer } from '@vue-leaflet/vue-leaflet'
import 'leaflet/dist/leaflet.css'

import { formatDistance, formatRelative } from '@/utils/format'
import { kindMeta } from '@/utils/kinds'

const props = defineProps({
  /** Position de l'utilisateur {lat, lon, accuracy, isFallback}. */
  userPosition: { type: Object, default: null },
  /** Services à afficher (annotés de leur distance). */
  services: { type: Array, default: () => [] },
  /** Lieux personnels (`archived_at` renseigné = estompé). */
  favorites: { type: Array, default: () => [] },
  /** Service mis en évidence. */
  highlightedServiceId: { type: [Number, String], default: null },
  /** Lieu personnel mis en évidence. */
  highlightedFavoriteId: { type: [Number, String], default: null },
  /** Mode « choisir un point » : le clic place un lieu. */
  selectionMode: { type: Boolean, default: false },
  /** Point en attente de validation {lat, lon}. */
  pendingPoint: { type: Object, default: null },
})

const emit = defineEmits(['map-click', 'service-click', 'favorite-click', 'park-here', 'save-here'])

// Centre de départ : la position connue, sinon Paris. Ensuite, seul le parent
// déplace la vue (flyTo), jamais un changement de prop.
const initialCenter = [props.userPosition?.lat ?? 48.8566, props.userPosition?.lon ?? 2.3522]
const zoom = ref(14)
const mapRef = ref(null)

// L'URL des tuiles est configurable (VITE_TILE_URL) ; OSM par défaut.
// Attribution OSM : obligatoire pour l'utilisation des tuiles.
const tileUrl = import.meta.env.VITE_TILE_URL || 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png'
const tileAttribution =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'

// --- Icônes ---------------------------------------------------------------
// Les valeurs viennent de l'API (couleur, icône) et finissent dans du HTML :
// on les valide pour qu'aucune donnée ne puisse injecter de balise.
const safeColor = (value, fallback = '#0f2540') => (/^#[0-9a-fA-F]{6}$/.test(value || '') ? value : fallback)
const safeIcon = (value, fallback = 'geo-alt') => (/^[a-z0-9-]+$/.test(value || '') ? value : fallback)

const iconCache = new Map()

/** Panneau carré à pointe : `glyph` (lettre) ou `icon` (Bootstrap Icons). */
function pinIcon({ color, ink = '#ffffff', icon, glyph = '', active = false, ghost = false, pending = false }) {
  const key = [color, ink, icon, glyph, active, ghost, pending].join('|')
  if (!iconCache.has(key)) {
    const classes = ['gn-pin', active && 'gn-pin--active', ghost && 'gn-pin--ghost', pending && 'gn-pin--pending']
    const inner = glyph
      ? `<span class="gn-pin__p">${glyph}</span>`
      : `<i class="bi bi-${safeIcon(icon)}" aria-hidden="true"></i>`
    iconCache.set(
      key,
      L.divIcon({
        className: 'gn-pin-wrap',
        iconSize: [34, 34],
        iconAnchor: [17, 41], // la pointe, 7 px sous le carré, désigne le lieu
        popupAnchor: [0, -40],
        html: `<div class="${classes.filter(Boolean).join(' ')}" style="--c:${safeColor(color)};--ink:${safeColor(ink, '#ffffff')}">${inner}</div>`,
      }),
    )
  }
  return iconCache.get(key)
}

const serviceIcon = (service) =>
  pinIcon({
    color: service.category?.color,
    icon: service.category?.icon,
    active: String(service.id) === String(props.highlightedServiceId),
  })

function favoriteIcon(favorite) {
  const meta = kindMeta(favorite.kind)
  return pinIcon({
    color: meta.color,
    ink: meta.ink,
    icon: meta.icon,
    glyph: meta.glyph,
    active: String(favorite.id) === String(props.highlightedFavoriteId),
    ghost: Boolean(favorite.archived_at),
  })
}

const pendingIcon = pinIcon({ color: '#ffc933', ink: '#0f2540', icon: 'question-lg', pending: true })

const userIcon = L.divIcon({
  className: 'gn-pin-wrap',
  iconSize: [20, 20],
  iconAnchor: [10, 10],
  html: '<div class="gn-me"></div>',
})

/** Cercle de précision : affiché quand le GPS donne une valeur crédible. */
const showAccuracy = computed(() => {
  const p = props.userPosition
  return p && !p.isFallback && p.accuracy && p.accuracy < 2000
})

// --- Interactions ---------------------------------------------------------
function onMapClick(event) {
  emit('map-click', { lat: event.latlng.lat, lon: event.latlng.lng })
}

const leaflet = () => mapRef.value?.leafletObject

/** Vole vers un point en gardant au moins le zoom « quartier ». */
function flyTo(lat, lon, targetZoom) {
  const map = leaflet()
  if (!map) return
  map.flyTo([lat, lon], targetZoom ?? Math.max(map.getZoom(), 16), { duration: 0.6 })
}

/** Recentre sur l'utilisateur. */
function recenter() {
  if (props.userPosition) flyTo(props.userPosition.lat, props.userPosition.lon, 15)
}

/**
 * Cadre une liste de points [[lat, lon], …] (au moins un).
 *
 * Sans animation : appelé au chargement, quand la carte n'a pas encore sa
 * taille définitive, un vol animé produirait des coordonnées NaN.
 */
function fitPoints(points) {
  const map = leaflet()
  if (!map || points.length === 0) return
  if (points.length === 1) return map.setView(points[0], 16, { animate: false })
  map.fitBounds(points, { padding: [60, 60], maxZoom: 16, animate: false })
}

/** À appeler quand le conteneur change de taille (bascule liste/carte). */
async function invalidateSize() {
  await nextTick()
  leaflet()?.invalidateSize()
}

defineExpose({ flyTo, recenter, fitPoints, invalidateSize })
</script>

<template>
  <div class="map-view" :class="{ 'map-view--selecting': selectionMode }">
    <LMap
      ref="mapRef"
      v-model:zoom="zoom"
      :center="initialCenter"
      :use-global-leaflet="false"
      :options="{ zoomControl: false, attributionControl: true }"
      style="height: 100%; width: 100%"
      @click="onMapClick"
    >
      <LControlZoom position="topright" />
      <!-- Fond de carte OpenStreetMap (mis en cache par le Service Worker). -->
      <LTileLayer :url="tileUrl" :attribution="tileAttribution" :max-zoom="19" />

      <!-- Position de l'utilisateur -->
      <template v-if="userPosition">
        <LCircle
          v-if="showAccuracy"
          :lat-lng="[userPosition.lat, userPosition.lon]"
          :radius="userPosition.accuracy"
          color="#1a73e8"
          :weight="1"
          :fill-opacity="0.08"
          :interactive="false"
        />
        <LMarker :lat-lng="[userPosition.lat, userPosition.lon]" :icon="userIcon" :z-index-offset="900">
          <LPopup>
            <div class="gn-popup__title">{{ userPosition.isFallback ? 'Position par défaut' : 'Vous êtes ici' }}</div>
            <div class="gn-popup__meta">
              {{ userPosition.label || `${userPosition.lat.toFixed(5)}, ${userPosition.lon.toFixed(5)}` }}
            </div>
            <div class="gn-popup__actions">
              <a href="#" @click.prevent="emit('park-here')">Je me gare ici</a>
              <a href="#" class="is-secondary" @click.prevent="emit('save-here')">Enregistrer</a>
            </div>
          </LPopup>
        </LMarker>
      </template>

      <!-- Services de proximité -->
      <LMarker
        v-for="service in services"
        :key="`service-${service.id}`"
        :lat-lng="[service.latitude, service.longitude]"
        :icon="serviceIcon(service)"
        @click="emit('service-click', service)"
      >
        <LPopup>
          <div class="gn-popup__title">{{ service.name }}</div>
          <div class="gn-popup__meta">
            {{ service.category?.name }}
            <template v-if="service.distance != null"> · {{ formatDistance(service.distance) }}</template>
          </div>
          <div v-if="service.address" class="gn-popup__meta">{{ service.address }}</div>
          <div v-if="service.links" class="gn-popup__actions">
            <a :href="service.links.google_directions" target="_blank" rel="noopener noreferrer">Itinéraire</a>
            <a class="is-secondary" :href="service.links.google_maps" target="_blank" rel="noopener noreferrer">Google Maps</a>
          </div>
        </LPopup>
      </LMarker>

      <!-- Lieux personnels : parking, domicile, travail… -->
      <LMarker
        v-for="favorite in favorites"
        :key="`favorite-${favorite.id}`"
        :lat-lng="[favorite.latitude, favorite.longitude]"
        :icon="favoriteIcon(favorite)"
        :z-index-offset="favorite.kind === 'parking' && !favorite.archived_at ? 800 : 400"
        @click="emit('favorite-click', favorite)"
      >
        <LPopup>
          <div class="gn-popup__title">{{ favorite.label }}</div>
          <div class="gn-popup__meta">
            {{ kindMeta(favorite.kind).label }}
            <template v-if="favorite.archived_at"> · rangé {{ formatRelative(favorite.archived_at) }}</template>
            <template v-else> · ajouté {{ formatRelative(favorite.created_at) }}</template>
          </div>
          <div v-if="favorite.notes" class="gn-popup__meta">{{ favorite.notes }}</div>
          <div v-if="favorite.links" class="gn-popup__actions">
            <a :href="favorite.links.google_directions" target="_blank" rel="noopener noreferrer">Itinéraire</a>
            <a class="is-secondary" :href="favorite.links.google_maps" target="_blank" rel="noopener noreferrer">Google Maps</a>
          </div>
        </LPopup>
      </LMarker>

      <!-- Point choisi, en attente d'enregistrement -->
      <LMarker v-if="pendingPoint" :lat-lng="[pendingPoint.lat, pendingPoint.lon]" :icon="pendingIcon" :z-index-offset="1000" />
    </LMap>

    <!-- Aide en mode sélection -->
    <div v-if="selectionMode" class="map-view__hint" role="status">
      <i class="bi bi-hand-index" aria-hidden="true"></i>
      Touchez la carte à l’endroit à enregistrer
    </div>
  </div>
</template>

<style scoped>
.map-view {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 320px;
}

/* Curseur en croix pour signaler le mode sélection. */
.map-view--selecting :deep(.leaflet-container) {
  cursor: crosshair;
}

.map-view__hint {
  position: absolute;
  top: 0.75rem;
  left: 50%;
  z-index: 500;
  transform: translateX(-50%);
  max-width: calc(100% - 2rem);
  padding: 0.55rem 1rem;
  border-radius: 999px;
  background: var(--gn-ink);
  color: #fff;
  font-size: 0.9375rem;
  font-weight: 600;
  box-shadow: var(--gn-shadow-2);
  pointer-events: none;
  text-align: center;
}

/* Les contrôles de zoom gênent les doigts sur mobile : le pincement suffit. */
@media (max-width: 991.98px) {
  .map-view :deep(.leaflet-control-zoom) {
    display: none;
  }
}
</style>
