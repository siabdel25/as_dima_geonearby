<script setup>
/**
 * FavoriteCard — un lieu personnel (courant ou archivé).
 *
 * Même composant pour « Mes lieux » et « Historique » : seules les actions
 * changent. Archiver range le lieu dans l'historique (réversible) ; supprimer est
 * définitif et demande une confirmation sur place, sans fenêtre modale.
 */

import { computed, ref } from 'vue'

import MapLinksMenu from '@/components/MapLinksMenu.vue'
import { formatDateTime, formatDistance, formatElapsed, formatRelative } from '@/utils/format'
import { kindMeta } from '@/utils/kinds'

const props = defineProps({
  favorite: { type: Object, required: true },
  /** Affiché dans l'historique : actions « Restaurer » au lieu d'« Archiver ». */
  archived: { type: Boolean, default: false },
  /** Lieu actuellement mis en évidence sur la carte. */
  active: { type: Boolean, default: false },
})

const emit = defineEmits(['locate', 'edit', 'archive', 'restore', 'delete'])

const meta = computed(() => kindMeta(props.favorite.kind))
const isParking = computed(() => props.favorite.kind === 'parking')
const confirming = ref(false)

/** Ligne d'information : quand, combien de temps, à quelle distance. */
const when = computed(() => {
  const f = props.favorite
  if (props.archived && f.archived_at) {
    const stay = isParking.value ? ` · ${formatElapsed(f.created_at, new Date(f.archived_at).getTime())} sur place` : ''
    return `${formatDateTime(f.created_at)} → ${formatDateTime(f.archived_at)}${stay}`
  }
  return isParking.value ? `Garée ${formatRelative(f.created_at)}` : `Ajouté ${formatRelative(f.created_at)}`
})

function confirmDelete() {
  confirming.value = false
  emit('delete', props.favorite)
}
</script>

<template>
  <article class="fav" :class="{ 'fav--active': active, 'fav--archived': archived }">
    <div class="fav__top">
      <span class="gn-picto" :style="{ '--c': meta.color, '--ink': meta.ink }" aria-hidden="true">
        <span v-if="meta.glyph" class="gn-picto__p">{{ meta.glyph }}</span>
        <i v-else class="bi" :class="`bi-${meta.icon}`"></i>
      </span>

      <div class="fav__text">
        <h3 class="fav__title">{{ favorite.label }}</h3>
        <p class="fav__meta">
          <span>{{ meta.label }}</span>
          <template v-if="favorite.distance != null && !archived">
            · <strong class="gn-num">{{ formatDistance(favorite.distance) }}</strong>
          </template>
        </p>
        <p class="fav__when">{{ when }}</p>
      </div>
    </div>

    <div v-if="favorite.tags?.length" class="fav__tags">
      <span v-for="tag in favorite.tags" :key="tag.id" class="gn-tag" :style="{ '--c': tag.color }">{{ tag.name }}</span>
    </div>

    <p v-if="favorite.notes" class="fav__notes">
      <i class="bi bi-chat-left-text" aria-hidden="true"></i> {{ favorite.notes }}
    </p>

    <div v-if="!confirming" class="fav__actions">
      <MapLinksMenu :links="favorite.links" :title="favorite.label" small />
      <button type="button" class="btn btn-sm btn-outline-secondary" @click="emit('locate', favorite)">
        <i class="bi bi-geo-alt" aria-hidden="true"></i> Sur la carte
      </button>

      <span class="fav__tools">
        <button type="button" class="btn btn-sm btn-outline-secondary" :aria-label="`Modifier ${favorite.label}`" @click="emit('edit', favorite)">
          <i class="bi bi-pencil" aria-hidden="true"></i>
        </button>
        <button
          v-if="archived"
          type="button"
          class="btn btn-sm btn-outline-secondary"
          :aria-label="`Restaurer ${favorite.label}`"
          title="Restaurer"
          @click="emit('restore', favorite)"
        >
          <i class="bi bi-arrow-counterclockwise" aria-hidden="true"></i>
        </button>
        <button
          v-else
          type="button"
          class="btn btn-sm btn-outline-secondary"
          :aria-label="`Ranger ${favorite.label} dans l’historique`"
          title="Ranger dans l’historique"
          @click="emit('archive', favorite)"
        >
          <i class="bi bi-archive" aria-hidden="true"></i>
        </button>
        <button type="button" class="btn btn-sm btn-outline-danger" :aria-label="`Supprimer ${favorite.label}`" @click="confirming = true">
          <i class="bi bi-trash3" aria-hidden="true"></i>
        </button>
      </span>
    </div>

    <div v-else class="fav__confirm" role="alert">
      <span>Supprimer « {{ favorite.label }} » pour toujours ?</span>
      <span class="d-flex gap-2">
        <button type="button" class="btn btn-sm btn-danger" @click="confirmDelete">Supprimer</button>
        <button type="button" class="btn btn-sm btn-outline-secondary" @click="confirming = false">Garder</button>
      </span>
    </div>
  </article>
</template>

<style scoped>
.fav {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
  padding: 0.85rem;
  border: 1px solid var(--gn-line);
  border-radius: var(--gn-r);
  background: var(--gn-surface);
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.fav--active {
  border-color: var(--gn-route);
  box-shadow: 0 0 0 3px rgba(10, 124, 134, 0.18);
}

.fav--archived {
  background: #fafbfc;
}

.fav__top {
  display: flex;
  gap: 0.75rem;
}

.fav__text {
  min-width: 0;
}

.fav__title {
  margin: 0;
  font-size: 1.0625rem;
  font-weight: 700;
  line-height: 1.25;
}

.fav__meta,
.fav__when {
  margin: 0;
  font-size: 0.875rem;
  color: var(--gn-ink-2);
}

.fav__when {
  color: var(--gn-ink-3);
}

.fav__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
}

.fav__notes {
  margin: 0;
  padding: 0.5rem 0.65rem;
  border-radius: var(--gn-r-sm);
  background: var(--gn-paper);
  font-size: 0.9375rem;
}

.fav__notes i {
  color: var(--gn-ink-3);
}

.fav__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
}

.fav__tools {
  display: inline-flex;
  gap: 0.3rem;
  margin-left: auto;
}

.fav__confirm {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.5rem 0.65rem;
  border-radius: var(--gn-r-sm);
  background: var(--gn-alert-wash);
  color: var(--gn-alert);
  font-weight: 600;
}
</style>
