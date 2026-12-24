FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_BASE=/
ENV VITE_BASE=$VITE_BASE
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONDONTWRITEBYTECODE=1 STEAMX_DATA_DIR=/data PATH=/app/.venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache
COPY backend/ backend/
RUN uv sync --frozen --no-dev --no-cache
COPY --from=web /web/dist frontend/dist
RUN useradd --uid 10001 --no-create-home steamx && install -d -o steamx -g steamx -m 700 /data
USER steamx
VOLUME /data
EXPOSE 8890
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --start-interval=1s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8890/api/me', timeout=4)"]
CMD ["steamx", "serve", "--host", "0.0.0.0"]
