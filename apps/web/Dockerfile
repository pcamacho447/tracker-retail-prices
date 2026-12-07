FROM node:22-bookworm-slim AS builder

WORKDIR /app

COPY contracts/openapi /app/contracts/openapi
COPY apps/web/package*.json /app/apps/web/
WORKDIR /app/apps/web
RUN npm ci

COPY apps/web /app/apps/web
RUN npm run gen:types && npm run build

FROM nginx:1.27-alpine

COPY --from=builder /app/apps/web/dist /usr/share/nginx/html
COPY ops/serving/nginx.conf /etc/nginx/nginx.conf

EXPOSE 8080
