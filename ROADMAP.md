# Roadmap

This document tracks the planned direction of `postscanmail`. Priorities are guided by real-world mailbox reliability, privacy/safety invariants, and frictionless AI agent workflows.

---

## `v0.1` — Foundation & Initial Public Release *(Pinned — Current)*

Core local-first archive, CLI, MCP server, cross-client workflows, and full offline test coverage:

- [x] PostScan Mail Account Docs v2 REST client handling live API quirks (`api.py`)
- [x] Atomic, credential-free, same-origin signed asset downloads & census integrity checks
- [x] iCloud-friendly folder archive (`mail/YYYY/YYYY-MM/` + relative `by-sender/` symlinks)
- [x] 3-tier OCR pipeline (`pdftotext` → Apple Vision on macOS → `tesseract`)
- [x] SQLite + FTS5 whole-item search (`items_fts`) and page-level RAG passage retrieval (`pages_fts`)
- [x] Scan-quality & held-item audit (`psm audit` and `audit_mail` MCP tool)
- [x] Daily macOS `launchd` sync scheduler (`psm schedule`)
- [x] Full MCP 2.x stdio server (`postscanmail-mcp`): 23 tools, 3 resources, 4 native prompts
- [x] Slash commands & skills for Claude Code, OpenAI Codex, and Google Antigravity (AGY)
- [x] 100% offline Python statement test coverage + GitHub Actions CI + monthly Dependabot

---

## `v0.2` — Cross-Platform Scheduling, Search UX & Packaging

- [ ] **Linux & cross-platform scheduling**: `systemd` user timers (`psm schedule` support beyond macOS `launchd`) and optional cron snippet generation.
- [ ] **PyPI publishing**: Official `uvx postscanmail` / `pip install postscanmail` releases so MCP clients can launch `uvx --from postscanmail postscanmail-mcp` without cloning the repo.
- [ ] **Richer search & filtering**: Filter `search_mail` / `search_passages` by sender, status, and date range directly; detect and index printed letter dates alongside `received_at`.
- [ ] **Batch triage helpers**: Dry-run summaries and confirmation workflows for triaging multiple held items cleanly in CLI and MCP.
- [ ] **Improved OCR diagnostics**: Per-page OCR confidence scores and automatic flagging of low-confidence pages for rescanning.

---

## `v0.3` — Hybrid Retrieval, Structured Extraction & Exports

- [ ] **Optional local semantic search**: Opt-in local embeddings (hybrid BM25 + vector retrieval) while keeping zero-dependency FTS5 as the default.
- [ ] **Structured document extraction**: Optional extraction of due dates, amounts, account-last-4, and sender categories into queryable SQLite fields for tax-season and deadline digests.
- [ ] **Tax & record-keeping bundles**: Export filtered date ranges or sender folders (PDFs + OCR text + manifest CSV/JSON) for accountants or archival backup.
- [ ] **Streamable HTTP MCP transport option**: Optional localhost/authenticated Streamable HTTP mode alongside stdio for remote/containerized agent setups.

---

## Non-Goals (By Design)

- **Cloud-hosted mail mirroring**: Your physical mail archive belongs on hardware you control, never a third-party SaaS database.
- **Unattended physical destruction**: `shred_item`, `discard_item`, `auto_shred`, and `auto_discard` will always require explicit human confirmation.

---

Have a feature idea or an API edge case to report? Open a [feature request](.github/ISSUE_TEMPLATE/feature_request.md) or review [CONTRIBUTING.md](CONTRIBUTING.md).
