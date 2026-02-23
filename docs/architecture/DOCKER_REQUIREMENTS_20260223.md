# Docker Requirements — TradingAgents

**Updated**: 2026-02-23
**Category**: Architecture

---

## 1. Problem Statement

Currently, running TradingAgents requires:

1. Installing Conda
2. Creating the `tradingagents` environment with `conda create -n tradingagents python=3.13`
3. Running `pip install -r requirements.txt` inside the environment
4. Manually managing `.env` with API keys
5. Ensuring the correct Python version is active on every machine

The goal is to replace all of the above with `docker compose run --rm app` — one command, fully reproducible, no local Python or Conda required.

---

## 2. Scope (Phase 1)

| In Scope | Out of Scope |
|----------|-------------|
| Containerise the CLI app (`cli/main.py`) | Web terminal / browser access |
| Replace conda + pip with Docker + uv | Running Ollama inside Docker |
| Connect Docker container to Ollama running on the host | Multi-user isolation |
| Persist stock data cache and results via Docker volumes | GPU passthrough |
| Load runtime config from `.env` | CI/CD pipeline |

**Ollama strategy decision**: Ollama is the primary LLM provider for both analysis and Thai translation. It will remain running on the host machine and is not containerised. The Docker container connects to it via `host.docker.internal:11434`. See Section 3.7 for full rationale.

---

## 3. Current Environment Inventory

### 3.1 How the environment is set up today

| Step | Command | Notes |
|------|---------|-------|
| Create env | `conda create -n tradingagents python=3.13` | README specifies Python 3.13 |
| Activate | `conda activate tradingagents` | |
| Install deps | `pip install -r requirements.txt` | unpinned; non-reproducible |
| Run | `python -m cli.main` or `tradingagents` | |

`requirements.txt` lists packages **without version pins** (e.g., `pandas`, `yfinance`). This means two machines running `pip install -r requirements.txt` on different days can get different versions.

`pyproject.toml` declares minimum versions (`pandas>=2.3.0`, etc.). `uv.lock` locks the full dependency tree to exact versions — this is the source of truth for reproducible installs.

### 3.2 Dependency files comparison

| File | Versions | Reproducible | Used by |
|------|----------|-------------|---------|
| `requirements.txt` | Unpinned | No | Original README install |
| `pyproject.toml` | Minimum bounds | Partial | Package metadata, `pip install -e .` |
| `uv.lock` | Exact, full tree | **Yes** | `uv sync` |

Docker will use `uv sync --frozen` from `uv.lock`. This guarantees bit-for-bit identical dependency versions on every build.

### 3.3 Python version

README specifies `python=3.13`. Docker base image: `python:3.13-slim`.

`pyproject.toml` declares `requires-python = ">=3.10"`. Using 3.13 aligns with the documented setup and is the safest choice.

### 3.4 Packages that require a C compiler at build time

The following packages compile C extensions during `pip`/`uv` install and need `gcc` + `g++` in the build environment:

| Package | Why C is needed |
|---------|----------------|
| `pandas` | C extensions for performance |
| `numpy` | (transitive) C/Fortran extensions |
| `stockstats` | Depends on numpy/pandas C extensions |
| `backtrader` | C extensions |

The runtime container does **not** need the compiler after packages are installed. A multi-stage build separates the build and runtime layers.

### 3.5 Notable dependency: `chainlit`

`chainlit>=2.5.5` is listed in both `requirements.txt` and `pyproject.toml` but is **not imported or used anywhere in `cli/`**. It is a full web framework with heavy transitive dependencies.

**Impact on Docker**: Significantly increases build time and image size.

**Recommendation**: Remove `chainlit` from `pyproject.toml` and `requirements.txt` before building the Docker image. This is a separate cleanup task and not a blocker.

### 3.6 Environment variables

All secrets and runtime overrides are loaded from a `.env` file. `.env` is in `.gitignore` and must never be baked into the image.

The current primary use case is **Ollama only** — cloud provider keys are not actively used. The table below reflects this priority.

| Variable | Required | Used by | Notes |
|----------|----------|---------|-------|
| `OLLAMA_HOST` | **Yes** | `llm_clients/`, `cli/translate.py` | Points to host Ollama; see Section 3.7 |
| `TRADINGAGENTS_RESULTS_DIR` | No, default `/app/results` | `default_config.py` | |
| `OPENAI_API_KEY` | No (not currently used) | `llm_clients/` | Cloud fallback |
| `GOOGLE_API_KEY` | No (not currently used) | `llm_clients/` | Cloud fallback |
| `ANTHROPIC_API_KEY` | No (not currently used) | `llm_clients/` | Cloud fallback |
| `XAI_API_KEY` | No (not currently used) | `llm_clients/` | Cloud fallback |
| `OPENROUTER_API_KEY` | No (not currently used) | `llm_clients/` | Cloud fallback |
| `ALPHA_VANTAGE_API_KEY` | No | `dataflows/` | Only if using Alpha Vantage data vendor |

### 3.7 Ollama as primary LLM provider

Ollama runs on the host machine and serves all LLM inference — both the multi-agent analysis pipeline and the Thai translation step. No cloud provider is currently active.

**Connectivity decision: host bridge (not sidecar container)**

Two options were considered:

| Option | Description | Chosen? |
|--------|-------------|---------|
| A — Host bridge | Ollama stays on host; container connects via `host.docker.internal:11434` | **Yes** |
| B — Sidecar container | Ollama runs as a Docker service alongside `app` | No |

Option A was chosen because:
- Ollama is already installed and running on the host with models pulled
- GPU access works without any Docker configuration
- Models (~16 GB each) do not need to be re-downloaded into a Docker volume
- Adding Ollama as a Docker service requires `nvidia-container-toolkit`, GPU passthrough config, and a health-check dependency chain — significant complexity for no benefit

**Linux-specific requirement**: `host.docker.internal` resolves automatically on Docker Desktop (Mac/Windows) but not on Linux. On Linux, `docker-compose.yml` must add:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

This maps `host.docker.internal` to the host's gateway IP inside the container network, making it equivalent to `localhost` from the host's perspective.

**`OLLAMA_HOST` environment variable**:

The container will read `OLLAMA_HOST` from `.env` and use it as the Ollama base URL. The value must always point to the host:

```ini
# .env
OLLAMA_HOST=http://host.docker.internal:11434
```

> **Pending code change (out of scope for Phase 1)**: `cli/translate.py` currently hardcodes `http://localhost:11434` as the default for `ollama_base_url`. When running inside Docker, `localhost` resolves to the container itself, not the host — so Thai translation will fail unless the code is updated to read `OLLAMA_HOST` from the environment. This must be fixed before Thai translation is used from Docker. See Section 10 for details.

### 3.8 Local data directories to persist

| Directory | Content | Size | Docker strategy |
|-----------|---------|------|-----------------|
| `tradingagents/dataflows/data_cache/` | yfinance CSV cache | Small (KB–MB) | Named volume |
| `results/` | Analysis report output | Grows over time | Named volume |

`models/` is **not** mounted into the container. Since Ollama runs on the host and manages its own model storage (`~/.ollama/`), the GGUF files in `models/` are only needed for host-side operations such as `ollama create`. The Docker container has no need to access them directly.

---

## 4. Files to Create

```
TradingAgents/
├── Dockerfile            ← new
├── docker-compose.yml    ← new
├── .dockerignore         ← new
└── .env.example          ← update: add OLLAMA_HOST
```

---

## 5. Dockerfile Requirements

### 5.1 Base image

`python:3.13-slim` (Debian bookworm-slim, official Python image).

| Choice | Reason |
|--------|--------|
| `python:3.13-slim` | Matches README `python=3.13`; slim keeps image small |
| Not Alpine | pandas, backtrader, numpy have no Alpine musl-compatible wheels; would require a full compile from source, significantly slower |
| Not `python:3.13` (full) | Full image is ~300 MB larger with no benefit at runtime |

### 5.2 Package installer: uv

Use [Astral's uv](https://github.com/astral-sh/uv) instead of pip. uv is a Rust-based package installer that is significantly faster than pip and supports `uv sync --frozen` for exact lockfile-based installs.

**Installation inside Docker:**

```dockerfile
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
```

This copies only the uv binary from the official image — no extra layers, no pip install step for uv itself.

**Install command:**

```dockerfile
RUN uv sync --frozen --no-dev --no-cache
```

| Flag | Purpose |
|------|---------|
| `--frozen` | Refuse to update `uv.lock`; fail if lock is out of sync with `pyproject.toml` |
| `--no-dev` | Skip dev-only dependencies (if any dev groups are added later) |
| `--no-cache` | Do not write uv's download cache to the image layer (keeps image smaller) |

`uv sync` installs into a virtual environment by default. In Docker the preferred location is `.venv` inside `/app`. The `PATH` must be updated to use this venv.

### 5.3 Multi-stage build

| Stage | Base | Purpose |
|-------|------|---------|
| `builder` | `python:3.13-slim` | Install gcc/g++, run `uv sync`, produce `/app/.venv` |
| `runtime` | `python:3.13-slim` | Copy only `.venv` + source; no compiler tools |

This avoids shipping gcc and build headers in the final image, reducing size by ~200–400 MB.

### 5.4 Build steps (builder stage)

1. Install OS build deps: `gcc g++ ca-certificates curl`
2. `COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv`
3. `COPY pyproject.toml uv.lock README.md ./` — manifest first (layer cache)
4. `RUN uv sync --frozen --no-dev --no-cache` — installs into `/app/.venv`
5. `COPY tradingagents/ cli/ ./` — source code last (most frequently changed)

### 5.5 Build steps (runtime stage)

1. Install only runtime OS deps: `ca-certificates curl`
2. `COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv`
3. Copy `.venv` from builder: `COPY --from=builder /app/.venv /app/.venv`
4. Copy source code: `COPY tradingagents/ cli/ ./`
5. Set `PATH` to include the venv: `ENV PATH="/app/.venv/bin:$PATH"`
6. Pre-create volume mount points: `RUN mkdir -p results tradingagents/dataflows/data_cache models`
7. `CMD ["tradingagents"]`

### 5.6 Layer caching strategy

```
Layer 1: apt-get install (changes rarely)
Layer 2: uv binary copy (changes only when uv version updates)
Layer 3: pyproject.toml + uv.lock copy (changes when deps change → triggers uv sync)
Layer 4: uv sync (expensive; cached unless pyproject.toml or uv.lock changes)
Layer 5: source code copy (cheap; most frequently changed)
```

Changing a Python file in `tradingagents/` or `cli/` only invalidates Layer 5 — the uv sync layer is reused.

### 5.7 Default CMD

```dockerfile
CMD ["tradingagents"]
```

Starts the interactive CLI. Overridable at runtime:

```bash
docker compose exec app bash      # open a shell
docker compose exec app python    # open a Python REPL
```

---

## 6. docker-compose.yml Requirements

### 6.1 Service: `app`

| Setting | Value | Reason |
|---------|-------|--------|
| `build.context` | `.` | Dockerfile at project root |
| `build.target` | `runtime` | Use the small stage, not the builder |
| `container_name` | `tradingagents-app` | Fixed name; makes `docker exec tradingagents-app` predictable |
| `stdin_open` | `true` | Required — Questionary interactive prompts read from stdin |
| `tty` | `true` | Required — Rich terminal UI needs a pseudo-TTY to render colours and tables |
| `env_file` | `.env` | Injects all API keys without hard-coding |
| `restart` | `unless-stopped` | Recovers from crashes; respects `docker compose stop` |

### 6.2 Volumes

| Volume name | Mount path in container | Type | Purpose |
|-------------|------------------------|------|---------|
| `data_cache` | `/app/tradingagents/dataflows/data_cache` | Named volume | Persist yfinance CSV cache |
| `results` | `/app/results` | Named volume | Persist all analysis reports |

### 6.3 Ollama host connectivity (`extra_hosts`)

On Linux, `host.docker.internal` does not resolve by default inside containers. The following must be added to the `app` service:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

`host-gateway` is a special Docker value that resolves to the host machine's IP on the bridge network — equivalent to `localhost` from the host's perspective. This is a no-op on Docker Desktop (Mac/Windows) where the name resolves automatically, so it is safe to include unconditionally.

The `OLLAMA_HOST` environment variable is passed from `.env` into the container and must be set to:

```ini
OLLAMA_HOST=http://host.docker.internal:11434
```

### 6.4 No exposed ports

No ports are published in Phase 1. All access is via `docker compose run` or `docker compose exec`.

### 6.5 No custom network needed

Only one service in Phase 1. Default bridge network is sufficient.

---

## 7. .dockerignore Requirements

The build context sent to the Docker daemon must exclude large and sensitive files.

| Pattern | Reason |
|---------|--------|
| `.git/` | Version control data not needed in image |
| `__pycache__/`, `*.pyc` | Python bytecode; rebuilt inside container |
| `.venv/`, `venv/`, `env/` | Local virtual environments |
| `*.egg-info/` | Build artifacts |
| `models/` | GGUF files (~16 GB); bind-mounted at runtime |
| `results/` | Analysis output; managed by named volume |
| `tradingagents/dataflows/data_cache/` | CSV cache; managed by named volume |
| `eval_results/`, `reports/` | Not needed in image |
| `.env` | Secrets — must never enter the build context |
| `.claude/` | Local tooling config |
| `docs/` | Documentation not needed at runtime |
| `assets/` | Images for README |

---

## 8. Usage After Implementation

### First-time setup

```bash
# 1. Ensure Ollama is running on the host
ollama serve          # if not already running as a service
ollama list           # confirm models are loaded

# 2. Copy .env template — OLLAMA_HOST is the only required variable
cp .env.example .env
# Edit .env and verify: OLLAMA_HOST=http://host.docker.internal:11434

# 3. Build the image (takes a few minutes on first run)
docker compose build

# 4. Run the CLI
docker compose run --rm app
```

### Day-to-day use

```bash
# Start an interactive analysis session
docker compose run --rm app

# Open a shell for debugging
docker compose exec app bash

# View saved results
docker compose exec app ls /app/results/

# Copy results to the host
docker cp tradingagents-app:/app/results ./local_results
```

### After changing dependencies

```bash
# Update uv.lock first (on host, with uv installed)
uv lock

# Rebuild the image
docker compose build
```

### Cleanup

```bash
# Stop container; volumes (results, cache) are preserved
docker compose down

# Stop container and delete all volumes — DESTRUCTIVE
docker compose down -v
```

---

## 9. Acceptance Criteria

- [ ] `docker compose build` completes without errors
- [ ] `docker compose run --rm app` launches the interactive `tradingagents` CLI
- [ ] Rich terminal UI renders correctly (colours, tables, spinners)
- [ ] Questionary prompts (ticker, date, provider) respond to keyboard input
- [ ] Selecting Ollama as provider — the container can reach `http://host.docker.internal:11434`
- [ ] A full analysis run completes using the host Ollama model
- [ ] A completed analysis writes reports under `/app/results/` in the container
- [ ] Restarting the container shows previously saved results (named volume persists)
- [ ] The yfinance CSV cache in `data_cache` volume is reused on the second run
- [ ] `docker inspect` of the image shows no secrets in any layer
- [ ] Image size is smaller than the builder stage (multi-stage verified)

---

## 10. Known Constraints and Risks

| Item | Detail | Action Required |
|------|--------|----------------|
| `stdin_open` + `tty` both required | Without both, Rich and Questionary fail silently or crash | Always run with `docker compose run` (sets both automatically) or `docker compose exec` (inherits caller's TTY) |
| Ollama must be running on the host before starting the container | The container has no way to start Ollama automatically | Operator must run `ollama serve` on the host before `docker compose run` |
| `host.docker.internal` on Linux requires `extra_hosts` | Without it, the container cannot resolve the hostname and all LLM calls fail | Add `extra_hosts: ["host.docker.internal:host-gateway"]` to the `app` service in `docker-compose.yml` |
| `cli/translate.py` hardcodes `localhost:11434` (**pending code change**) | `translate_report_to_thai()` has `ollama_base_url="http://localhost:11434"` as its default. Inside Docker, `localhost` is the container — Ollama is unreachable. Thai translation will silently fail until this is fixed. | **Out of scope for Phase 1.** Fix: update `cli/main.py` to read `OLLAMA_HOST` from `os.environ` and pass it to `translate_report_to_thai()`. The function signature already accepts `ollama_base_url` as a parameter — no change to `translate.py` itself is needed, only the caller in `main.py`. |
| `chainlit` in `pyproject.toml` | Heavy unused web framework dependency; inflates build time and image size significantly | Optional pre-build cleanup: remove `chainlit` from `pyproject.toml` and `requirements.txt`, then run `uv lock` to update `uv.lock` |
| `.env` must exist before first run | `docker compose` fails with an error if `env_file: .env` points to a non-existent file | Document clearly: `cp .env.example .env` is always step 1 |
| `uv sync --frozen` fails if `uv.lock` is stale | `uv.lock` must be in sync with `pyproject.toml` at all times | Run `uv lock` on the host after any dependency change and commit both files before rebuilding |

---

## 11. Implementation Decisions (Phase 1 Completed)

This section records decisions made during the Phase 1 implementation that differ from the original plan, and known issues to address in future phases.

### 11.1 `network_mode: "host"` instead of bridge + `extra_hosts`

**Original plan**: Use bridge network with `extra_hosts: ["host.docker.internal:host-gateway"]` and `OLLAMA_HOST=http://host.docker.internal:11434`.

**Actual implementation**: Use `network_mode: "host"` with `OLLAMA_HOST=http://localhost:11434`.

**Rationale**: `host.docker.internal` resolves to `172.17.0.1` (Docker bridge IP), but Ollama binds to `127.0.0.1` by default. Changing Ollama's bind address to `0.0.0.0` would solve this, but adds operational complexity (editing systemd service, restarting Ollama). Host network mode lets the container use `localhost` directly — no Ollama config changes needed.

**Trade-offs**:

| Aspect | Host network mode | Bridge + `extra_hosts` |
|--------|-------------------|----------------------|
| Ollama connectivity | Works out of the box (`localhost`) | Requires Ollama to bind `0.0.0.0` |
| Port isolation | None — container shares host ports | Full isolation; ports must be published |
| Multi-service DNS | Services cannot resolve each other by name | Docker DNS resolves service names automatically |
| Mac/Windows support | **Not supported** on Docker Desktop | Works everywhere |
| Security | Container has full host network access | Container is isolated by default |

**When to migrate back to bridge network**:

This decision **must be revisited** when any of the following occur:

1. **Sharing CLI over internal network** — If other machines need to access a web UI or API served by this container, ports cannot be published with `network_mode: "host"` in a controlled way. Bridge network with explicit `ports:` mapping gives predictable, firewall-friendly exposure.
2. **Adding services to `docker-compose.yml`** — A second service (e.g., Redis, web frontend, API gateway) needs Docker's internal DNS to resolve service names. Host network mode breaks inter-service name resolution.
3. **Running on Mac/Windows** — Docker Desktop does not support `network_mode: "host"`. Must use bridge + `extra_hosts`.
4. **Security hardening** — If the container runs untrusted code or is exposed to external traffic, network isolation becomes important.

**Migration steps when the time comes**:

```yaml
# docker-compose.yml — bridge network version
services:
  app:
    # ...
    # Remove: network_mode: "host"
    extra_hosts:
      - "host.docker.internal:host-gateway"
    ports:
      - "8000:8000"  # example: if a web UI is added
```

```bash
# Ollama must bind to all interfaces
sudo systemctl edit ollama
# Add: Environment="OLLAMA_HOST=0.0.0.0:11434"
sudo systemctl restart ollama
```

```ini
# .env — update Ollama URL
OLLAMA_HOST=http://host.docker.internal:11434
```

### 11.2 Bind mounts instead of named volumes

**Original plan**: Named volumes for `data_cache` and `results`.

**Actual implementation**: Bind mounts to project directories (`./results`, `./reports`, `./tradingagents/dataflows/data_cache`).

**Rationale**: Named volumes store data in `/var/lib/docker/volumes/` which is invisible from the project directory. Users expect to see reports in their working directory (`./reports/AMZN_20260223_083642/`), not buried in Docker internals. Bind mounts make output immediately accessible without `docker cp`.

**Additional volume**: `./reports` was added because `cli/main.py` saves final reports (including Thai translations) to `/app/reports/` by default, which is separate from `/app/results/` (used for analysis logs during the run).

### 11.3 Ticker input sanitization

**Problem encountered**: Typing Thai characters before switching keyboard layout to English produced surrogate characters in the ticker (e.g., `\udce0\udcb8AMZN`). This caused `UnicodeEncodeError` when writing log files, and created unreadable directory names.

**Fix applied**: `get_ticker()` in `cli/main.py` now strips non-ASCII characters, uppercases the result, and falls back to `SPY` if the cleaned string is empty.

### 11.4 UTF-8 locale in Dockerfile

Added `LANG=C.UTF-8`, `LC_ALL=C.UTF-8`, and `PYTHONIOENCODING=utf-8` environment variables to the runtime stage to prevent encoding issues with terminal I/O and file operations.
