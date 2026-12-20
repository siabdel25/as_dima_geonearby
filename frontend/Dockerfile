# ---------------------------------------------------------------------------
# GeoNearby — image frontend (build Vite + service statique via nginx)
# ---------------------------------------------------------------------------
# Construction en deux étapes : Node pour compiler la PWA, nginx pour servir
# les fichiers statiques (léger et rapide).
# ---------------------------------------------------------------------------

# --- Étape 1 : build ---------------------------------------------------------
FROM node:20-alpine AS builder

WORKDIR /app

# Dépendances d'abord (cache de couches).
COPY package*.json ./
# `npm ci` suppose un package-lock.json ; à défaut on retombe sur `npm install`.
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# Code source puis build de production (génère dist/ + Service Worker).
COPY . .

# L'URL de l'API est injectée au moment du build : elle est compilée dans le
# bundle par Vite. Elle peut donc différer selon l'environnement de déploiement.
ARG VITE_API_BASE_URL=http://localhost:8000/api
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN npm run build

# --- Étape 2 : service -------------------------------------------------------
FROM nginx:1.27-alpine AS runtime

# Configuration nginx adaptée à une SPA + PWA.
COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

# Sonde de disponibilité : interroge l'endpoint dédié /healthz exposé par
# nginx.conf (réponse 200 sans accès disque). `wget` est fourni par busybox
# dans l'image alpine.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1

CMD ["nginx", "-g", "daemon off;"]
