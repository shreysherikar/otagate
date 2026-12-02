# Multi-target build: Node frontend bundle + Python 3.12 slim runtime.
# Status: UNTESTED in current workspace (Docker daemon unavailable on build host); run python scripts/docker_smoke.py where Docker Engine is running.
FROM node:22-slim AS web-builder

WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system otagate \
    && useradd --system --gid otagate --create-home --home-dir /home/otagate otagate

WORKDIR /app
RUN git config --system --add safe.directory /app

COPY . /app
COPY --from=web-builder /src/web/dist /app/web/dist
COPY --from=web-builder /src/web/dist /app/src/otagate/web_dist

RUN set -eu; \
    rel_count="$(git for-each-ref --format='%(refname:short)' refs/heads/release refs/remotes/origin/release | sed 's#^origin/##' | sort -u | wc -l)"; \
    tag_ok="$(git rev-parse --verify --quiet 'refs/tags/baseline^{commit}' >/dev/null && echo 1 || echo 0)"; \
    echo "release_count=${rel_count} baseline_tag=${tag_ok}"; \
    [ "${rel_count}" -eq 39 ] && [ "${tag_ok}" -eq 1 ]

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir . -c constraints.txt

RUN chown -R otagate:otagate /app

USER otagate

# Pre-warm Numba compile cache via doctor and Tier-0 gate as the runtime user
RUN otagate doctor --repo /app \
    && otagate gate --base baseline --head release/r00-refactor --seed 1 --evidence-dir /tmp/warmup_ev --repo /app \
    && rm -rf /tmp/warmup_ev

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["otagate", "serve", "--host", "0.0.0.0", "--port", "8000", "--repo", "/app"]
