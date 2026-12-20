<script setup>
/**
 * AuthModal — connexion et création de compte.
 *
 * Utilise le composant Modal de Bootstrap via l'API impérative (instanciation
 * manuelle) pour rester hors du DOM monté par Vue.
 */

import { onBeforeUnmount, reactive, ref, watch } from 'vue'

import { useAuthStore } from '@/stores/authStore'

const props = defineProps({
  /** Contrôle l'ouverture de la modale. */
  modelValue: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'authenticated'])

const authStore = useAuthStore()

// Onglet actif : connexion ou inscription.
const mode = ref('login')
const errorMessage = ref('')

const form = reactive({
  username: '',
  password: '',
  email: '',
})

/** Ferme la modale et notifie le parent. */
function close() {
  emit('update:modelValue', false)
}

/** Soumet le formulaire selon le mode actif. */
async function handleSubmit() {
  errorMessage.value = ''

  if (!form.username.trim() || !form.password) {
    errorMessage.value = 'Nom d’utilisateur et mot de passe sont obligatoires.'
    return
  }

  const success =
    mode.value === 'login'
      ? await authStore.login(form.username.trim(), form.password)
      : await authStore.register(form.username.trim(), form.password, form.email.trim())

  if (success) {
    // Réinitialise les champs pour ne pas laisser le mot de passe en mémoire.
    form.password = ''
    emit('authenticated', authStore.user)
    close()
  } else {
    errorMessage.value = authStore.error || 'Échec de l’authentification.'
  }
}

/** Bascule entre connexion et inscription. */
function switchMode(next) {
  mode.value = next
  errorMessage.value = ''
}

// Réinitialise l'état à chaque ouverture.
watch(
  () => props.modelValue,
  (isOpen) => {
    if (isOpen) {
      errorMessage.value = ''
      form.password = ''
    }
  },
)

/** Ferme la modale sur la touche Échap (accessibilité). */
function onKeydown(event) {
  if (event.key === 'Escape' && props.modelValue) close()
}

window.addEventListener('keydown', onKeydown)
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <!-- Voile + boîte de dialogue, sans dépendance au JS de Bootstrap. -->
  <div
    v-if="modelValue"
    class="modal-backdrop-custom"
    role="dialog"
    aria-modal="true"
    aria-labelledby="auth-modal-title"
    @click.self="close"
  >
    <div class="modal-dialog-custom card shadow-lg">
      <div class="card-body">
        <div class="d-flex justify-content-between align-items-center mb-3">
          <h5 id="auth-modal-title" class="card-title mb-0">
            <i class="bi bi-person-circle"></i>
            {{ mode === 'login' ? 'Connexion' : 'Créer un compte' }}
          </h5>
          <button type="button" class="btn-close" aria-label="Fermer" @click="close"></button>
        </div>

        <!-- Onglets -->
        <ul class="nav nav-pills nav-fill mb-3">
          <li class="nav-item">
            <button
              type="button"
              class="nav-link w-100"
              :class="{ active: mode === 'login' }"
              @click="switchMode('login')"
            >
              Connexion
            </button>
          </li>
          <li class="nav-item">
            <button
              type="button"
              class="nav-link w-100"
              :class="{ active: mode === 'register' }"
              @click="switchMode('register')"
            >
              Inscription
            </button>
          </li>
        </ul>

        <form @submit.prevent="handleSubmit">
          <div class="mb-3">
            <label for="auth-username" class="form-label">Nom d’utilisateur</label>
            <input
              id="auth-username"
              v-model="form.username"
              type="text"
              class="form-control"
              autocomplete="username"
              required
            />
          </div>

          <div v-if="mode === 'register'" class="mb-3">
            <label for="auth-email" class="form-label">Adresse e-mail (facultatif)</label>
            <input
              id="auth-email"
              v-model="form.email"
              type="email"
              class="form-control"
              autocomplete="email"
            />
          </div>

          <div class="mb-3">
            <label for="auth-password" class="form-label">Mot de passe</label>
            <input
              id="auth-password"
              v-model="form.password"
              type="password"
              class="form-control"
              :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
              :minlength="mode === 'register' ? 8 : undefined"
              required
            />
            <div v-if="mode === 'register'" class="form-text">
              8 caractères minimum.
            </div>
          </div>

          <div v-if="errorMessage" class="alert alert-danger py-2 small">
            <i class="bi bi-exclamation-triangle"></i> {{ errorMessage }}
          </div>

          <button type="submit" class="btn btn-primary w-100" :disabled="authStore.isLoading">
            <span v-if="authStore.isLoading" class="spinner-border spinner-border-sm me-1"></span>
            {{ mode === 'login' ? 'Se connecter' : 'Créer mon compte' }}
          </button>
        </form>

        <p class="text-muted small mt-3 mb-0">
          Vos favoris sont privés et rattachés à votre compte.
        </p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.modal-backdrop-custom {
  position: fixed;
  inset: 0;
  z-index: 1060;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
  background: rgba(0, 0, 0, 0.5);
}

.modal-dialog-custom {
  width: 100%;
  max-width: 420px;
  max-height: 90vh;
  overflow-y: auto;
}
</style>
