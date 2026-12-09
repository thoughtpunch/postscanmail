# Proposal

## Why

Installing `postscanmail-mcp` natively on Linux, NAS/homelab servers (Synology, Unraid, TrueNAS, Proxmox), CI runners, or Windows/WSL requires separately installing Python 3.12+, `uv`, `poppler-utils`, and `tesseract-ocr`. An optional, hardened, slim OCI/Docker distribution gives Linux and self-hosted users a reproducible single-command deployment that pairs cleanly with the 5-destination `MAIL_STORAGE_PATH` storage engine and opt-in BYOM endpoints while keeping native `uv`/`uvx` (with macOS Apple Vision OCR) as the primary desktop install.

**Rollout order:** This change is **Phase 3 of 3**. It builds on the qualified package/repository name from `qualify-package-and-branding` (Phase 1), and its BYOM extraction container scenario builds on `standards-based-byom-extraction` (Phase 2) while core CLI, sync, storage, and MCP container workflows remain independently testable.

## Prior Art, Reuse & License Comparison

- **Base image**: `python:3.12-slim` (Debian) chosen over `python:3.12-alpine` because manylinux Python wheels (`pydantic`/`rpds-py`/`rapidfuzz`/`boto3`) install cleanly without musl compilation.
- **Self-hosted OCR container prior art**: Follows `paperless-ngx` (49k★, GPL-3.0) and `OCRmyPDF` (35k★, MPL-2.0) patterns for non-root UID/GID mapping, read-only rootfs, and persistent volumes—without importing GPL code into Python.
- **Image licensing**: While this Python application is MIT-licensed, the built OCI image distributes Debian system binaries including `poppler-utils` (GPL-2.0/GPL-3.0) and `tesseract-ocr` (Apache-2.0). Image labels and `docs/DOCKER.md` MUST accurately disclose third-party system licenses and Debian source-package availability rather than claiming the container image is MIT-only.
- **Model boundary**: Zero generative AI / LLM / VLM / neural embedding / CRF / `libpostal` models are bundled in any image layer; Debian's classical `tesseract-ocr-eng` and `tesseract-ocr-osd` language packs are explicitly permitted as the Linux OCR fallback.

## What Changes

- **Hardened multi-stage OCI image (`Dockerfile`, allowlist `.dockerignore`)**:
  - Pinned `python:3.12-slim` base digest across builder and runtime stages, `UV_PYTHON_DOWNLOADS=never`, non-editable `/opt/venv` install, optional locked `s3` extra in `pyproject.toml`, `poppler-utils` + `tesseract-ocr`, non-root user (`psm`, `1000:1000`), image-owned read-only `HOME=/home/psm` (NEVER `/data`), `PSM_DATA_DIR=/data`, `XDG_CACHE_HOME=/tmp/psm-cache`, and `PYTHONDONTWRITEBYTECODE=1`.
  - Allowlist `.dockerignore` ensuring secrets, archives, and databases can never enter the build context.
- **Codebase portability & safety prerequisites**:
  - Gate Apple Vision (`src/postscanmail/archive.py`) strictly on `sys.platform == "darwin"` and never execute cached helpers inside `data_dir`; fail clearly when `tesseract` exits non-zero instead of indexing empty text.
  - Store `items.cover_path`, `pdf_path`, and `text_path` relative to `data_dir` (with safe legacy absolute-path fallback) so archives are portable across host/container roots, while documenting strict **one writer per archive**.
  - Require a volume sentinel file (`.psm-volume-id`) and writability enforcement in `MountStorageBackend.check()` / `ensure_storage_ready()`, and keep SQLite + `.sync.lock` on local POSIX storage (`PSM_LOCAL_STATE_DIR`) when using `mnt://` NAS shares.
- **Docker Compose & multi-mode runtime (`compose.yaml`, `examples/mcp/docker-mcp.json`)**:
  - Support one-shot CLI (`psm`), stdio MCP (`docker run -i --rm --init --read-only --tmpfs /tmp ... postscanmail-mcp`), and an optional non-root `sync` profile with validated interval (`>= 60s`), signal forwarding to backgrounded `psm sync`, and `stop_grace_period: 60s`.
  - Use read-only Docker secrets (`PSM_ENV_FILE=/run/secrets/postscanmail_env`) rather than `env_file: ./.env`, explicit `PUID`/`PGID` overrides, and targeted `PSM_LLM_INSECURE_HOSTS=host.docker.internal` for host-local Ollama.
- **CI multi-arch build, smoke tests & Dependabot (`.github/workflows/ci.yml`, `.github/dependabot.yml`)**:
  - Build both `linux/amd64` and `linux/arm64`, verify non-root UID, `--read-only` rootfs with real SQLite write/reopen, arbitrary numeric UID, all required binaries (`pdftotext`, `pdfinfo`, `pdfimages`, `pdftoppm`, `tesseract`, `psm`, `postscanmail-mcp`), layer-scan allow/deny check (`docker save | tar -t`), image size budget (`<= 450 MB` uncompressed), and stdio MCP handshake.

## Capabilities

### New Capabilities
- `docker-distribution`: Optional hardened, slim multi-arch OCI image, Compose deployment, container-safe archive/NAS/OCR prerequisites, and automated CI verification.

### Modified Capabilities
<!-- No existing specs in openspec/specs/ yet -->

## Impact

- **New files**: `Dockerfile`, `.dockerignore`, `compose.yaml`, `docs/DOCKER.md`, `examples/mcp/docker-mcp.json`.
- **Modified code/config**: `pyproject.toml` (add locked `s3` extra), `uv.lock`, `src/postscanmail/archive.py`, `src/postscanmail/sync.py`, `src/postscanmail/store.py`, `src/postscanmail/storage.py`, `src/postscanmail/config.py`, `src/postscanmail/mcp_server.py`.
- **CI & docs**: `.github/workflows/ci.yml`, `.github/dependabot.yml`, `README.md`, `docs/MCP.md`, `docs/STORAGE.md`, `docs/OPERATIONS.md`, `CHANGELOG.md`.
- **No breaking changes**: Native `uv` / `uvx` workflows on macOS and Linux remain primary and unchanged.
