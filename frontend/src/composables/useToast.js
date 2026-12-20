/**
 * Notifications éphémères partagées par toute l'application.
 *
 * L'état est au niveau du module (un seul fil de notifications) ; le rendu est
 * assuré par ``ToastHost.vue``, monté une fois dans ``App.vue``.
 *
 * Convention de texte : l'action et sa confirmation portent le même verbe
 * (« Enregistrer » -> « Enregistré »), et une erreur dit quoi faire ensuite.
 */

import { readonly, ref } from 'vue'

const toasts = ref([])
let nextId = 1

function dismiss(id) {
  toasts.value = toasts.value.filter((toast) => toast.id !== id)
}

/**
 * @param {'success'|'error'|'info'} type
 * @param {string} message
 * @param {{action?: {label: string, handler: Function}, timeout?: number}} [options]
 */
function push(type, message, { action = null, timeout = 5000 } = {}) {
  const id = nextId++
  toasts.value = [...toasts.value, { id, type, message, action }]
  if (timeout > 0) setTimeout(() => dismiss(id), timeout)
  return id
}

export function useToast() {
  return {
    toasts: readonly(toasts),
    dismiss,
    success: (message, options) => push('success', message, options),
    info: (message, options) => push('info', message, options),
    // Les erreurs restent plus longtemps à l'écran.
    error: (message, options) => push('error', message, { timeout: 8000, ...options }),
  }
}
