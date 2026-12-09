# Design

## Context

See `proposal.md` for motivation, Phase 3 rollout ordering, prior-art/licensing notes, and exact model-boundary definition. Native `uv` / `uvx` remains primary for macOS/desktop users (preserving Apple Vision OCR and iCloud Drive). Docker is an optional secondary distribution for Linux, NAS/homelab (Synology, Unraid, TrueNAS), CI, and Windows/WSL.

Key codebase behaviors this design explicitly addresses:
- `src/postscanmail/config.py:17` resolves `USER_CONFIG_ENV = Path.home() / ".config/postscanmail/.env"`, so `HOME` MUST NEVER point inside writable `/data`.
- `src/postscanmail/archive.py:78,95` checks for a cached Vision binary before checking platform and ignores non-zero `tesseract` exit codes.
- `src/postscanmail/sync.py:115` currently writes absolute host paths into `items.cover_path`, `pdf_path`, `text_path`.
- `src/postscanmail/storage.py:178` (`MountStorageBackend.check`) walks upward with `os.path.ismount`, which produces false positives on Docker bind mounts of detached host directories and returns `verified=False` without raising on unwritable mounts.
- `pyproject.toml` does not yet define a locked `s3` extra for `boto3`.

## Goals / Non-Goals

**Goals:**
- Build a reproducible, pinned, non-editable multi-arch (`linux/amd64`, `linux/arm64`) OCI image `<= 450 MB` uncompressed with zero LLM/VLM/embedding/CRF/`libpostal` weights.
- Harden container runtime: non-root `psm` user (`1000:1000`) with `PUID`/`PGID` override, image-owned read-only `HOME=/home/psm`, `--read-only` rootfs compatibility, read-only Docker secrets (`PSM_ENV_FILE`), and allowlist `.dockerignore`.
- Fix underlying archive portability, Vision platform gating, Tesseract error checking, and NAS sentinel verification so containerized deployments are safe by construction.
- Verify everything automatically in CI.

**Non-Goals:**
- Replacing native `uv` / `uvx`, macOS Apple Vision, or macOS `launchd`.
- Supporting concurrent multi-writer access between macOS host `launchd` and Docker Desktop VM on the same SQLite archive (explicitly forbidden; one writer per archive).
- Bundling Ollama, `libpostal`, or ML OCR frameworks in the official image.
- Exposing an HTTP MCP server in this change (separate `v0.3` auth-hardened spec).

## Decisions

### 1. Allowlist `.dockerignore`, Pinned Non-Editable Multi-Stage Build & `s3` Extra
- **Decision**:
  - `.dockerignore` uses a strict allowlist (`*`, then `!pyproject.toml`, `!uv.lock`, `!README.md`, `!LICENSE`, `!src/`, `!schemas/`, `!tools/vision_ocr.swift`) so no `.env`, `*.db`, `*.pdf`, or stray secrets can enter the build context.
  - Both `builder` and `runtime` stages pin the **exact same `python:3.12-slim@sha256:...` digest** (tracked by `.github/dependabot.yml` Docker ecosystem).
  - Builder copies the `uv` binary from a pinned `ghcr.io/astral-sh/uv@sha256:...` image, sets `UV_PYTHON_DOWNLOADS=never` and `UV_PROJECT_ENVIRONMENT=/opt/venv`, and runs `uv sync --frozen --no-dev --no-editable` (plus `--extra s3` when `INSTALL_EXTRAS=s3`, after adding `[project.optional-dependencies] s3 = ["boto3>=1.35"]` to `pyproject.toml` and locking in `uv.lock`).
  - Runtime copies only `/opt/venv` and `schemas/`, installs `poppler-utils` and `tesseract-ocr` with `--no-install-recommends` (cleaning `/var/lib/apt/lists/*`), creates unprivileged user `psm` (`1000:1000`) with read-only image-owned `HOME=/home/psm`, sets `PSM_DATA_DIR=/data`, `XDG_CACHE_HOME=/tmp/psm-cache`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`, and adds `/opt/venv/bin` to `PATH`.
- **Rationale**: Eliminates editable `.pth` `ImportError` traps, interpreter-symlink mismatches across stages, and accidental secret leakage into layers, while keeping the image `<= 450 MB` uncompressed.

### 2. Image-Owned `HOME=/home/psm`, Vision Platform Guard & Tesseract Exit Checks
- **Decision**:
  - Never set `HOME=/data` or `HOME=/tmp`. Keep `HOME=/home/psm` (part of the read-only image).
  - In `src/postscanmail/archive.py`: gate Apple Vision (`_vision_bin` / `_ocr_vision`) strictly on `sys.platform == "darwin"` AND never execute any helper path resolving inside `data_dir`. Update `_ocr_tesseract` to check `proc.returncode != 0` and raise `RuntimeError` instead of silently indexing empty text.
  - Pair with `config.py`'s rule refusing any dotenv candidate resolving inside `data_dir`.
- **Rationale**: Prevents a compromised or shared archive volume from injecting `.env` settings or executing malicious binaries inside the container.

### 3. Compose Secrets Hygiene & Explicit `PUID`/`PGID`
- **Decision**:
  - Do NOT use `env_file: ./.env` in `compose.yaml` (which elevates arbitrary dotenv keys into process env and bypasses `_DOTENV_ALLOWED_KEYS`).
  - Use Docker Compose `secrets:` mounted read-only at `/run/secrets/postscanmail_env` + `PSM_ENV_FILE=/run/secrets/postscanmail_env` for allowlisted credentials, and explicit Compose `environment:` entries for operator-controlled destinations (`MAIL_STORAGE_PATH`, `PSM_LLM_BASE_URL`, `PSM_LLM_INSECURE_HOSTS=host.docker.internal`).
  - Use explicit `user: "${PUID:-1000}:${PGID:-1000}"` (never bash-unexported `${UID}`/`${GID}`) and document pre-creating host bind directories with matching ownership.
- **Rationale**: Preserves the exact dotenv/env trust boundary inside Docker and avoids silent root-owned bind-mount permission failures.

### 4. Signal-Safe Non-Root Scheduled Sync Loop
- **Decision**: Implement the optional Compose `sync` profile (`profiles: ["sync"]`, `init: true`, `stop_grace_period: 60s`) with a tiny `/usr/local/bin/psm-sync-loop` POSIX script that:
  1. Validates `PSM_SYNC_INTERVAL_SECONDS` is an integer `>= 60` (exiting non-zero immediately on bad config rather than busy-looping).
  2. Runs `psm sync -j "${PSM_SYNC_JOBS:-4}" & child=$!; wait "$child"` and traps `TERM`/`INT` to forward `kill -TERM "$child"` and `wait "$child"` before exiting 0 (doing the same for `sleep & child=$!; wait "$child"`).
- **Rationale**: Ensures `SIGTERM` interrupts both sleeping AND active `psm sync` / OCR subprocesses cleanly within `stop_grace_period` instead of hitting `SIGKILL` after 10 seconds.

### 5. Sentinel-Verified NAS Mounts (`mnt://`) & Portable Relative Archive Paths
- **Decision**:
  - Add `psm storage init-mount` to write a volume sentinel file `.psm-volume-id` onto a live mounted share. Update `MountStorageBackend.check()` to verify mountpoint + `.psm-volume-id` presence + writability, raising immediately from `ensure_storage_ready()` before any directory creation, `.sync.lock`, or `Store` open.
  - For `mnt://`, default SQLite (`index.db`) and `.sync.lock` to a local POSIX state directory (`PSM_LOCAL_STATE_DIR`, defaulting to `/var/lib/psm` in containers) while writing mail folders to the mounted share, avoiding SMB/NFS SQLite locking corruption.
  - Store `items.cover_path`, `pdf_path`, and `text_path` relative to `data_dir` in `sync.py`/`store.py` (safely resolving legacy absolute paths only when contained under `data_dir` and normalizing them on `psm reindex` / `sync`). Document strictly **one active writer per archive** (never run macOS `launchd` and Docker Desktop sync concurrently on the same folder).
- **Rationale**: Fixes Docker bind-mount false positives on detached NAS shares, prevents SQLite corruption over SMB/NFS, and prevents host/container path breakage.

### 6. Accurate Licensing & Optional GHCR Release Provenance
- **Decision**: Set OCI labels accurately (`org.opencontainers.image.licenses` noting MIT app + Debian system packages including GPL `poppler-utils` and Apache-2.0 `tesseract-ocr`, linking to `docs/DOCKER.md` for Debian source availability). When adding an optional tag-triggered GHCR publish workflow, grant explicit `packages: write` on the publish job only (keeping top-level `contents: read`) and attach SBOM + build provenance attestations.

## Risks / Trade-offs

- **[Risk] Existing `mnt://` users without `.psm-volume-id` will need to run `psm storage init-mount` once** → Mitigation: Emit a clear, actionable one-line command (`Run 'psm storage init-mount' while the share is mounted`) when the sentinel is missing.
- **[Risk] Containerized macOS users lose Apple Vision OCR and cross-VM `flock` propagation** → Mitigation: Document clearly in `docs/DOCKER.md` and `README.md` that macOS desktop users should prefer native `uv`, and never run concurrent host + container writers against one archive.
- **[Risk] Pinned base image digests need periodic updates for security patches** → Mitigation: Add `package-ecosystem: "docker"` to `.github/dependabot.yml` (monthly schedule matching `uv`/`npm`/`github-actions`).

## Migration Plan

1. Rebase onto `main` after Phase 1 (`qualify-package-and-branding`) merges (and Phase 2 `standards-based-byom-extraction` for full BYOM integration; core container flows work independently if needed).
2. Land codebase prerequisites first (Vision Darwin guard, Tesseract exit check, relative media paths, `mnt://` sentinel + local state dir, locked `s3` extra in `pyproject.toml`).
3. Add `.dockerignore`, `Dockerfile`, `compose.yaml`, `examples/mcp/docker-mcp.json`, `docs/DOCKER.md`, `.github/dependabot.yml` Docker entry, and CI multi-arch + security smoke job.
4. **Rollback**: Container artifacts are additive; relative media paths remain backward compatible with existing SQLite rows and native CLI/MCP usage.
