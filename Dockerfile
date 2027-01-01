# The web app is built first; only its finished files go into the final image.
FROM node:22-slim AS web
WORKDIR /web
RUN npm install --global pnpm@11
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web ./
RUN pnpm build

FROM python:3.12-slim
WORKDIR /app

# Production mode refuses to start with the built-in secrets. Override it with
# ENVIRONMENT=development only for a container that nobody else can reach.
#
# The free Render plan has little memory. The ranking model adds about 120 MB,
# and keyword matching can push the right brochure page out of the results.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH="/app" \
    ENVIRONMENT=production \
    ENABLE_RERANKING=false \
    ENABLE_HYBRID_SEARCH=false

COPY pyproject.toml README.md ./
COPY api ./api
RUN pip install --no-cache-dir -e .

COPY data ./data
COPY --from=web /web/dist ./web/dist

EXPOSE 8000

# One process serves the API, the staff portal (/) and the student chat (/demo).
# The proxy in front (Render, Caddy) passes on the visitor's address.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
