# ============================================================================
# Multi-stage Dockerfile for TradingAgents
# Stage 1: builder   — Installs deps with uv, produces /app/.venv
# Stage 2: runtime   — Minimal image with only runtime deps + app code
# ============================================================================

# ============================================================================
# Stage 1: Builder — Install build tools and Python dependencies
# ============================================================================
FROM python:3.13-slim AS builder

WORKDIR /app

# Install build dependencies (gcc, g++ needed for pandas/numpy/backtrader C extensions)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy uv binary from the official uv image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy manifest files first (better layer caching)
# Changes to pyproject.toml or uv.lock invalidate the uv sync layer below
COPY pyproject.toml uv.lock README.md ./

# Install dependencies only (not the project itself) for layer caching
# --frozen: refuse to update uv.lock; fail if out of sync with pyproject.toml
# --no-dev: skip dev-only dependencies
# --no-cache: don't write uv download cache to the image layer
# --no-install-project: install deps only; project source isn't available yet
RUN uv sync --frozen --no-dev --no-cache --no-install-project

# Copy application source code (most frequently changed layers)
COPY tradingagents/ tradingagents/
COPY cli/ cli/

# Now install the project itself (uses the already-installed deps)
RUN uv sync --frozen --no-dev --no-cache

# ============================================================================
# Stage 2: Runtime — Minimal image for production
# ============================================================================
FROM python:3.13-slim AS runtime

WORKDIR /app

# Install only runtime OS dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy uv binary (needed for potential runtime operations)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy the pre-built virtual environment from builder stage
COPY --from=builder /app/.venv /app/.venv

# Copy application source code
COPY tradingagents/ tradingagents/
COPY cli/ cli/

# Set PATH to prioritize the virtual environment and ensure UTF-8 locale
ENV PATH="/app/.venv/bin:$PATH" \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONIOENCODING=utf-8

# Pre-create volume mount points
RUN mkdir -p results reports tradingagents/dataflows/data_cache

# Default command: start the interactive CLI
CMD ["tradingagents"]
