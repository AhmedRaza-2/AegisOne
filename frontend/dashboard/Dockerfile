# AegisOne dashboard (Next.js 15). Multi-stage: build with dev dependencies, run with production dependencies only,
# as the unprivileged `node` user. Node 20 LTS (Node 18 is end-of-life and below Next.js 15's minimum).

FROM node:20-alpine AS build
WORKDIR /app/frontend/dashboard
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/dashboard/package.json frontend/dashboard/package-lock.json* ./
RUN npm ci --legacy-peer-deps
COPY frontend/dashboard/ .
RUN npm run build && npm prune --omit=dev --legacy-peer-deps

FROM node:20-alpine
WORKDIR /app/frontend/dashboard
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /app/frontend/dashboard/package.json ./
COPY --from=build --chown=node:node /app/frontend/dashboard/node_modules ./node_modules
COPY --from=build --chown=node:node /app/frontend/dashboard/.next ./.next
COPY --from=build --chown=node:node /app/frontend/dashboard/public ./public
COPY --from=build --chown=node:node /app/frontend/dashboard/next.config.js ./
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO- http://127.0.0.1:3000/login >/dev/null || exit 1
CMD ["node_modules/.bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
