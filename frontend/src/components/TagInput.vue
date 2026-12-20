<script setup>
/**
 * TagInput — saisie d'étiquettes personnelles.
 *
 * Entrée ou virgule ajoute l'étiquette, Retour arrière retire la dernière. Les
 * étiquettes déjà utilisées sont proposées en un tap : on retrouve ses lieux
 * parce qu'on a toujours écrit « boulot » et non « Boulot » ou « bureau ».
 */

import { computed, ref, useId } from 'vue'

const props = defineProps({
  /** Noms des étiquettes choisies. */
  modelValue: { type: Array, default: () => [] },
  /** Étiquettes existantes de l'utilisateur : [{id, name, color}]. */
  suggestions: { type: Array, default: () => [] },
  max: { type: Number, default: 10 },
})

const emit = defineEmits(['update:modelValue'])

const inputId = useId()
const draft = ref('')

const normalize = (name) => name.trim().toLocaleLowerCase('fr')

const available = computed(() =>
  props.suggestions
    .filter((tag) => !props.modelValue.some((name) => normalize(name) === normalize(tag.name)))
    .slice(0, 8),
)

function add(raw) {
  const name = raw.trim().replace(/\s+/g, ' ').slice(0, 40)
  if (!name || props.modelValue.length >= props.max) return
  if (props.modelValue.some((existing) => normalize(existing) === normalize(name))) return
  emit('update:modelValue', [...props.modelValue, name])
}

function commit() {
  add(draft.value)
  draft.value = ''
}

function remove(name) {
  emit('update:modelValue', props.modelValue.filter((item) => item !== name))
}

function onKeydown(event) {
  if (event.key === 'Enter' || event.key === ',') {
    event.preventDefault()
    commit()
  } else if (event.key === 'Backspace' && !draft.value && props.modelValue.length) {
    remove(props.modelValue[props.modelValue.length - 1])
  }
}
</script>

<template>
  <div class="taginput">
    <label class="form-label" :for="inputId">Étiquettes</label>
    <div class="taginput__field">
      <span v-for="name in modelValue" :key="name" class="gn-tag">
        {{ name }}
        <button type="button" class="taginput__remove" :aria-label="`Retirer l’étiquette ${name}`" @click="remove(name)">
          <i class="bi bi-x" aria-hidden="true"></i>
        </button>
      </span>
      <input
        :id="inputId"
        v-model="draft"
        class="taginput__input"
        maxlength="40"
        autocomplete="off"
        :placeholder="modelValue.length ? '' : 'boulot, week-end, famille…'"
        @keydown="onKeydown"
        @blur="commit"
      />
    </div>
    <div v-if="available.length" class="taginput__suggestions" aria-label="Étiquettes déjà utilisées">
      <button v-for="tag in available" :key="tag.id" type="button" class="gn-tag taginput__suggestion" @click="add(tag.name)">
        <i class="bi bi-plus" aria-hidden="true"></i>{{ tag.name }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.taginput__field {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  min-height: 2.75rem;
  padding: 0.3rem 0.5rem;
  border: 1px solid #c5cfdb;
  border-radius: var(--gn-r-sm);
  background: #fff;
}

.taginput__field:focus-within {
  border-color: var(--gn-route);
  box-shadow: 0 0 0 0.2rem rgba(10, 124, 134, 0.2);
}

.taginput__input {
  flex: 1;
  min-width: 6rem;
  border: 0;
  outline: 0;
  background: transparent;
}

.taginput__remove {
  display: inline-grid;
  place-items: center;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  line-height: 1;
}

.taginput__suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.5rem;
}

.taginput__suggestion {
  border: 1px dashed currentColor;
  cursor: pointer;
}
</style>
