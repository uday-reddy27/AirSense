# ==================================================
# STAGE 1: BUILD THE REACT APPLICATION
# ==================================================

FROM node:22-bookworm-slim AS builder

WORKDIR /app

COPY package.json package-lock.json ./

RUN npm ci --include=dev

COPY . .

# All API requests use the same origin.
# Nginx will proxy /api to FastAPI.

ENV VITE_API_BASE=""

RUN npm run build


# ==================================================
# STAGE 2: NGINX PRODUCTION SERVER
# ==================================================

FROM nginx/nginx-unprivileged:stable-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 8080