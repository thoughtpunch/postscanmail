# Changelog

All notable changes to `postscanmail` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Added `glama.json` maintainer manifest (`thoughtpunch`) and Glama MCP Server badge/link in `README.md`.

### Changed

- Updated repository hero header (`assets/header.png`) to a Swiss/industrial schematic diagram showing physical mail flowing through local OCR + AI Agent (MCP) into structured address, data, and SQLite FTS5 archive outputs.

## [0.3.1] - 2026-12-09

### Fixed

- **Official MCP Registry Ownership Metadata (`server.json`, `README.md`, `Dockerfile`)**:
  - Shortened `server.json` `description` to `<= 100` characters to satisfy Official MCP Registry schema validation (`mcp-publisher validate server.json`).
  - Added `<!-- mcp-name: io.github.thoughtpunch/postscanmail-mcp -->` to `README.md` (PyPI README ownership verification) and `io.modelcontextprotocol.server.name="io.github.thoughtpunch/postscanmail-mcp"` OCI label to `Dockerfile` (GHCR package ownership verification).

## [0.3.0] - 2026-12-09

### Added

- **Qualified PyPI Packaging (`postscanmail-mcp`), Official MCP Registry Manifest & Release Automation**:
  - Renamed GitHub repository to [`thoughtpunch/postscanmail-mcp`](https://github.com/thoughtpunch/postscanmail-mcp) and Python distribution to `postscanmail-mcp` (keeping CLI `psm`, console script `postscanmail-mcp`, and import module `postscanmail` unchanged) with single-source `__version__` via `importlib.metadata`, updated MCP server title (`Unofficial MCP Server for PostScan Mail`), updated `UNOFFICIAL` hero banner (`assets/header.png`), updated canonical schema `$id` URIs (with offline legacy `$id` compatibility), and private qualified TypeScript package `@thoughtpunch/postscanmail-mcp` (bundling `ts/LICENSE`).
  - Added `.github/workflows/publish.yml` for tag-triggered release publishing to **PyPI** (OIDC Trusted Publishing, zero API tokens, post-publish `uvx` + MCP stdio smoke test) and **GHCR** (`ghcr.io/thoughtpunch/postscanmail-mcp` multi-arch `linux/amd64,linux/arm64` with SPDX SBOM, SLSA provenance, and GitHub build-provenance attestation), plus optional Homebrew tap PR automation.
  - Added `server.json` manifest (`io.github.thoughtpunch/postscanmail-mcp`) for the Official MCP Registry covering both PyPI (`uvx`) and OCI (`ghcr.io`) transports.
- **Optional Slim Multi-Arch Docker Distribution (`Dockerfile`, `compose.yaml`, `docs/DOCKER.md`)**:
  - Added allowlist `.dockerignore`, pinned multi-stage non-editable `Dockerfile` (`python:3.12-slim` + `poppler-utils` + `tesseract-ocr`, non-root `psm` `1000:1000`, read-only image-owned `HOME=/home/psm`, `--read-only` rootfs compatible, zero bundled LLM/VLM/CRF weights, signal-forwarding `/usr/local/bin/psm-sync-loop`, accurate OCI mixed-license labels), hardened `compose.yaml` (read-only Docker secrets via `PSM_ENV_FILE`, explicit `PUID`/`PGID`), `examples/mcp/docker-mcp.json`, Dependabot `docker` tracking, and CI `Docker image` security/size/layer/stdio-MCP smoke job.
  - Added locked optional `[s3]` extra (`boto3>=1.35`) in `pyproject.toml` and `uv.lock`, plus `upload_file()` on FTP, WebDAV, and S3 backends for mirroring `extractions/<mail_id>.json`.
- **Archive Portability, OCR Hardening & Sentinel-Verified NAS Mounts**:
  - Stored `cover_path`, `pdf_path`, and `text_path` as portable relative POSIX paths in SQLite (with safe in-root legacy absolute-path fallback and normalization on `psm reindex`) so archives move seamlessly across hosts and containers.
  - Added `.psm-volume-id` sentinel verification for `mnt://` mounts (`psm storage init-mount`), strict error raising on missing/empty/symlinked sentinels or unwritable mounts before directory creation or SQLite open, and `PSM_LOCAL_STATE_DIR` to keep `index.db` and `.sync.lock` on local POSIX storage when archiving to SMB/NFS shares.
  - Gated Apple Vision OCR (`archive.py`) strictly on `sys.platform == "darwin"`, refused any Vision helper binary inside the archive data directory, and raised `RuntimeError` on non-zero `tesseract` exit codes instead of silently indexing empty text.
- **Standards-Based Address & BYOM Extraction (`normalize.py`, `extract.py`, `docs/EXTRACTION.md`)**:
  - Added Draft 2020-12 `PostalAddress` (strict RFC 9553 / RFC 9982 JSContact 2.0 `Address` + sibling USPS Publication 28 object distinguishing `pmb` from `po_box`) and `MailExtraction` (orthogonal USPS DMM enums, 4-layer `observed`/`normalized`/`resolved`/`document`, top-level `provenance` + per-field `field_provenance`) schemas with offline `referencing.Registry` validation (`schemas/postal-address.schema.json`, `schemas/mail-extraction.schema.json`).
  - Added zero-model rule-based USPS Pub 28 normalizer, strict RFC 3339 date parser, exact `{amount, currency}` normalizer, and `<data_dir>/senders.json` canonical sender resolver with optional `[extract]` extras (`rapidfuzz`, `dateparser`).
  - Added universal MCP-native BYOM tools (`save_mail_extraction`, `get_mail_extraction`), prompt `mail_extract`, `/mail-extract` command, and structured `list_mail` filters (`canonical_sender`, `document_type`, `printed_after`, `printed_before`) — MCP server now exposes 27 tools, 7 resources, and 5 prompts.
  - Added `psm extract` defaulting to offline `--mode deterministic` plus opt-in OpenAI-compatible HTTP BYOM (`--mode llm`, optional `--vision`) over hardened `httpx` (`trust_env=False`, `follow_redirects=False`, literal loopback + `PSM_LLM_INSECURE_HOSTS` allowlist, streamed 2 MiB response cap, sanitized errors).
  - Stored extractions durably at `<data_dir>/extractions/<mail_id>.json` (immune to `mail/` folder moves), indexed into SQLite `extractions` + `items_fts`, rebuilt by locked `psm reindex`, and mirrored to remote storage backends (`ftp`, `webdav`, `s3`).
  - Hardened `load_dotenv()` (Python + TypeScript) to an explicit key allowlist rejecting URL/proxy/CA/insecure-host overrides and refusing any dotenv resolving inside `data_dir`, and switched atomic temp files to hidden `.tmp-*` prefixes.

## [0.2.0] - 2026-12-09

### Added

- **Homebrew Tap Installation (`brew install thoughtpunch/tap/postscanmail`)**:
  - Published formula in [`thoughtpunch/homebrew-tap`](https://github.com/thoughtpunch/homebrew-tap) bundling Python 3.13, `poppler`, and `tesseract` alongside `psm` and `postscanmail-mcp`.
  - Updated `psm schedule install` (`schedule.py`) to detect installed package binaries (Homebrew / `uv tool` / wheel) directly instead of requiring a git checkout and `uv`.
  - Documented Homebrew installation, `~/.config/postscanmail/.env` setup, and direct MCP registration in `README.md` and `docs/MCP.md`.

- **5-Destination Configurable Storage (`storage.py`, `MAIL_STORAGE_PATH`)**:
  - Supports `local`/`file://`, `mnt://` (mount-verified NAS/SMB/NFS/external volumes), `ftp://`/`ftps://` (stdlib `ftplib`), `webdav://`/`webdavs://` (Nextcloud/Synology over `httpx`), and `s3://` (AWS S3/R2/MinIO/B2 via optional `boto3`).
  - CLI commands: `psm storage info`, `psm storage check`, `psm storage push`.
  - MCP tool `storage_info(verify=False)` and resource `psm://storage` with automatic credential redaction.
  - Documentation in `docs/STORAGE.md` and expanded `.env.example`.
- **Draft 2020-12 JSON Schemas (`schemas.py`, `schemas/*.schema.json`)**:
  - Machine-verified schemas for `PhysicalMailItem`, `MailingAddress`, `MailPassage`, `MailAuditReport`, `StorageConfig`, `AutomationRule`, and the unified `PostScanMailSchemaBundle`.
  - CLI commands: `psm schema list`, `psm schema show [name]`, `psm schema item <mail_id>`, `psm schema export <dir>`.
  - MCP tool `get_schema(name="bundle")` and resources `psm://schemas`, `psm://schemas/{name}`, and `psm://mail/{mail_id}/schema-doc` (MCP server now exposes 25 tools, 7 resources, and 4 prompts).
  - Documentation in `docs/SCHEMAS.md`.
- **Community & Legal Clarity**:
  - Added `CONTRIBUTORS.md` recognizing maintainers and contributors.
  - Added explicit non-affiliation and trademark disclaimer in `README.md` and `docs/MCP.md` pointing developers to PostScan Mail's official repositories (`api-docs`, `api-examples`, `postman-collection`).
  - Enabled `main` branch protection requiring pull requests, blocking force pushes/deletions, and gating merges on all 5 CI jobs.

### Fixed & Hardened

- **Storage & transport security**:
  - Enforced default TLS certificate and hostname verification (`ssl.create_default_context()`) on `ftps://` connections, URL-decoded FTP base directories, and made FTP connection teardown resilient to dead sockets.
  - Preserved `https://` when `MAIL_STORAGE_ENGINE=webdav` is set explicitly, percent-encoded WebDAV path segments (fixing `#`, `%`, `&`, and spaces in sender names), and required 2xx status codes on WebDAV `OPTIONS`/`PUT` (preventing silent `307` redirect success).
  - Wired `MAIL_STORAGE_USER`, `MAIL_STORAGE_PASSWORD`, and `MAIL_STORAGE_REGION` into a thread-safe cached `boto3.session.Session` client for S3.
  - Enforced mount verification before any `mkdir`, `.sync.lock`, or `Store` initialization when `MAIL_STORAGE_ENGINE=mnt`, and made `storage check` strictly read-only.
  - Added path-containment and non-symlink checks across `storage push`, remote uploads, and MCP file reads, plus `.sync.lock` protection on `storage push` and friendly lock-contention errors.
  - Validated `address_id` format against path traversal/injection in both Python and TypeScript API clients, enforced API port matching on signed asset downloads, suppressed `httpx`/`httpcore` INFO logging of signed URLs, and hardened the TypeScript client (trusted `.env` loading, HTTPS-only `baseUrl`, `redirect: "error"`, HTTP 200 `{status: 0}` error handling, 429 backoff, signed URL redaction, and automated `node --test` suite in CI).
- **Sync, indexing, schemas & resource hygiene**:
  - Included `ai_summary` in sync revision checks, tracked stale OCR fingerprints under `--changed-only`, skipped redundant remote re-uploads when unchanged, retried transient `httpx`/5xx census errors, and enabled `psm reindex` to rebuild a lost `index.db` directly from on-disk `meta.json` files.
  - Normalized scalar/null `ai_summary` values in `mail_item_document()` to always satisfy `PhysicalMailItem` JSON Schema.
  - Closed `Store` and `PostScanMailClient` cleanly via Click `call_on_close` and MCP context managers, eliminating unclosed-resource warnings.

## [0.1.0] - 2026-12-08

Initial public open-source release of `postscanmail` — CLI, local OCR archive, SQLite/FTS5 search index, and MCP server for PostScan Mail.

### Added

- **PostScan Mail REST API v2 client (`api.py`)**:
  - Handles observed live API behavior: wrapped Laravel paginator responses, `status: 0` error envelopes, integer `address_id`s, empty-page sentinels, and `429` exponential backoff.
  - Census integrity verification in `iter_items` (stable total, contiguous pages, unique IDs).
  - Atomic, credential-free, same-origin HTTPS signed asset downloads with 128 MiB size cap and PDF/JPEG/PNG signature verification.
  - Context manager (`with PostScanMailClient(...)`) support.
- **Local Archive & 3-Tier OCR (`archive.py`, `sync.py`, `store.py`)**:
  - Organizes scans into `mail/<YYYY>/<YYYY-MM>/<mail_id> <sender>/` with relative `by-sender/` symlinks, defaulting to `~/Documents/postscanmail` (iCloud Drive friendly).
  - 3-tier text extraction: existing PDF text layer (`pdftotext`) → Apple Vision on macOS (`tools/vision_ocr.swift`, compiled on first use) → `tesseract` fallback.
  - SQLite + FTS5 index with BM25 whole-item search (`items_fts`) and page-level RAG passage retrieval (`pages_fts`).
  - Process-locked (`fcntl.flock`) incremental sync, `--changed-only`, `--metadata-only`, `--limit`, `.ocr-sha256` change tracking, and `media_revision` rescan refresh.
- **Archive Quality Audit & Daily Scheduling (`audit.py`, `schedule.py`, `cli.py`)**:
  - `psm audit` checks PDF/cover/OCR completeness, embedded JPEG resolution bands, envelope-only scans, and items still held at the facility.
  - `psm schedule install|status|run|uninstall` manages a daily macOS `launchd` sync user agent.
  - Machine-readable `--json` output across every CLI command and interactive confirmation prompts for destructive operations.
- **MCP Server (`postscanmail-mcp`)**:
  - **23 tools**: 12 offline read-only archive tools (including `search_passages`, `read_mail`, `view_mail_page`, `view_mail_cover`, and `audit_mail`), `sync_mail`, and 10 remote PostScan Mail API tools with `destructiveHint` annotations and MCP-level guardrails blocking `auto_shred`/`auto_discard` enablement.
  - **3 resources**: `psm://stats`, `psm://mail/{mail_id}/meta`, and `psm://mail/{mail_id}/text`.
  - **4 native MCP prompts**: `mail_digest`, `mail_triage`, `mail_search_qa`, and `mail_audit`.
- **Slash Commands, Skills & Multi-Client Configs**:
  - Claude Code slash commands in `.claude/commands/` (`/mail-digest`, `/mail-triage`, `/mail-search`, `/mail-audit`, `/mail-sync`).
  - Cross-client agent skills in `.agents/skills/` for OpenAI Codex and Google Antigravity (AGY).
  - Ready-to-copy client config examples in `examples/mcp/`.
- **Documentation, Governance & Full Offline Test Suite**:
  - Complete docs (`README.md`, `ROADMAP.md`, `docs/MCP.md`, `docs/SLASH_COMMANDS.md`, `docs/ARCHITECTURE.md`, `docs/OPERATIONS.md`, `docs/API_NOTES.md`), `LICENSE` (MIT), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `robots.txt`, GitHub Actions CI, and monthly Dependabot across `uv`, `npm`, and `github-actions`.
  - Comprehensive offline test suite (including end-to-end stdio MCP protocol verification) with 100% statement coverage across all Python modules.
  - TypeScript companion package (`ts/`) targeting the same PostScan Mail REST API.

[Unreleased]: https://github.com/thoughtpunch/postscanmail-mcp/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/thoughtpunch/postscanmail-mcp/releases/tag/v0.3.1
[0.3.0]: https://github.com/thoughtpunch/postscanmail-mcp/releases/tag/v0.3.0
[0.2.0]: https://github.com/thoughtpunch/postscanmail-mcp/releases/tag/v0.2.0
[0.1.0]: https://github.com/thoughtpunch/postscanmail-mcp/releases/tag/v0.1.0
