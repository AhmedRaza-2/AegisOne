# AegisOne landing / portal - production image.
# Before 2026-11-14 this image ran `vite` (the DEVELOPMENT server) on 0.0.0.0: it served source files and module
# graphs and is not hardened for the internet. Now: build once, then serve only the static files with an unprivileged
# nginx, security headers and SPA routing.

# ── build stage ─────────────────────────────────────────────────────────────────────────────────────────────
FROM node:20-slim AS build
WORKDIR /app/frontend/landing
COPY frontend/landing/package.json frontend/landing/package-lock.json* ./
RUN npm ci --legacy-peer-deps
COPY frontend/landing/ .
COPY frontend/shared-assistant/ ../shared-assistant/

ARG VITE_ASSISTANT_ENABLED=false
ARG VITE_ASSISTANT_VOICE_ENABLED=false
ARG VITE_ASSISTANT_API_URL=
# Public values only (the Supabase anon / publishable key is public by design; vite.config.ts refuses secret keys)
ARG VITE_SUPABASE_URL=
ARG VITE_SUPABASE_ANON_KEY=
ENV VITE_ASSISTANT_ENABLED=$VITE_ASSISTANT_ENABLED VITE_ASSISTANT_VOICE_ENABLED=$VITE_ASSISTANT_VOICE_ENABLED \
    VITE_ASSISTANT_API_URL=$VITE_ASSISTANT_API_URL VITE_SUPABASE_URL=$VITE_SUPABASE_URL VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY
RUN npm run build

# ── serve stage ─────────────────────────────────────────────────────────────────────────────────────────────
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY frontend/landing/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/landing/dist /usr/share/nginx/html
EXPOSE 3000
USER 101
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1:3000/ >/dev/null || exit 1
