<script setup>
/**
 * MapLinksMenu — « Itinéraire » en un geste, autres applications en un second.
 *
 * Le bouton principal ouvre l'itinéraire à pied dans Google Maps (sans origine :
 * l'appli part de la position de l'appareil). Le menu propose les alternatives :
 * fiche du lieu, voiture, transports, Waze, Apple Plans, partage.
 *
 * Le menu est téléporté dans <body> en position fixe : il ne peut donc pas être
 * rogné par le panneau défilant qui contient la carte du lieu.
 */

import { nextTick, onBeforeUnmount, ref } from 'vue'

import { useToast } from '@/composables/useToast'
import { shareLink } from '@/utils/maps'

const props = defineProps({
  /** Objet `links` renvoyé par l'API (ou construit par `mapsLinks`). */
  links: { type: Object, default: null },
  /** Nom du lieu, utilisé pour le partage. */
  title: { type: String, default: '' },
  /** Libellé du bouton principal. */
  label: { type: String, default: 'Itinéraire' },
  /** Bouton principal plus compact. */
  small: { type: Boolean, default: false },
  /** Style du bouton principal : `primary` (teal) ou `signal` (jaune). */
  tone: { type: String, default: 'primary' },
})

const toast = useToast()
const open = ref(false)
const trigger = ref(null)
const menu = ref(null)
const position = ref({ top: '0px', left: '0px' })

const MENU_WIDTH = 248

const entries = [
  { key: 'google_maps', icon: 'bi-geo-alt', text: 'Ouvrir dans Google Maps' },
  { key: 'google_directions_driving', icon: 'bi-car-front', text: 'Itinéraire en voiture' },
  { key: 'google_directions_transit', icon: 'bi-bus-front', text: 'Itinéraire en transports' },
  { key: 'waze', icon: 'bi-sign-turn-right', text: 'Ouvrir dans Waze' },
  { key: 'apple_maps', icon: 'bi-apple', text: 'Ouvrir dans Apple Plans' },
]

function close() {
  open.value = false
  document.removeEventListener('pointerdown', onOutside, true)
  document.removeEventListener('keydown', onKey)
}

function onOutside(event) {
  if (menu.value?.contains(event.target) || trigger.value?.contains(event.target)) return
  close()
}

function onKey(event) {
  if (event.key === 'Escape') {
    close()
    trigger.value?.focus()
  }
}

async function toggle() {
  if (open.value) return close()
  const rect = trigger.value.getBoundingClientRect()
  // Aligné à droite du bouton, replié dans l'écran ; ouvert vers le haut si le bas manque de place.
  const left = Math.max(8, Math.min(rect.right - MENU_WIDTH, window.innerWidth - MENU_WIDTH - 8))
  const spaceBelow = window.innerHeight - rect.bottom
  position.value =
    spaceBelow > 300
      ? { top: `${rect.bottom + 6}px`, left: `${left}px` }
      : { bottom: `${window.innerHeight - rect.top + 6}px`, left: `${left}px` }
  open.value = true
  document.addEventListener('pointerdown', onOutside, true)
  document.addEventListener('keydown', onKey)
  await nextTick()
  menu.value?.querySelector('a, button')?.focus()
}

async function share() {
  close()
  const result = await shareLink({ title: props.title || 'Lieu', url: props.links.google_maps })
  if (result === 'copied') toast.success('Lien copié. Collez-le dans un message.')
  if (result === 'failed') toast.error('Partage impossible : copiez le lien depuis Google Maps.')
}

onBeforeUnmount(close)
</script>

<template>
  <div v-if="links" class="links-menu">
    <a
      class="btn links-menu__main"
      :class="[tone === 'signal' ? 'btn-signal' : 'btn-primary', small ? 'btn-sm' : '']"
      :href="links.google_directions"
      target="_blank"
      rel="noopener noreferrer"
    >
      <i class="bi bi-sign-turn-right-fill" aria-hidden="true"></i>
      {{ label }}
      <span class="visually-hidden">(s’ouvre dans Google Maps)</span>
    </a>

    <button
      ref="trigger"
      type="button"
      class="btn btn-outline-secondary links-menu__more"
      :class="small ? 'btn-sm' : ''"
      aria-haspopup="menu"
      :aria-expanded="open"
      aria-label="Autres applications de cartographie et partage"
      @click="toggle"
    >
      <i class="bi bi-three-dots" aria-hidden="true"></i>
    </button>

    <Teleport to="body">
      <div v-if="open" ref="menu" class="links-menu__popover" role="menu" :style="position">
        <a
          v-for="entry in entries"
          :key="entry.key"
          :href="links[entry.key]"
          role="menuitem"
          target="_blank"
          rel="noopener noreferrer"
          @click="close"
        >
          <i class="bi" :class="entry.icon" aria-hidden="true"></i> {{ entry.text }}
        </a>
        <button type="button" role="menuitem" @click="share">
          <i class="bi bi-share" aria-hidden="true"></i> Partager le lieu
        </button>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.links-menu {
  display: inline-flex;
  gap: 0.35rem;
}

.links-menu__main {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}

.links-menu__more {
  padding-inline: 0.65rem;
}
</style>

<style>
/* Non scopé : le menu est téléporté hors du composant. */
.links-menu__popover {
  position: fixed;
  z-index: 3000;
  width: 248px;
  padding: 0.35rem;
  border: 1px solid var(--gn-line);
  border-radius: var(--gn-r);
  background: var(--gn-surface);
  box-shadow: var(--gn-shadow-2);
}

.links-menu__popover a,
.links-menu__popover button {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  width: 100%;
  min-height: 2.75rem;
  padding: 0 0.7rem;
  border: 0;
  border-radius: var(--gn-r-sm);
  background: transparent;
  color: var(--gn-ink);
  font-size: 0.9375rem;
  text-align: left;
  text-decoration: none;
}

.links-menu__popover a:hover,
.links-menu__popover button:hover,
.links-menu__popover a:focus-visible,
.links-menu__popover button:focus-visible {
  background: var(--gn-route-wash);
}

.links-menu__popover i {
  color: var(--gn-route-strong);
  font-size: 1.05rem;
}
</style>
