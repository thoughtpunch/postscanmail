# Architecture

`postscanmail` mirrors your PostScan Mail virtual mailbox into a local-first, iCloud-friendly folder structure backed by SQLite + FTS5 full-text search, and exposes that archive to both humans (`psm`) and AI agents (`postscanmail-mcp`).

## Data Flow

```mermaid
flowchart LR
    API["PostScan Mail REST API v2"] -->|"GET /items (census) + signed HTTPS downloads"| SYNC["sync.py (flock + ThreadPool)"]
    SYNC -->|"scan.pdf, cover.jpg, meta.json"| DISK["Local Archive (mail/ + by-sender/)"]
    SYNC -->|"1. pdftotext -> 2. Apple Vision -> 3. tesseract"| OCR["archive.py"]
    OCR -->|"text.txt + .ocr-sha256"| DISK
    SYNC -->|"metadata + items_fts + pages_fts"| DB["SQLite + FTS5 (index.db)"]
    DB --> CLI["psm CLI"]
    DB --> MCP["postscanmail-mcp (stdio)"]
    DISK -->|"pdftoppm PNG / cover.jpg"| MCP
    MCP --> CLIENTS["Claude / Codex / Antigravity"]
    CLIENTS -.->|"Confirmed remote actions"| API
```

## Module Map

| Module | Responsibility |
| --- | --- |
| `src/postscanmail/config.py` | Loads `.env` (cwd then project root, never overriding env vars) and resolves `Settings` (`api_key`, `base_url`, `data_dir`). |
| `src/postscanmail/api.py` | `PostScanMailClient` over `httpx`. Unwraps Laravel paginator responses, parses error envelopes, retries `429` with exponential backoff, validates census integrity in `iter_items`, and performs atomic credential-free same-origin signed asset downloads. |
| `src/postscanmail/archive.py` | Safe filename slugging, `mail/<YYYY>/<YYYY-MM>/<id> <sender>/` paths, relative `by-sender/` symlinks, `meta.json` persistence, and 3-tier text extraction (`pdftotext` → Apple Vision Swift helper → `tesseract`). |
| `src/postscanmail/store.py` | SQLite persistence (`items`), whole-item BM25 search (`items_fts`), and page-level RAG passage search (`pages_fts`) using Porter + Unicode61 tokenization. |
| `src/postscanmail/sync.py` | Process-locked (`fcntl.flock`) sync orchestrator. Captures complete provider census (`provider_inventory`), tracks scan/metadata changes (`media_revision`, `.ocr-sha256`), supports `--changed-only` / `--metadata-only` / `--limit`, and uses one SQLite `Store` per worker thread. |
| `src/postscanmail/audit.py` | Inspects archived files and embedded PDF JPEG resolutions via `pdfimages -list` to detect missing files, thin OCR, envelope-only scans, low-PPI scans, and held physical items. |
| `src/postscanmail/cli.py` | Click + Rich terminal interface (`psm`) with `--json` support across all commands and interactive confirmations on destructive actions. |
| `src/postscanmail/mcp_server.py` | MCP 2.x stdio server (`MCPServer`) providing 23 tools, 3 resources, and 4 prompts with read-only and destructive tool annotations. |
| `src/postscanmail/schedule.py` | macOS `launchd` user agent installer/status/kickstart helper (`co.thoughtpunch.postscanmail.sync`). |

## On-Disk Layout

```text
~/Documents/postscanmail/
├── .sync.lock                                 Exclusive flock preventing overlapping sync runs
├── index.db                                   SQLite database (items, items_fts, pages_fts, provider_inventory, media_revision)
├── mail/
│   └── 2026/
│       └── 2026-11/
│           └── 100042 Acme Bank/
│               ├── scan.pdf                   Downloaded PDF scan
│               ├── cover.jpg                  Envelope photo
│               ├── text.txt                   Cleaned OCR output (pages delimited by \f)
│               ├── meta.json                  Raw API item JSON snapshot
│               └── .ocr-sha256                SHA-256 fingerprint of scan.pdf used for OCR change detection
└── by-sender/
    └── Acme Bank/
        └── 2026-11-04 100042 -> ../../mail/2026/2026-11/100042 Acme Bank
```

## Safety Invariants

1. **Census consistency**: `iter_items` verifies stable `total`, contiguous page numbers, and unique `mail_id`s across pages; transient provider drift fails loudly and retries before mutating inventory.
2. **Atomic signed downloads**: Downloads verify same-origin HTTPS, reject cross-origin redirects, omit `x-api-key`, cap file size at 128 MiB, check PDF (`%PDF-` / `%%EOF`) or JPEG/PNG magic headers & trailers, `fsync`, and replace atomically via `os.replace`.
3. **Rescan refresh**: When an item's status or asset path changes on the provider, `media_revision` triggers re-downloading, and `.ocr-sha256` ensures OCR text and FTS5 indices refresh automatically.
4. **Destructive guardrails**: `shred_item`, `discard_item`, and `set_automation_rule` carry `ToolAnnotations(destructiveHint=True, idempotentHint=False)`, CLI commands require confirmation, and enabling account-wide `auto_shred`/`auto_discard` is blocked in MCP.
