<script setup>
/**
 * CategoryChips — filtres par catégorie, avec le nombre de services du rayon.
 *
 * Les compteurs viennent de `facets` (calculés par le serveur sur le rayon
 * courant) : ils ne bougent pas quand on coche une catégorie. Tant qu'ils ne sont
 * pas chargés, on affiche le référentiel complet sans compteur.
 */

import { computed } from 'vue'

const props = defineProps({
  /** Catégories sélectionnées (slugs). */
  modelValue: { type: Array, default: () => [] },
  /** Référentiel complet (repli avant le chargement des compteurs). */
  categories: { type: Array, default: () => [] },
  /** Compteurs par catégorie dans le rayon : [{slug, name, icon, color, count}]. */
  facets: { type: Array, default: () => [] },
})

const emit = defineEmits(['update:modelValue'])

const chips = computed(() => {
  if (props.facets.length === 0) {
    return props.categories.map((c) => ({ slug: c.slug, name: c.name, icon: c.icon, color: c.color, count: null }))
  }
  const shown = [...props.facets]
  // Une catégorie cochée reste visible même si le rayon n'en contient plus.
  for (const slug of props.modelValue) {
    if (!shown.some((chip) => chip.slug === slug)) {
      const known = props.categories.find((c) => c.slug === slug)
      if (known) shown.push({ slug, name: known.name, icon: known.icon, color: known.color, count: 0 })
    }
  }
  return shown
})

function toggle(slug) {
  const next = props.modelValue.includes(slug)
    ? props.modelValue.filter((item) => item !== slug)
    : [...props.modelValue, slug]
  emit('update:modelValue', next)
}
</script>

<template>
  <div class="chips" role="group" aria-label="Filtrer par catégorie">
    <button
      v-for="chip in chips"
      :key="chip.slug"
      type="button"
      class="gn-chip"
      :aria-pressed="modelValue.includes(chip.slug)"
      :style="{ '--c': chip.color || '#0f2540' }"
      @click="toggle(chip.slug)"
    >
      <span class="gn-picto gn-picto--sm">
        <i class="bi" :class="`bi-${chip.icon || 'geo-alt'}`" aria-hidden="true"></i>
      </span>
      {{ chip.name }}
      <span v-if="chip.count !== null" class="gn-chip__count">{{ chip.count }}</span>
    </button>
  </div>
</template>

<style scoped>
.chips {
  display: flex;
  gap: 0.5rem;
  padding: 0.15rem 1rem 0.5rem;
  margin-inline: -1rem;
  overflow-x: auto;
  scrollbar-width: none;
}

.chips::-webkit-scrollbar {
  display: none;
}
</style>
