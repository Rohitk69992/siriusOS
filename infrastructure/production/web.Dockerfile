FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS build
WORKDIR /build
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN SIRIUSOS_WORKSPACE_MODE=server npm run build

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN chown -R 10001:10001 /data /config
COPY --from=build /build/dist /srv
COPY --chmod=0444 infrastructure/production/Caddyfile /etc/caddy/Caddyfile
USER 10001:10001
