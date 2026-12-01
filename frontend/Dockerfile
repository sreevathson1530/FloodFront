# Build the website, then serve it with nginx, which also forwards /api and /ws to the backend.
# Debian-based Node (not Alpine): TypeScript 7 and Vite ship native binaries built for glibc.
FROM node:22-slim AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY nginx/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /src/dist /usr/share/nginx/html
