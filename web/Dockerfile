FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
# The bill's UPI QR settings are build-time (Vite inlines VITE_* variables).
ARG VITE_UPI_VPA=
ARG VITE_SHOP_NAME=OrderSuno
ENV VITE_UPI_VPA=${VITE_UPI_VPA} VITE_SHOP_NAME=${VITE_SHOP_NAME}
RUN npm run build

# nginx serves the app and forwards /api and /ws to the backend, so the
# browser sees one origin (no CORS, and the mic works on http://localhost).
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 3000
