# The web container (T26): the built frontend, served by Caddy, which also proxies the API and gets the HTTPS
# certificate. Build context: project/frontend. The Caddyfile is mounted at run time (docker-compose.prod.yml).
FROM docker.io/library/node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM docker.io/library/caddy:2-alpine
COPY --from=build /src/dist /srv
