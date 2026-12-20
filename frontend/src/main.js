/**
 * Point d'entrée de l'application GeoNearby.
 *
 * Monte l'application Vue avec Pinia (état global) et le routeur,
 * importe Bootstrap 5 et les styles Leaflet, et enregistre le Service Worker.
 */

import { createPinia } from 'pinia'
import { createApp } from 'vue'

// --- Styles globaux (ordre important : Bootstrap puis surcharges Leaflet) ---
// Polices auto-hébergées (jamais d'appel à Google Fonts : PWA hors-ligne, vie privée).
import '@fontsource-variable/schibsted-grotesk'
import '@fontsource/atkinson-hyperlegible/400.css'
import '@fontsource/atkinson-hyperlegible/700.css'
import 'bootstrap/dist/css/bootstrap.min.css'
// bootstrap-icons n'expose pas de champ "main"/"exports" : on cible le CSS
// explicitement, sinon Vite échoue à résoudre l'entrée du package.
import 'bootstrap-icons/font/bootstrap-icons.css'
import 'leaflet/dist/leaflet.css'
import '@/assets/main.css'

import App from '@/App.vue'
import router from '@/router'

const app = createApp(App)

app.use(createPinia())
app.use(router)

// Gestionnaire d'erreurs global : évite un écran blanc silencieux.
app.config.errorHandler = (err, _instance, info) => {
  console.error('[GeoNearby] Erreur non gérée :', err, info)
}

app.mount('#app')
