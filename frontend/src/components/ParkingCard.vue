<script setup>
/**
 * ParkingCard — « Ma voiture » : l'élément signature de l'application.
 *
 * Deux états :
 *   * pas de parking actif : une invitation à l'enregistrer en un geste ;
 *   * parking actif : depuis combien de temps, à quelle distance et dans quelle
 *     direction, avec l'itinéraire de retour en un tap.
 *
 * La distance est recalculée sur place à chaque changement de position (pas
 * d'appel réseau), et le temps écoulé se rafraîchit toutes les 30 secondes.
 */

import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import MapLinksMenu from '@/components/MapLinksMenu.vue'
import { bearing, cardinal, haversine } from '@/utils/geo'
import { describeRemaining, formatDistance, formatElapsed, formatWalk } from '@/utils/format'

const props = defineProps({
  /** Parking actif renvoyé par l'API, ou null. */
  parking: { type: Object, default: null },
  /** Position de l'utilisateur {lat, lon, isFallback}. */
  userPosition: { type: Object, default: null },
  /** Enregistrement en cours. */
  busy: { type: Boolean, default: false },
})

const emit = defineEmits(['park', 'locate', 'leave', 'update-notes'])

// --- Temps : horloge partagée par les compteurs de la carte ----------------
const now = ref(Date.now())
let timer = null
onMounted(() => {
  timer = setInterval(() => (now.value = Date.now()), 30_000)
})
onBeforeUnmount(() => clearInterval(timer))

const elapsed = computed(() => formatElapsed(props.parking?.created_at, now.value))
const remaining = computed(() => describeRemaining(props.parking?.expires_at, now.value))

// --- Retour à la voiture ---------------------------------------------------
/** Position fiable ? Le repli (Paris) ne doit jamais produire une distance. */
const hasFix = computed(() => props.userPosition && !props.userPosition.isFallback)

const distance = computed(() => {
  if (!props.parking) return null
  if (hasFix.value) {
    return haversine(props.userPosition.lat, props.userPosition.lon, props.parking.latitude, props.parking.longitude)
  }
  return props.parking.distance ?? null
})

const direction = computed(() => {
  if (!props.parking || !hasFix.value) return ''
  return cardinal(
    bearing(props.userPosition.lat, props.userPosition.lon, props.parking.latitude, props.parking.longitude),
  )
})

const walk = computed(() =>
  distance.value === null ? '' : formatWalk(Math.max(1, Math.round(distance.value / 80)), distance.value),
)

// --- Note (niveau, place…) -------------------------------------------------
const editing = ref(false)
const draft = ref('')

function startEditing() {
  draft.value = props.parking?.notes || ''
  editing.value = true
}

function saveNotes() {
  editing.value = false
  const value = draft.value.trim()
  if (value !== (props.parking?.notes || '')) emit('update-notes', value)
}
</script>

<template>
  <section class="parking" :class="{ 'parking--empty': !parking }" aria-labelledby="parking-title">
    <!-- Aucun parking enregistré -->
    <template v-if="!parking">
      <span class="gn-picto gn-picto--lg parking__sign" aria-hidden="true">
        <span class="gn-picto__p">P</span>
      </span>
      <div class="parking__text">
        <h3 id="parking-title" class="parking__title">Où est votre voiture ?</h3>
        <p class="parking__hint">Enregistrez l’endroit en un geste, retrouvez-le avec l’itinéraire.</p>
      </div>
      <button type="button" class="btn btn-signal parking__cta" :disabled="busy" @click="emit('park')">
        <span v-if="busy" class="spinner-border spinner-border-sm" aria-hidden="true"></span>
        <i v-else class="bi bi-p-circle-fill" aria-hidden="true"></i>
        Je me gare ici
      </button>
    </template>

    <!-- Parking actif -->
    <template v-else>
      <header class="parking__head">
        <span class="gn-picto gn-picto--lg parking__sign" aria-hidden="true">
          <span class="gn-picto__p">P</span>
        </span>
        <div class="parking__text">
          <h3 id="parking-title" class="parking__title">{{ parking.label }}</h3>
          <p class="parking__hint">Garée depuis {{ elapsed }}</p>
        </div>
      </header>

      <p v-if="distance !== null" class="parking__distance">
        <span class="gn-num parking__meters">{{ formatDistance(distance) }}</span>
        <span class="parking__where">{{ [direction, walk].filter(Boolean).join(' · ') }}</span>
      </p>

      <p
        v-if="remaining"
        class="parking__expiry"
        :class="{ 'parking__expiry--urgent': remaining.urgent }"
        role="status"
      >
        <i class="bi bi-alarm" aria-hidden="true"></i> {{ remaining.text }}
      </p>

      <div class="parking__notes">
        <form v-if="editing" class="d-flex gap-2" @submit.prevent="saveNotes">
          <label class="visually-hidden" for="parking-notes">Niveau, numéro de place</label>
          <input
            id="parking-notes"
            v-model="draft"
            class="form-control form-control-sm"
            maxlength="200"
            placeholder="Niveau -2, place 42…"
            autofocus
            @keydown.esc="editing = false"
          />
          <button type="submit" class="btn btn-sm btn-primary">Enregistrer</button>
        </form>
        <button v-else type="button" class="parking__note-btn" @click="startEditing">
          <i class="bi" :class="parking.notes ? 'bi-pencil' : 'bi-plus-circle'" aria-hidden="true"></i>
          {{ parking.notes || 'Ajouter le niveau ou la place' }}
        </button>
      </div>

      <div class="parking__actions">
        <MapLinksMenu :links="parking.links" :title="parking.label" label="Retrouver ma voiture" tone="primary" />
        <button type="button" class="btn btn-outline-secondary" @click="emit('locate')">
          <i class="bi bi-geo-alt" aria-hidden="true"></i> Sur la carte
        </button>
      </div>

      <div class="parking__foot">
        <button type="button" class="parking__link" @click="emit('leave')">
          <i class="bi bi-check2-circle" aria-hidden="true"></i> Je l’ai récupérée
        </button>
        <button type="button" class="parking__link" :disabled="busy" @click="emit('park')">
          Je me suis garé ailleurs
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.parking {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 1rem;
  border: 1px solid #f0d37a;
  border-radius: var(--gn-r-lg);
  background: linear-gradient(180deg, var(--gn-signal-wash), #fffdf5);
}

.parking--empty {
  flex-direction: row;
  flex-wrap: wrap;
  align-items: center;
}

.parking--empty .parking__text {
  flex: 1;
  min-width: 11rem;
}

.parking--empty .parking__cta {
  width: 100%;
}

.parking__head {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.parking__sign {
  --c: var(--gn-signal);
  --ink: var(--gn-ink);
  border: 3px solid var(--gn-ink);
  box-shadow: 0 2px 0 rgba(15, 37, 64, 0.2);
}

.parking__title {
  margin: 0;
  font-size: 1.125rem;
  font-weight: 750;
}

.parking__hint {
  margin: 0;
  font-size: 0.875rem;
  color: var(--gn-signal-ink);
}

.parking__distance {
  display: flex;
  flex-direction: column;
  margin: 0;
}

.parking__meters {
  font-size: 2.25rem;
  line-height: 1;
  letter-spacing: -0.02em;
}

.parking__where {
  font-size: 0.9375rem;
  color: var(--gn-ink-2);
}

.parking__expiry {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  align-self: flex-start;
  margin: 0;
  padding: 0.2rem 0.65rem;
  border-radius: 999px;
  background: #fff;
  border: 1px solid #f0d37a;
  font-size: 0.875rem;
  font-weight: 600;
}

.parking__expiry--urgent {
  border-color: var(--gn-alert);
  background: var(--gn-alert-wash);
  color: var(--gn-alert);
}

.parking__note-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.25rem 0;
  border: 0;
  background: transparent;
  color: var(--gn-ink-2);
  font-size: 0.9375rem;
  text-align: left;
}

.parking__note-btn:hover {
  color: var(--gn-ink);
  text-decoration: underline;
}

.parking__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.parking__foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 0.5rem;
  padding-top: 0.5rem;
  border-top: 1px dashed #e6cd7c;
}

.parking__link {
  padding: 0.25rem 0;
  border: 0;
  background: transparent;
  color: var(--gn-ink-2);
  font-size: 0.875rem;
  font-weight: 600;
}

.parking__link:hover {
  color: var(--gn-ink);
  text-decoration: underline;
}
</style>
