/**
 * Configuration Vite + PWA de GeoNearby.
 *
 * La PWA repose sur `vite-plugin-pwa` (Workbox) et applique exactement la
 * stratégie de cache du cahier des charges (§ 2.5) :
 *
 *   | Ressource              | Stratégie                             |
 *   |------------------------|---------------------------------------|
 *   | App shell (HTML/JS/CSS)| Precache                              |
 *   | Tuiles OSM             | StaleWhileRevalidate                  |
 *   | Données API (services) | NetworkFirst + cache de secours       |
 *   | Icônes / polices       | CacheFirst                            |
 *
 * L'URL de l'API provient de la variable d'environnement `VITE_API_BASE_URL`,
 * jamais d'une valeur codée en dur.
 */

import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, loadEnv } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig(({ mode }) => {
  // Charge les variables d'environnement (fichiers .env*) pour ce mode.
  // `process.cwd()` est disponible : ce fichier s'exécute dans Node, pas dans
  // le navigateur (la règle ESLint `no-undef` est désactivée localement).
  // eslint-disable-next-line no-undef
  const env = loadEnv(mode, process.cwd(), '')
  const apiBaseUrl = env.VITE_API_BASE_URL || 'http://localhost:8000/api'

  // Origine de l'API (sans le chemin), utilisée pour les règles de cache Workbox.
  let apiOrigin = 'http://localhost:8000'
  try {
    apiOrigin = new URL(apiBaseUrl).origin
  } catch {
    // URL relative : le cache runtime ciblera le même hôte que l'application.
    apiOrigin = ''
  }

  return {
    plugins: [
      vue(),

      VitePWA({
        // --- Généralités ---------------------------------------------------
        registerType: 'autoUpdate',
        // Le Service Worker est actif dès le premier chargement en production.
        injectRegister: 'auto',
        // Active la PWA aussi pendant `vite dev` (pratique pour tester hors-ligne).
        devOptions: {
          enabled: false,
          type: 'module',
        },

        // --- Manifeste web -------------------------------------------------
        // Icônes, nom et couleurs exigés par le cahier des charges (F4).
        manifest: {
          name: 'GeoNearby — Services de proximité',
          short_name: 'GeoNearby',
          description:
            'Localisez instantanément les services de proximité autour de vous : ' +
            'pharmacies, hôtels, restaurants, garages… et gérez vos points favoris.',
          lang: 'fr',
          dir: 'ltr',
          start_url: '/',
          scope: '/',
          display: 'standalone',
          orientation: 'portrait-primary',
          background_color: '#ffffff',
          theme_color: '#0f2540',
          categories: ['navigation', 'travel', 'utilities'],
          icons: [
            {
              src: 'icons/icon-192x192.png',
              sizes: '192x192',
              type: 'image/png',
              purpose: 'any',
            },
            {
              src: 'icons/icon-512x512.png',
              sizes: '512x512',
              type: 'image/png',
              purpose: 'any',
            },
            {
              // Icône « maskable » : indispensable pour Android (safe zone).
              src: 'icons/icon-maskable-512x512.png',
              sizes: '512x512',
              type: 'image/png',
              purpose: 'maskable',
            },
            {
              src: 'icons/favicon.svg',
              sizes: 'any',
              type: 'image/svg+xml',
              purpose: 'any',
            },
          ],
          shortcuts: [
            {
              name: 'Autour de moi',
              short_name: 'Autour de moi',
              description: 'Ouvrir la carte et rechercher les services à proximité',
              url: '/?action=nearby',
              icons: [{ src: 'icons/icon-192x192.png', sizes: '192x192' }],
            },
            {
              name: 'Je me gare ici',
              short_name: 'Je me gare',
              description: 'Enregistrer l’endroit où je suis garé',
              url: '/?park=1',
              icons: [{ src: 'icons/icon-192x192.png', sizes: '192x192' }],
            },
            {
              name: 'Mes lieux',
              short_name: 'Mes lieux',
              description: 'Retrouver mes lieux et mon historique',
              url: '/favorites',
              icons: [{ src: 'icons/icon-192x192.png', sizes: '192x192' }],
            },
          ],
        },

        // --- Workbox : precache + runtime caching --------------------------
        workbox: {
          // App shell : tout le build est précaché pour un démarrage hors-ligne.
          globPatterns: ['**/*.{js,css,html,ico,png,svg,woff,woff2}'],
          // Les gros médias ne sont pas précachés (limite Workbox de 2 Mio).
          globIgnores: ['**/icons/icon-512x512.png'],

          // Une nouvelle version prend la main immédiatement.
          skipWaiting: true,
          clientsClaim: true,
          cleanupOutdatedCaches: true,

          // Navigation : toute route inconnue retombe sur l'app shell (SPA).
          navigateFallback: '/index.html',
          navigateFallbackDenylist: [
            // Ne jamais intercepter l'admin Django ni les fichiers statiques.
            /^\/admin/,
            /^\/api/,
            /^\/static/,
            /^\/media/,
          ],

          runtimeCaching: [
            // --- 1. Tuiles OpenStreetMap : StaleWhileRevalidate -------------
            // Les zones déjà consultées restent visibles hors-ligne ; les
            // tuiles sont rafraîchies en arrière-plan au fil de la navigation.
            {
              urlPattern: /^https:\/\/[abc]?\.?tile\.openstreetmap\.org\/.*\.(png|jpg|jpeg|webp)$/i,
              handler: 'StaleWhileRevalidate',
              options: {
                cacheName: 'osm-tiles',
                expiration: {
                  // ~2 semaines de navigation : suffisant et borné.
                  maxEntries: 3000,
                  maxAgeSeconds: 60 * 60 * 24 * 14,
                  // Purge les anciennes tuiles en priorité.
                  purgeOnQuotaError: true,
                },
                cacheableResponse: {
                  // OSM renvoie parfois 404 sur des tuiles vides : on ne les garde pas.
                  statuses: [0, 200],
                },
              },
            },

            // --- 2. Fonds de carte alternatifs (OpenFreeMap, Carto...) ------
            {
              urlPattern: /^https:\/\/.*\.(basemaps\.cartocdn\.com|openfreemap\.org)\/.*/i,
              handler: 'StaleWhileRevalidate',
              options: {
                cacheName: 'map-tiles-alternate',
                expiration: { maxEntries: 1500, maxAgeSeconds: 60 * 60 * 24 * 7 },
                cacheableResponse: { statuses: [0, 200] },
              },
            },

            // --- 3. API : NetworkFirst avec cache de secours ----------------
            // Les données fraîches sont prioritaires ; en cas de coupure réseau
            // on sert la dernière réponse connue (mode hors-ligne partiel, F4).
            {
              urlPattern: ({ url }) =>
                url.pathname.startsWith('/api/') ||
                (apiOrigin !== '' && url.origin === apiOrigin && url.pathname.startsWith('/api/')),
              handler: 'NetworkFirst',
              method: 'GET',
              options: {
                cacheName: 'geonearby-api',
                networkTimeoutSeconds: 5,
                expiration: {
                  maxEntries: 300,
                  // 24 h : au-delà, une liste de services n'est plus fiable.
                  maxAgeSeconds: 60 * 60 * 24,
                  purgeOnQuotaError: true,
                },
                cacheableResponse: { statuses: [200] },
                backgroundSync: {
                  name: 'geonearby-api-queue',
                  options: { maxRetentionTime: 24 * 60 },
                },
              },
            },

            // --- 4. Icônes et polices : CacheFirst --------------------------
            {
              urlPattern: /\.(?:woff2?|eot|ttf|otf|svg|png|jpg|jpeg|gif|webp)$/i,
              handler: 'CacheFirst',
              options: {
                cacheName: 'static-assets',
                expiration: { maxEntries: 400, maxAgeSeconds: 60 * 60 * 24 * 30 },
                cacheableResponse: { statuses: [0, 200] },
              },
            },

            // --- 5. Google Fonts (si activé) --------------------------------
            {
              urlPattern: /^https:\/\/fonts\.(googleapis|gstatic)\.com\/.*/i,
              handler: 'CacheFirst',
              options: {
                cacheName: 'google-fonts',
                expiration: { maxEntries: 30, maxAgeSeconds: 60 * 60 * 24 * 365 },
                cacheableResponse: { statuses: [0, 200] },
              },
            },
          ],
        },
      }),
    ],

    // --- Résolution des chemins -------------------------------------------
    resolve: {
      alias: {
        // Import `@/...` depuis src/, plus lisible que des chemins relatifs.
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },

    // --- Serveur de développement -----------------------------------------
    server: {
      host: true,
      port: Number(env.VITE_DEV_PORT || 5173),
      // Proxy optionnel : permet d'appeler /api sans CORS en développement.
      proxy: env.VITE_DEV_PROXY === 'true'
        ? {
            '/api': {
              target: env.VITE_DEV_PROXY_TARGET || 'http://localhost:8000',
              changeOrigin: true,
              secure: false,
            },
          }
        : undefined,
    },

    // --- Build de production ----------------------------------------------
    build: {
      outDir: 'dist',
      sourcemap: env.VITE_BUILD_SOURCEMAP === 'true',
      // Les chunks > 500 ko sont isolés (Leaflet est volumineux).
      chunkSizeWarningLimit: 900,
      rollupOptions: {
        output: {
          // Découpage manuel : Leaflet et Bootstrap changent rarement,
          // les garder dans des chunks séparés améliore le cache navigateur.
          manualChunks: {
            leaflet: ['leaflet'],
            vendor: ['vue', 'vue-router', 'pinia', 'axios'],
            // `bootstrap-icons` n'a pas de point d'entrée JS : on ne liste que
            // les modules réellement importables en JavaScript.
            ui: ['bootstrap'],
          },
        },
      },
    },
  }
})
