# Dev image: Python 3.12, Pandoc, LibreOffice Writer (PDF export, T28) and the locked dependencies. T26 builds the
# production image.
FROM docker.io/library/python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends pandoc libreoffice-writer-nogui libreoffice-math-nogui fonts-liberation2 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.12.6 /uv /uvx /bin/

# The venv lives outside /app so the source bind mount in docker-compose.yml doesn't hide it.
ENV UV_PROJECT_ENVIRONMENT=/venv \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# Download the embedding model now, so the worker's first embed_question doesn't stall on it (A1).
# Keep the default in step with EMBEDDING_MODEL in app/config.py.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
ENV FASTEMBED_CACHE_PATH=/models/fastembed
RUN python -c "import sys; from fastembed import TextEmbedding; TextEmbedding(sys.argv[1])" \
    "$EMBEDDING_MODEL"

COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
