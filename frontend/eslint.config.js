/**
 * Configuration ESLint (flat config) du frontend GeoNearby.
 *
 * Applique les règles recommandées pour Vue 3 + JavaScript moderne.
 */

import js from '@eslint/js'
import pluginVue from 'eslint-plugin-vue'

export default [
  // Fichiers ignorés (build, dépendances).
  {
    ignores: ['dist/**', 'dev-dist/**', 'node_modules/**', '*.min.js'],
  },

  // Règles JavaScript recommandées.
  js.configs.recommended,

  // Règles Vue 3.
  ...pluginVue.configs['flat/recommended'],

  // Ajustements projet.
  {
    files: ['**/*.{js,vue}'],
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: 'module',
      globals: {
        // Environnement navigateur.
        window: 'readonly',
        document: 'readonly',
        navigator: 'readonly',
        console: 'readonly',
        localStorage: 'readonly',
        fetch: 'readonly',
        URL: 'readonly',
        setTimeout: 'readonly',
        clearTimeout: 'readonly',
      },
    },
    rules: {
      // Les composants à un seul mot sont autorisés (App, MapView...).
      'vue/multi-word-component-names': 'off',
      // Autorise les prop `v-model` multiples et les attributs longs.
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-self-closing': 'off',
      // Signale les variables inutilisées sans bloquer sur les args de callback.
      'no-unused-vars': ['warn', { argsIgnorePattern: '^_' }],
      // Les console.warn/error sont utiles en production pour le diagnostic.
      'no-console': ['warn', { allow: ['warn', 'error', 'info'] }],
    },
  },
]
