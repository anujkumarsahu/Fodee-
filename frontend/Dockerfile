# Build context is the repository root (see docker-compose.yml).
FROM node:20-alpine AS build
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ .
ARG VITE_ENABLE_SIMULATOR=false
ENV VITE_ENABLE_SIMULATOR=$VITE_ENABLE_SIMULATOR
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY deploy/proxy.inc /etc/nginx/conf.d/proxy.inc
