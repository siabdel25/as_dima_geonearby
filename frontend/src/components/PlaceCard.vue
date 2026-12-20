<script setup>
/**
 * PlaceCard — un service de proximité dans la liste.
 *
 * L'information utile en premier : quoi, à quelle distance, combien de temps à
 * pied. L'action principale est « Itinéraire » ; enregistrer le lieu en favori
 * est une action secondaire.
 */

import MapLinksMenu from '@/components/MapLinksMenu.vue'
import { formatDistance, formatWalk } from '@/utils/format'

defineProps({
  service: { type: Object, required: true },
  /** Mis en évidence (sélectionné sur la carte ou dans la liste). */
  active: { type: Boolean, default: false },
})

defineEmits(['select', 'save'])
</script>

<template>
  <article class="place" :class="{ 'place--active': active }">
    <button type="button" class="place__body" :aria-label="`Voir ${service.name} sur la carte`" @click="$emit('select', service)">
      <span class="gn-picto" :style="{ '--c': service.category?.color || '#0f2540' }">
        <i class="bi" :class="`bi-${service.category?.icon || 'geo-alt'}`" aria-hidden="true"></i>
      </span>

      <span class="place__text">
        <span class="place__name gn-display">{{ service.name }}</span>
        <span class="place__meta">
          {{ service.category?.name }}
          <template v-if="service.distance != null">
            ·
            <strong class="gn-num">{{ formatDistance(service.distance) }}</strong>
            <template v-if="formatWalk(service.walking_minutes, service.distance)">
              · {{ formatWalk(service.walking_minutes, service.distance) }}
            </template>
          </template>
        </span>
        <span v-if="service.address || service.city" class="place__address">
          {{ [service.address, service.city].filter(Boolean).join(', ') }}
        </span>
        <span v-if="service.opening_hours" class="place__hours">
          <i class="bi bi-clock" aria-hidden="true"></i> {{ service.opening_hours }}
        </span>
      </span>
    </button>

    <div class="place__actions">
      <MapLinksMenu :links="service.links" :title="service.name" small />
      <a v-if="service.phone" class="btn btn-sm btn-outline-secondary" :href="`tel:${service.phone}`">
        <i class="bi bi-telephone" aria-hidden="true"></i>
        <span class="visually-hidden">Appeler {{ service.name }}</span>
      </a>
      <button type="button" class="btn btn-sm btn-outline-secondary ms-auto" @click="$emit('save', service)">
        <i class="bi bi-bookmark-plus" aria-hidden="true"></i> Enregistrer
      </button>
    </div>
  </article>
</template>

<style scoped>
.place {
  padding: 0.75rem;
  border: 1px solid var(--gn-line);
  border-radius: var(--gn-r);
  background: var(--gn-surface);
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.place--active {
  border-color: var(--gn-route);
  box-shadow: 0 0 0 3px rgba(10, 124, 134, 0.18);
}

.place__body {
  display: flex;
  gap: 0.75rem;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  text-align: left;
}

.place__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 0.1rem;
}

.place__name {
  font-weight: 700;
  font-size: 1.0625rem;
  line-height: 1.25;
}

.place__meta {
  font-size: 0.9375rem;
  color: var(--gn-ink-2);
}

.place__address,
.place__hours {
  font-size: 0.8125rem;
  color: var(--gn-ink-3);
}

.place__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-top: 0.65rem;
}
</style>
