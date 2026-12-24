# Build the static web application from the same revision as the API.
FROM node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS web
WORKDIR /src
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN npm install -g pnpm@12.25.1 && pnpm install --frozen-lockfile
COPY tsconfig.json .oxlintrc.json ./
COPY personascore ./personascore
RUN pnpm run build

FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
WORKDIR /app
ENV RUNTIME_ENVIRONMENT=cloud PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1
# The slim image ships the standard library without bytecode, so every cold start would compile it again.
RUN python -m compileall -q -j 0 /usr/local/lib/python3.13 && test -f /usr/local/lib/python3.13/asyncio/__pycache__/__init__.cpython-313.pyc

FROM base AS build
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock LICENSE ./

FROM build AS wheel
COPY personascore ./personascore
RUN uv build --wheel --out-dir /wheel

FROM build AS app-deps
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY --from=wheel /wheel /wheel
# Prime bytecode for modules used at startup and fail the build if isolated dependencies are incomplete.
RUN uv pip install --no-deps /wheel/*.whl && env -u PYTHONDONTWRITEBYTECODE PUBLIC_ORIGIN=https://build.invalid python -c 'import sys; from personascore.general.backend.api.app import app; assert "anthropic" not in sys.modules; from personascore.general.backend.worker import main'

FROM base AS worker
RUN install -d -o 65532 -g 65532 /var/lib/personascore/files
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -r /var/lib/apt/lists/*
COPY --from=app-deps /app/.venv /app/.venv
USER 65532:65532
CMD ["python", "-m", "personascore.general.backend.worker", "--sweep"]

FROM base AS document-renderer
COPY --from=app-deps /app/.venv /app/.venv
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -r /var/lib/apt/lists/*
USER 65532:65532
CMD ["sh", "-c", "exec uvicorn personascore.sites.backend.document_service:app --host 0.0.0.0 --port \"${PORT:-8080}\""]

FROM worker AS runtime
COPY --from=web /src/dist ./dist
ENV STATIC_DIR=/app/dist
CMD ["sh", "-c", "echo 'API process entry'; python -m personascore.general.backend.prefetch; exec uvicorn personascore.general.backend.api.app:app --host 0.0.0.0 --port \"${PORT:-8080}\""]

FROM build AS capture-deps
RUN uv sync --locked --only-group capture --no-install-project --no-cache
COPY --from=wheel /wheel /wheel
RUN uv pip install --no-deps /wheel/*.whl && env -u PYTHONDONTWRITEBYTECODE python -c "from personascore.sites.backend.capture_service import app"

FROM base AS capture
COPY --from=capture-deps /app/.venv /app/.venv
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && playwright install --only-shell --with-deps chromium && chmod -R a+rX /ms-playwright && rm -r /var/lib/apt/lists/*
USER 65532:65532
CMD ["sh", "-c", "exec uvicorn personascore.sites.backend.capture_service:app --host 0.0.0.0 --port \"${PORT:-8080}\""]
