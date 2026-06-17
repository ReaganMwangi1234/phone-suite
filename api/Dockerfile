# FastAPI service image, uv-managed.
FROM python:3.13-slim

# uv from the official distroless image.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# Install dependencies first for better layer caching.
COPY pyproject.toml ./
COPY core ./core
COPY api ./api
COPY cli ./cli
COPY README.md ./

RUN uv sync --no-dev

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
