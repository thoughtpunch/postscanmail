# Spec Delta

## Purpose

Defines an optional, hardened, slim multi-arch OCI/Docker container distribution and required archive/NAS/OCR portability safeguards for Linux, NAS, and homelab environments without bundling generative AI models.

## ADDED Requirements

### Requirement: Slim non-editable multi-arch OCI image with explicit model and license boundaries
The repository SHALL provide an allowlist `.dockerignore` and pinned multi-stage `Dockerfile` (`python:3.12-slim`) that installs the package non-editably into `/opt/venv`, bundles `poppler-utils` and `tesseract-ocr` (permitting Debian's `tesseract-ocr-eng`/`osd` language data while banning LLM/VLM/embedding/CRF/`libpostal` weights and secrets), builds for `linux/amd64` and `linux/arm64` within `450 MB` uncompressed, and discloses third-party system licenses accurately.

#### Scenario: Built image contains required binaries, zero secrets, and zero generative AI weights
- **WHEN** the image is built and inspected via `docker save | tar -t` and runtime checks
- **THEN** `psm`, `postscanmail-mcp`, `pdftotext`, `pdfinfo`, `pdfimages`, `pdftoppm`, and `tesseract` SHALL all execute cleanly without the build checkout present, image size SHALL be `<= 450 MB` uncompressed, and zero `.env`, `*.db`, `*.gguf`, `*.onnx`, `*.safetensors`, or `*.crfsuite` files SHALL exist in any layer

#### Scenario: Tesseract OCR failure raises an explicit error instead of indexing empty text
- **WHEN** `tesseract` exits non-zero inside the container (e.g. missing tessdata or corrupted image)
- **THEN** OCR extraction SHALL raise a descriptive error rather than silently writing and indexing empty text

### Requirement: Hardened non-root runtime with isolated image-owned HOME and secret hygiene
The container MUST run as a non-root user with an image-owned read-only `HOME=/home/psm` (NEVER inside `/data` or `/tmp`), MUST ignore any `.env` or cached binaries placed inside `/data`, MUST restrict Apple Vision strictly to `darwin`, MUST support `--read-only` rootfs with writable `/data` and `/tmp` (plus optional `/var/lib/psm` or mounted `mnt://` target), and MUST inject secrets via read-only mounted `PSM_ENV_FILE` rather than Compose `env_file: ./.env`.

#### Scenario: Read-only rootfs and arbitrary numeric UID perform real archive reads and writes
- **WHEN** a user runs `docker run --rm --read-only --tmpfs /tmp -u 12345:12345 -v <writable_dir>:/data <image>` executing `psm stats` and a synthetic write/reopen test
- **THEN** the process SHALL run under non-zero UID `12345`, keep `HOME=/home/psm`, persist SQLite and archive files cleanly in `/data`, and exit 0

#### Scenario: Untrusted files inside writable data volume cannot inject config or execute code
- **WHEN** `/data/.config/postscanmail/.env` or `/data/.cache/postscanmail/vision_ocr` is placed in the mounted volume on Linux
- **THEN** the containerized process SHALL completely ignore both files and never execute any binary from `/data`

### Requirement: Multi-mode runtime for CLI, stdio MCP, and signal-safe scheduled sync
The image and `compose.yaml` SHALL support one-shot CLI commands, clean stdio MCP execution (`-i --init --read-only --tmpfs /tmp`), and an optional non-root `sync` profile that validates positive intervals (`>= 60s`), forwards `SIGTERM` to backgrounded `psm sync`, and exits cleanly within the stop grace period so a subsequent process can acquire `.sync.lock`.

#### Scenario: Stdio MCP server completes handshake and archive read with zero stdout noise
- **WHEN** an MCP client launches `docker run -i --rm --init --read-only --tmpfs /tmp -v <host_dir>:/data <image> postscanmail-mcp` and sends `initialize` and `mail_stats`
- **THEN** stdout SHALL contain only valid JSON-RPC MCP frames with zero stray logs or startup banners

#### Scenario: Scheduled sync forwards SIGTERM during active work and releases lock cleanly
- **WHEN** the Compose `sync` service receives `SIGTERM` during sleep or active sync/OCR work
- **THEN** the shell wrapper SHALL forward `SIGTERM` to the backgrounded `psm sync` child, wait for clean termination within `stop_grace_period`, and allow a newly started process to acquire `.sync.lock` without hanging

### Requirement: Portable relative archive paths, sentinel-verified NAS mounts, and BYOM interoperability
Archived item media paths MUST resolve relative to `data_dir` (with safe legacy fallback) under a documented single-writer-per-archive rule, `mnt://` NAS destinations MUST verify a volume sentinel (`.psm-volume-id`) and writability while keeping SQLite on local POSIX storage, and container deployments MUST support remote storage backends (`s3`, `webdav`, `ftp`) and targeted BYOM endpoints (`PSM_LLM_INSECURE_HOSTS`).

#### Scenario: Detached NAS bind mount fails fast before writing to local disk
- **WHEN** `MAIL_STORAGE_PATH=mnt:///mnt/mail` is configured and the mounted directory lacks `.psm-volume-id` or is read-only
- **THEN** `ensure_storage_ready()` SHALL raise an error before creating `index.db`, `.sync.lock`, or writing any mail files

#### Scenario: Existing archive paths resolve cleanly across differing archive roots
- **WHEN** an archive containing relative media paths (or legacy absolute paths inside the prior root) is opened under `/data` in a container (with no concurrent host writer)
- **THEN** `psm stats`, `psm search`, `psm audit`, and MCP `read_mail` SHALL resolve PDF, cover, and text files cleanly without wiping FTS text

#### Scenario: Containerized CLI reaches host-local BYOM server via targeted host allowlist
- **WHEN** Phase 2 (`standards-based-byom-extraction`) is present and `PSM_LLM_BASE_URL=http://host.docker.internal:11434/v1` is paired with `PSM_LLM_INSECURE_HOSTS=host.docker.internal`
- **THEN** `psm extract <mail_id> --mode llm` SHALL reach the host BYOM server without enabling blanket plaintext HTTP for other hosts

### Requirement: Automated multi-arch CI image build and security smoke suite
CI MUST build the `Dockerfile` for `linux/amd64` and `linux/arm64` on changes to container, packaging, or lock files (`Dockerfile`, `.dockerignore`, `pyproject.toml`, `uv.lock`) and execute security, binary, read-only rootfs, layer-hygiene, and MCP stdio smoke tests.

#### Scenario: Pull request modifies Dockerfile, pyproject.toml, or uv.lock
- **WHEN** the CI Docker job runs
- **THEN** it SHALL verify multi-arch buildability, non-zero UID, `--read-only` SQLite write/reopen, arbitrary UID execution, unreadable-secret handling, required OCR/PDF binaries including `pdfinfo`, layer allow/deny scan, uncompressed size `<= 450 MB`, and stdio MCP handshake
