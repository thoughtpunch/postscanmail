# Tasks

## 1. Codebase Portability & Container Safety Prerequisites

- [ ] 1.1 Gate Apple Vision strictly on `sys.platform == "darwin"` and reject cached helpers inside `data_dir` in `src/postscanmail/archive.py`, and raise `RuntimeError` when `tesseract` exits non-zero; verify `tests/test_archive_sync.py` covers non-Darwin guard, data-dir helper rejection, and non-zero Tesseract exit.
- [ ] 1.2 Migrate `items.cover_path`, `pdf_path`, and `text_path` to resolve relative to `data_dir` (with safe legacy absolute-path reinterpretation inside `data_dir` and normalization during `psm reindex`/`sync`) in `src/postscanmail/sync.py`, `store.py`, `audit.py`, and `mcp_server.py`; verify tests open a pre-existing DB across two different root directories without breaking reads or wiping FTS text.
- [ ] 1.3 Add `psm storage init-mount` (writing `.psm-volume-id`), enforce sentinel + writability raising in `MountStorageBackend.check()` / `ensure_storage_ready()`, support `PSM_LOCAL_STATE_DIR` so `mnt://` keeps SQLite + `.sync.lock` on local POSIX storage, and add locked `[project.optional-dependencies] s3 = ["boto3>=1.35"]` in `pyproject.toml` + `uv.lock`; verify `tests/test_storage.py` covers detached share, missing sentinel, read-only share, and mocked S3.

## 2. Pinned Multi-Stage Dockerfile & Allowlist Build Hygiene

- [ ] 2.1 Create allowlist `.dockerignore` (`*` with explicit includes for `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, `src/`, `schemas/`, `tools/vision_ocr.swift`) and verify synthetic `.env`, `*.db`, and `mail/` canary files are excluded from build context.
- [ ] 2.2 Create pinned multi-stage `Dockerfile` (`python:3.12-slim@sha256:...`, `UV_PYTHON_DOWNLOADS=never`, `uv sync --frozen --no-dev --no-editable`, optional `INSTALL_EXTRAS` arg supporting `s3`, `poppler-utils` + `tesseract-ocr`, non-root `psm` `1000:1000`, read-only `HOME=/home/psm`, `PSM_DATA_DIR=/data`, `XDG_CACHE_HOME=/tmp/psm-cache`, `PYTHONDONTWRITEBYTECODE=1`, accurate OCI license labels) plus signal-forwarding `/usr/local/bin/psm-sync-loop`; verify `docker build` succeeds for both `linux/amd64` and `linux/arm64`, `docker save | tar -t` confirms zero forbidden files/weights, and uncompressed size is `<= 450 MB`.

## 3. Docker Compose, MCP Example & Runtime Verification

- [ ] 3.1 Create `compose.yaml` using read-only Docker secrets (`PSM_ENV_FILE=/run/secrets/postscanmail_env`, never `env_file: ./.env`), explicit `PUID`/`PGID` override, `read_only: true` + `tmpfs: [/tmp]`, `init: true`, `stop_grace_period: 60s`, validated `sync` profile (`PSM_SYNC_INTERVAL_SECONDS >= 60`), and commented `host.docker.internal` + `PSM_LLM_INSECURE_HOSTS=host.docker.internal` BYOM wiring; verify `docker compose config` passes cleanly.
- [ ] 3.2 Run runtime verification covering: (a) fresh named volume and pre-created bind mount under `--read-only --tmpfs /tmp` executing `psm stats` and a synthetic persisted write/reopen, (b) arbitrary numeric UID (`-u 12345:12345`) with `HOME=/home/psm`, (c) unreadable secret error handling, (d) `/data/.config/postscanmail/.env` and `/data/.cache/postscanmail/vision_ocr` completely ignored, (e) stdio MCP `initialize` + `mail_stats` over `docker run -i --rm --init --read-only --tmpfs /tmp`, and (f) `SIGTERM` during both sleep and active sync followed by immediate `.sync.lock` acquisition by a second process.

## 4. Documentation, CI Multi-Arch Smoke Job & Dependabot

- [ ] 4.1 Create `docs/DOCKER.md` and `examples/mcp/docker-mcp.json` (including `--init` and `--tmpfs /tmp`, documenting single-writer-per-archive rule, `mnt://` sentinel + `PSM_LOCAL_STATE_DIR`, targeted `PSM_LLM_INSECURE_HOSTS`, macOS Apple Vision trade-offs, and Debian GPL `poppler-utils` / Apache-2.0 `tesseract-ocr` license disclosures); link from `README.md`, `docs/MCP.md`, `docs/STORAGE.md`, `docs/OPERATIONS.md`, and update `CHANGELOG.md` under `## [Unreleased]`.
- [ ] 4.2 Add a multi-arch `Docker image` job to `.github/workflows/ci.yml` (triggered on container, package, or `uv.lock` changes) running all binaries (`pdftotext`, `pdfinfo`, `pdfimages`, `pdftoppm`, `tesseract`, `psm`, `postscanmail-mcp`), non-root, `--read-only` write/reopen, arbitrary UID, layer scan, size budget `<= 450 MB`, and stdio MCP smoke checks; add `docker` ecosystem to `.github/dependabot.yml` and verify full Python 100% coverage (`-W error`) + TS tests pass.

## Workflow follow-up

- When cutting a release, add an optional tag-triggered GHCR multi-arch publish job with scoped `packages: write`, SBOM, and build provenance attestations.
- Archive the change (`openspec archive optional-docker-containerization`) once merged to `main`.
