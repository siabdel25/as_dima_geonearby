<script setup>
/**
 * NearestStrip — « Le plus proche » : un service par catégorie, en une ligne.
 *
 * Répond à la question la plus fréquente (« où est la pharmacie la plus
 * proche ? ») sans filtrer ni faire défiler la liste.
 */

import { formatDistance } from '@/utils/format'

defineProps({
  /** Le plus proche de chaque catégorie, trié par distance. */
  items: { type: Array, default: () => [] },
})

defineEmits(['select'])
</script>

<template>
  <section v-if="items.length" aria-labelledby="nearest-title">
    <h3 id="nearest-title" class="gn-eyebrow mb-2">Le plus proche</h3>
    <ul class="strip">
      <li v-for="service in items" :key="service.id">
        <button type="button" class="strip__item" @click="$emit('select', service)">
          <span class="gn-picto gn-picto--sm" :style="{ '--c': service.category?.color || '#0f2540' }">
            <i class="bi" :class="`bi-${service.category?.icon || 'geo-alt'}`" aria-hidden="true"></i>
          </span>
          <span class="strip__label">{{ service.category?.name }}</span>
          <span class="strip__distance gn-num">{{ formatDistance(service.distance) }}</span>
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.strip {
  display: flex;
  gap: 0.5rem;
  margin: 0 -1rem;
  padding: 0 1rem 0.25rem;
  list-style: none;
  overflow-x: auto;
  scrollbar-width: none;
}

.strip::-webkit-scrollbar {
  display: none;
}

.strip__item {
  display: grid;
  grid-template-columns: auto 1fr;
  grid-template-areas:
    'icon label'
    'icon dist';
  column-gap: 0.55rem;
  align-items: center;
  min-width: 9.5rem;
  padding: 0.55rem 0.75rem 0.55rem 0.55rem;
  border: 1px solid var(--gn-line);
  border-radius: var(--gn-r);
  background: var(--gn-surface);
  color: var(--gn-ink);
  text-align: left;
}

.strip__item:hover {
  border-color: var(--gn-route);
}

.strip__item .gn-picto {
  grid-area: icon;
}

.strip__label {
  grid-area: label;
  font-size: 0.8125rem;
  color: var(--gn-ink-3);
  line-height: 1.2;
}

.strip__distance {
  grid-area: dist;
  font-size: 1.0625rem;
}
</style>
