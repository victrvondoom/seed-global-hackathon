# One image: the built web app served by the API, which also hosts the MCP endpoint at /mcp.
# REGISTRY lets you pull the same official images from a mirror, e.g. public.ecr.aws/docker/library/
ARG REGISTRY=
FROM ${REGISTRY}node:22-alpine AS web
WORKDIR /web
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml ./
# Optional build secret "ca": extra CA bundle for builds behind a TLS-inspecting proxy. Never stored in a layer.
RUN --mount=type=secret,id=ca,required=false NODE_EXTRA_CA_CERTS=$([ -f /run/secrets/ca ] && echo /run/secrets/ca) \
    pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM ${REGISTRY}python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    WAYPOINT_STATIC_DIR=/app/web WAYPOINT_DATABASE_URL=sqlite:////data/waypoint.db
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN --mount=type=secret,id=ca,required=false PIP_CERT=$([ -f /run/secrets/ca ] && echo /run/secrets/ca) \
    pip install --no-cache-dir . && useradd --create-home --uid 10001 waypoint && mkdir -p /data && chown waypoint /data
COPY --from=web /web/dist ./web
USER waypoint
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
