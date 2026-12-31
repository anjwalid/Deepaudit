FROM node:20-slim AS builder

WORKDIR /app

# Certificats du réseau de l'entreprise, s'il y en a. La vérification TLS reste active.
COPY certs/ /certs/
RUN cat /certs/*.crt > /etc/entreprise.pem 2>/dev/null || true
ENV NODE_EXTRA_CA_CERTS=/etc/entreprise.pem

ARG npm_config_registry=https://registry.npmmirror.com
RUN npm install --global pnpm@9.15.9

COPY package.json pnpm-lock.yaml ./
RUN --mount=type=cache,target=/pnpm/store \
    pnpm install --frozen-lockfile --store-dir=/pnpm/store

COPY . .
RUN pnpm build

FROM nginx:alpine
COPY certs/ /certs/
RUN cat /certs/*.crt >> /etc/ssl/certs/ca-certificates.crt 2>/dev/null || true; rm -rf /certs
RUN apk add --no-cache jq

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 docker-entrypoint.sh /docker-entrypoint.sh

EXPOSE 80

ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["nginx", "-g", "daemon off;"]
