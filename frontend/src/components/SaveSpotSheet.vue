<script setup>
/**
 * SaveSpotSheet — enregistrer ou modifier un lieu personnel.
 *
 * Un seul formulaire pour trois situations :
 *   * un point touché sur la carte ;
 *   * un service de la liste (« Enregistrer ») : le nom et l'adresse sont repris ;
 *   * la modification d'un lieu existant (`editing`).
 *
 * Tiroir en bas d'écran sur mobile, boîte centrée sur grand écran. Échap ou un
 * clic sur le fond le ferme ; le focus part sur le libellé à l'ouverture.
 */

import { computed, nextTick, reactive, ref, watch } from 'vue'

import TagInput from '@/components/TagInput.vue'
import { KIND_ORDER, kindMeta } from '@/utils/kinds'

const props = defineProps({
  open: { type: Boolean, default: false },
  /**
   * Valeurs de départ : {label?, latitude, longitude, kind?, address?, category_id?, notes?, tags?}
   * En modification, c'est le favori renvoyé par l'API.
   */
  draft: { type: Object, default: null },
  /** Modification d'un lieu existant (change le titre et le bouton). */
  editing: { type: Boolean, default: false },
  /** Étiquettes existantes pour la saisie rapide. */
  suggestions: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  /** Position de l'utilisateur, pour « Utiliser ma position ». */
  userPosition: { type: Object, default: null },
})

const emit = defineEmits(['submit', 'close', 'pick-on-map'])

const form = reactive({
  label: '',
  kind: 'place',
  notes: '',
  address: '',
  tagNames: [],
  expiresAt: '',
  latitude: null,
  longitude: null,
  categoryId: null,
})
const error = ref('')
const labelInput = ref(null)

/** ISO -> valeur d'un <input type="datetime-local"> (heure locale). */
function toLocalInput(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  const offset = date.getTimezoneOffset() * 60000
  return new Date(date.getTime() - offset).toISOString().slice(0, 16)
}

watch(
  () => [props.open, props.draft],
  async ([open]) => {
    if (!open) return
    const d = props.draft || {}
    form.label = d.label || ''
    form.kind = d.kind || 'place'
    form.notes = d.notes || ''
    form.address = d.address || ''
    form.tagNames = (d.tags || []).map((tag) => (typeof tag === 'string' ? tag : tag.name))
    form.expiresAt = toLocalInput(d.expires_at)
    form.latitude = d.latitude ?? null
    form.longitude = d.longitude ?? null
    form.categoryId = d.category_id ?? d.category?.id ?? null
    error.value = ''
    await nextTick()
    labelInput.value?.focus()
  },
  { immediate: true },
)

const hasPoint = computed(() => form.latitude !== null && form.longitude !== null)
const placeholder = computed(() => (form.kind === 'parking' ? 'Ma voiture' : 'Ex. Chez Léa, Salle de sport…'))

function useMyPosition() {
  if (!props.userPosition || props.userPosition.isFallback) {
    error.value = 'Position indisponible. Autorisez la géolocalisation ou touchez la carte.'
    return
  }
  form.latitude = props.userPosition.lat
  form.longitude = props.userPosition.lon
  error.value = ''
}

/** Valeurs saisies, au format `draft` : le parent les rend à l'ouverture suivante. */
function snapshot() {
  return {
    label: form.label,
    kind: form.kind,
    notes: form.notes,
    address: form.address,
    tags: form.tagNames,
    category_id: form.categoryId,
    expires_at: form.expiresAt ? new Date(form.expiresAt).toISOString() : null,
  }
}

function submit() {
  error.value = ''
  const label = form.label.trim() || (form.kind === 'parking' ? 'Ma voiture' : '')
  if (!label) {
    error.value = 'Donnez un nom à ce lieu pour le retrouver.'
    labelInput.value?.focus()
    return
  }
  if (!hasPoint.value) {
    error.value = 'Choisissez l’emplacement : touchez la carte ou utilisez votre position.'
    return
  }

  const payload = {
    label,
    kind: form.kind,
    notes: form.notes.trim(),
    address: form.address.trim(),
    latitude: Number(form.latitude),
    longitude: Number(form.longitude),
    tag_names: form.tagNames,
    category_id: form.categoryId,
  }
  // Une échéance n'a de sens que pour un parking ; null l'efface en modification.
  payload.expires_at = form.kind === 'parking' && form.expiresAt ? new Date(form.expiresAt).toISOString() : null
  emit('submit', payload)
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="sheet-backdrop" @click.self="emit('close')" @keydown.esc="emit('close')">
      <form class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title" @submit.prevent="submit">
        <header class="sheet__head">
          <h2 id="sheet-title" class="sheet__title">{{ editing ? 'Modifier ce lieu' : 'Enregistrer ce lieu' }}</h2>
          <button type="button" class="btn-close" aria-label="Fermer" @click="emit('close')"></button>
        </header>

        <fieldset class="sheet__kinds">
          <legend class="form-label">Type de lieu</legend>
          <div class="d-flex flex-wrap gap-2">
            <button
              v-for="value in KIND_ORDER"
              :key="value"
              type="button"
              class="gn-chip"
              :aria-pressed="form.kind === value"
              :style="{ '--c': kindMeta(value).color }"
              @click="form.kind = value"
            >
              <span class="gn-picto gn-picto--sm" :style="{ '--c': kindMeta(value).color, '--ink': kindMeta(value).ink }">
                <span v-if="kindMeta(value).glyph" class="gn-picto__p">{{ kindMeta(value).glyph }}</span>
                <i v-else class="bi" :class="`bi-${kindMeta(value).icon}`" aria-hidden="true"></i>
              </span>
              {{ kindMeta(value).label }}
            </button>
          </div>
        </fieldset>

        <div>
          <label class="form-label" for="spot-label">Nom du lieu</label>
          <input
            id="spot-label"
            ref="labelInput"
            v-model="form.label"
            class="form-control"
            maxlength="100"
            :placeholder="placeholder"
            required
          />
        </div>

        <TagInput v-model="form.tagNames" :suggestions="suggestions" />

        <div v-if="form.kind === 'parking'">
          <label class="form-label" for="spot-expires">Fin du stationnement payé <span class="text-secondary fw-normal">(facultatif)</span></label>
          <input id="spot-expires" v-model="form.expiresAt" type="datetime-local" class="form-control" />
        </div>

        <div>
          <label class="form-label" for="spot-notes">Note <span class="text-secondary fw-normal">(niveau, place, code…)</span></label>
          <textarea id="spot-notes" v-model="form.notes" class="form-control" rows="2" maxlength="500"></textarea>
        </div>

        <div class="sheet__where">
          <p class="mb-1 small">
            <i class="bi bi-geo-alt-fill text-secondary" aria-hidden="true"></i>
            <template v-if="hasPoint">
              <span class="gn-num">{{ Number(form.latitude).toFixed(5) }}, {{ Number(form.longitude).toFixed(5) }}</span>
            </template>
            <template v-else>Emplacement non choisi</template>
          </p>
          <div class="d-flex flex-wrap gap-2">
            <button type="button" class="btn btn-sm btn-outline-secondary" @click="emit('pick-on-map', snapshot())">
              <i class="bi bi-hand-index" aria-hidden="true"></i> Toucher la carte
            </button>
            <button type="button" class="btn btn-sm btn-outline-secondary" @click="useMyPosition">
              <i class="bi bi-crosshair" aria-hidden="true"></i> Utiliser ma position
            </button>
          </div>
        </div>

        <p v-if="error" class="sheet__error" role="alert">
          <i class="bi bi-exclamation-triangle-fill" aria-hidden="true"></i> {{ error }}
        </p>

        <footer class="sheet__foot">
          <button type="button" class="btn btn-outline-secondary" @click="emit('close')">Annuler</button>
          <button type="submit" class="btn btn-primary" :disabled="busy">
            <span v-if="busy" class="spinner-border spinner-border-sm" aria-hidden="true"></span>
            {{ editing ? 'Enregistrer les changements' : 'Enregistrer' }}
          </button>
        </footer>
      </form>
    </div>
  </Teleport>
</template>

<style scoped>
.sheet-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2500;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(15, 37, 64, 0.5);
}

.sheet {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  width: 100%;
  max-width: 34rem;
  max-height: 92dvh;
  padding: 1.25rem;
  overflow-y: auto;
  border-radius: var(--gn-r-lg) var(--gn-r-lg) 0 0;
  background: var(--gn-surface);
  box-shadow: var(--gn-shadow-2);
  animation: sheet-up 0.22s ease-out;
}

@media (min-width: 768px) {
  .sheet-backdrop {
    align-items: center;
  }

  .sheet {
    border-radius: var(--gn-r-lg);
  }
}

@keyframes sheet-up {
  from {
    transform: translateY(2rem);
    opacity: 0;
  }
}

.sheet__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.sheet__title {
  margin: 0;
  font-size: 1.25rem;
  font-weight: 750;
}

.sheet__kinds {
  margin: 0;
  padding: 0;
  border: 0;
}

.sheet__where {
  padding: 0.75rem;
  border-radius: var(--gn-r-sm);
  background: var(--gn-paper);
}

.sheet__error {
  margin: 0;
  color: var(--gn-alert);
  font-weight: 600;
}

.sheet__foot {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
  position: sticky;
  bottom: -1.25rem;
  padding: 0.75rem 0 0.25rem;
  background: linear-gradient(180deg, transparent, var(--gn-surface) 30%);
}
</style>
