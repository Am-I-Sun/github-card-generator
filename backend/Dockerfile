# ── Backend Dockerfile ────────────────────────────────────────────────────────
# Uses uv for fast, reproducible dependency installation.
# Targets Python 3.12-slim for a lean production image.
# ─────────────────────────────────────────────────────────────────────────────

# ── Stage 1: dependency installer ────────────────────────────────────────────
FROM python:3.12-slim AS builder

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Copy dependency spec first (layer-cache friendly)
COPY requirements.txt .

# Create a virtual environment and install deps with uv
RUN uv venv /app/.venv && \
    uv pip install --python /app/.venv/bin/python \
                   --no-cache \
                   -r requirements.txt

# ── Stage 2: runtime image ────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

WORKDIR /app

# Copy the pre-built venv from builder
COPY --from=builder /app/.venv /app/.venv

# Copy application source
COPY . .

# Ensure the venv's binaries take priority
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Cloud Run injects PORT at runtime; default to 8000 for local use
ENV PORT=8000
EXPOSE 8000

CMD ["python", "main.py"]
