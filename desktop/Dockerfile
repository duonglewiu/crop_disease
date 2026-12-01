# ==============================================================================
# Multi-stage Dockerfile cho Giao diện Web (React 18 + Vite + Nginx)
# Bỏ qua cài nhị phân Electron/SQLite native vì container chỉ đóng gói giao diện Web
# ==============================================================================

# --- Stage 1: Build giao diện React + TypeScript ---
FROM node:20-slim AS builder

WORKDIR /app

ENV ELECTRON_SKIP_BINARY_DOWNLOAD=1 \
    CI=true

COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

COPY tsconfig.json vite.config.ts ./
COPY src ./src

# Mặc định dùng đường dẫn tương đối /api/v1 để Nginx proxy nội bộ sang rag-backend:8000 (không lỗi CORS)
ARG VITE_API_BASE_URL=/api/v1
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN npm run build

# --- Stage 2: Phục vụ SPA siêu nhẹ bằng Nginx (~45 MB) ---
FROM nginx:1.27-alpine AS runner

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist/renderer /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=5s \
    CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
