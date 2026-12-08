# Changelog

All notable changes to `postscanmail` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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

[0.1.0]: https://github.com/thoughtpunch/postscanmail/releases/tag/v0.1.0
