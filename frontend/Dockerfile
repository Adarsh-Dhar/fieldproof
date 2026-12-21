# FieldProof frontend — Vite/React build served by nginx.
# Build context is frontend/:  docker build -t fieldproof-web frontend/
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci || npm install
COPY . .
# VITE_API_URL is baked at build time; leave unset to use same-origin /api,
# which nginx proxies to the backend service.
ARG VITE_API_URL=
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
