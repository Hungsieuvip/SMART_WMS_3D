# ==============================================================================
# Stage 1: Vite + TypeScript Production Build
# ==============================================================================
FROM node:22-alpine AS builder

WORKDIR /build

COPY package.json package-lock.json ./
RUN npm ci

COPY index.html tsconfig.json vite.config.ts tailwind.config.js postcss.config.js ./
COPY src ./src

RUN npm run build

# ==============================================================================
# Stage 2: Nginx Static SPA + Reverse Proxy (/api, /ws)
# ==============================================================================
FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /build/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-qO-", "http://127.0.0.1/nginx-health"]

CMD ["nginx", "-g", "daemon off;"]

