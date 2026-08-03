FROM python:3.13-slim AS base
WORKDIR /app

# Install uv for fast dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Install dependencies first for layer caching
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Copy source code
COPY src/ src/

# Default to BFF server
ENV TEMPORAL_HOST=temporal:7233
EXPOSE 8000

RUN useradd -m -r appuser
USER appuser

CMD ["uv", "run", "uvicorn", "src.shared.server:app", "--host", "0.0.0.0", "--port", "8000"]
