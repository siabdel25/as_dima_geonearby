<script setup>
/**
 * ToastHost — affiche les notifications de `useToast`.
 *
 * Monté une seule fois dans App.vue. `aria-live="polite"` annonce le message aux
 * lecteurs d'écran sans interrompre ce qu'ils lisent.
 */

import { useToast } from '@/composables/useToast'

const { toasts, dismiss } = useToast()

const ICONS = {
  success: 'bi-check-circle-fill',
  error: 'bi-exclamation-triangle-fill',
  info: 'bi-info-circle-fill',
}

function runAction(toast) {
  toast.action?.handler()
  dismiss(toast.id)
}
</script>

<template>
  <div class="toast-host" role="status" aria-live="polite">
    <TransitionGroup name="toast">
      <div v-for="toast in toasts" :key="toast.id" class="toast-item" :class="`toast-item--${toast.type}`">
        <i class="bi" :class="ICONS[toast.type]" aria-hidden="true"></i>
        <span class="toast-item__text">{{ toast.message }}</span>
        <button v-if="toast.action" type="button" class="toast-item__action" @click="runAction(toast)">
          {{ toast.action.label }}
        </button>
        <button type="button" class="toast-item__close" aria-label="Fermer la notification" @click="dismiss(toast.id)">
          <i class="bi bi-x-lg" aria-hidden="true"></i>
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toast-host {
  position: fixed;
  left: 50%;
  bottom: calc(var(--gn-tabbar-h) + 0.75rem + env(safe-area-inset-bottom, 0px));
  z-index: 2000;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  width: min(30rem, calc(100vw - 2rem));
  transform: translateX(-50%);
  pointer-events: none;
}

@media (min-width: 992px) {
  .toast-host {
    bottom: 1.5rem;
  }
}

.toast-item {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  padding: 0.65rem 0.75rem 0.65rem 1rem;
  border-radius: var(--gn-r);
  background: var(--gn-ink);
  color: #fff;
  box-shadow: var(--gn-shadow-2);
  pointer-events: auto;
}

.toast-item--success i:first-child {
  color: #5fd3a6;
}

.toast-item--error i:first-child {
  color: #ff9d8c;
}

.toast-item--info i:first-child {
  color: var(--gn-signal);
}

.toast-item__text {
  flex: 1;
  font-size: 0.9375rem;
}

.toast-item__action {
  border: 0;
  background: transparent;
  color: var(--gn-signal);
  font-family: var(--gn-font-display);
  font-weight: 700;
  padding: 0.25rem 0.5rem;
}

.toast-item__close {
  border: 0;
  background: transparent;
  color: rgba(255, 255, 255, 0.7);
  padding: 0.25rem;
}

.toast-enter-active,
.toast-leave-active {
  transition:
    opacity 0.2s ease,
    transform 0.2s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(0.5rem);
}
</style>
