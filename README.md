<p align="center">
  <img src="assets/header.png" alt="postscanmail-mcp — Unofficial open-source physical mail to local OCR archive, CLI, and MCP server" width="100%" />
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+" /></a>
  <a href="docs/MCP.md"><img src="https://img.shields.io/badge/MCP-27%20Tools%20%7C%205%20Prompts%20%7C%207%20Resources-14B8A6" alt="MCP Ready" /></a>
  <a href="https://glama.ai/mcp/servers/thoughtpunch/postscanmail-mcp"><img src="https://glama.ai/mcp/servers/thoughtpunch/postscanmail-mcp/badges/score.svg" alt="Glama MCP Server" /></a>
  <a href="docs/SLASH_COMMANDS.md"><img src="https://img.shields.io/badge/Clients-Claude%20%7C%20Codex%20%7C%20Antigravity-F59E0B" alt="Claude, Codex, and Antigravity" /></a>
  <a href=".github/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/thoughtpunch/postscanmail-mcp/ci.yml?label=CI" alt="CI" /></a>
</p>

# postscanmail-mcp *(Unofficial)*

> [!IMPORTANT]
> **Unofficial & Unaffiliated — Trademark Notice**
>
> This is an **independent, unofficial open-source project**. It is **in no way affiliated with, endorsed by, sponsored by, authorized by, or officially connected to PostScan Mail**.
>
> **We make no claim to and expressly disclaim any rights to the "PostScan Mail" trademark, brand, or service marks.** All trademarks, logos, and brand names are the property of their respective owners and are used here strictly for descriptive interoperability to identify the compatible third-party API.
>
> For official documentation and instructions on building your own integration directly, please read PostScan Mail's official repositories:
> - **API Documentation:** [https://github.com/PostScanMail/api-docs](https://github.com/PostScanMail/api-docs)
> - **Code Examples:** [https://github.com/PostScanMail/api-examples](https://github.com/PostScanMail/api-examples)
> - **Postman Collection:** [https://github.com/PostScanMail/postman-collection](https://github.com/PostScanMail/postman-collection)

Download, OCR, organize, full-text index, and search your [PostScan Mail](https://www.postscanmail.com) virtual mailbox from the terminal (`psm`) or from AI agents (**Claude Code**, **Claude Desktop**, **OpenAI Codex**, **Google Antigravity / AGY**, Cursor, and any MCP client) over the [Model Context Protocol](https://modelcontextprotocol.io).

PostScan Mail publishes a REST API ([PostScanMail/api-docs](https://github.com/PostScanMail/api-docs)), but no official CLI, SDK, or MCP server. `postscanmail` fills that gap with a **local-first, offline-searchable, iCloud-friendly archive** and production safety guardrails for physical mail.

```text
~/Documents/postscanmail/
├── index.db                                    SQLite + FTS5 index (whole-item + page-level RAG)
├── mail/2026/2026-11/100042 Acme Bank/         one folder per item, organized by year/month
│   ├── scan.pdf   cover.jpg   text.txt   meta.json
└── by-sender/Acme Bank/2026-11-04 100042 -> ../../mail/...   relative symlinks grouped by sender
```

---

## Highlights

- **Local-first & fast**: Every search, read, passage lookup, audit, and page render runs locally and offline against SQLite + FTS5.
- **3-tier OCR pipeline**: Reuses existing PDF text layers (`pdftotext`), falls back to native **Apple Vision** on macOS (`tools/vision_ocr.swift`, compiled on first run), and falls back to **Tesseract** everywhere else.
- **RAG-ready retrieval + vision fallback**: `search_passages` returns the best-matching scanned pages with surrounding context; `view_mail_page` and `view_mail_cover` let multimodal agents visually inspect tables, checkboxes, handwriting, or blurry scans.
- **Safety by design**: Atomic credential-free signed downloads, census integrity verification, `destructiveHint` MCP annotations on `shred_item` / `discard_item`, CLI confirmation prompts, and hard blocks against enabling account-wide `auto_shred` / `auto_discard` via MCP.
- **5 configurable storage destinations**: Store archives locally (`local`/`file://`), on mounted NAS/SMB/NFS shares (`mnt://` with mount verification), over `ftp://`/`ftps://`, over `webdav://`/`webdavs://` (Nextcloud/Synology), or on `s3://` (AWS S3/R2/MinIO/B2) via `MAIL_STORAGE_PATH`.
- **Draft 2020-12 JSON Schemas & BYOM Address Extraction**: Formal schemas for physical mail items, mailing & JSContact 2.0 / USPS Pub 28 postal addresses (`PMB` vs `PO BOX`), 4-layer mail extractions with provenance, RAG passages, audit reports, automation rules, and storage configs—exposed via `schemas/`, `psm schema`, `psm extract` (offline deterministic default or opt-in OpenAI-compatible HTTP BYOM), and MCP (`get_schema`, `save_mail_extraction`, `get_mail_extraction`, `mail_extract` prompt; see [docs/EXTRACTION.md](docs/EXTRACTION.md)).
- **First-class slash commands & skills**: Ships native MCP prompts, `.claude/commands/` for Claude Code, and `.agents/skills/` for Codex and Antigravity.

---

## Quickstart

### Homebrew (macOS & Linux — Recommended)

Installs `psm`, `postscanmail-mcp`, Python, `poppler`, and `tesseract` in one command:

```sh
brew install thoughtpunch/tap/postscanmail

mkdir -p ~/.config/postscanmail
printf 'POSTSCANMAIL_API_KEY=your_api_key_here\n' > ~/.config/postscanmail/.env
chmod 600 ~/.config/postscanmail/.env

psm sync                        # download scans, OCR, organize folders, build FTS5 index
psm stats                       # inspect archive counts and date range
```

### PyPI (`uvx` / `pip`)

Run without cloning or install globally from PyPI (`postscanmail-mcp`):

```sh
# Install poppler + tesseract for PDF rendering and OCR fallback
brew install poppler tesseract          # macOS
# sudo apt-get install poppler-utils tesseract-ocr   # Debian/Ubuntu

# Run on demand with uvx (or install globally with `uv tool install postscanmail-mcp`)
uvx --from postscanmail-mcp psm --version
uvx --from postscanmail-mcp psm sync

# Optional extras: fuzzy sender/date extraction ([extract]) and S3/R2/MinIO ([s3])
uv tool install 'postscanmail-mcp[extract,s3]'
```

> **Upgrading from an older local install of `postscanmail`?** Remove the previous package name before installing `postscanmail-mcp`: `uv tool uninstall postscanmail && uv tool install postscanmail-mcp` (and run `psm schedule install` if you moved your checkout). Note that `uvx postscanmail-mcp` runs the Python MCP server from PyPI, while the experimental TypeScript package under `ts/` (`@thoughtpunch/postscanmail-mcp`) is private and local-only.

### Docker (Optional — Linux, NAS & Homelab)

Multi-arch (`linux/amd64`, `linux/arm64`) slim image with `poppler-utils` and `tesseract-ocr`, non-root `psm` (`1000:1000`), `--read-only` rootfs compatible, and zero bundled LLM weights. See [docs/DOCKER.md](docs/DOCKER.md) and [compose.yaml](compose.yaml):

```sh
docker run --rm --read-only --init \
  --cap-drop ALL --security-opt no-new-privileges:true \
  --tmpfs /tmp:size=256m,mode=1777 \
  --user "$(id -u):$(id -g)" \
  --entrypoint psm \
  -e PSM_ENV_FILE=/run/secrets/postscanmail_env \
  -v "$(pwd)/postscanmail.env:/run/secrets/postscanmail_env:ro" \
  -v "$(pwd)/data:/data" \
  ghcr.io/thoughtpunch/postscanmail-mcp:0.3.0 sync
```

### From Source (`uv`)

```sh
git clone https://github.com/thoughtpunch/postscanmail-mcp.git
cd postscanmail-mcp

cp .env.example .env            # set POSTSCANMAIL_API_KEY=...
uv sync                         # installs Python 3.12+ venv (click, httpx, mcp, rich)
brew install poppler tesseract  # PDF rendering/text tools + OCR fallback (macOS)
# On Debian/Ubuntu: sudo apt-get install poppler-utils tesseract-ocr

uv run psm sync                 # download scans, OCR, organize folders, build FTS5 index
uv run psm stats                # inspect archive counts and date range
```

Optional global install from a local checkout so `psm` and `postscanmail-mcp` are on your `PATH`:

```sh
uv tool install --editable .
```

**Environment options** (see [.env.example](.env.example)):
- `POSTSCANMAIL_API_KEY` (or `PSM_API_KEY`): API key from the PostScan Mail Developer API dashboard.
- `MAIL_STORAGE_PATH` (and optional `MAIL_STORAGE_ENGINE`): Archive destination — supports `local`/`file://`, `mnt://` (mounted NAS/external volumes), `ftp://`/`ftps://`, `webdav://`/`webdavs://`, and `s3://` (see [docs/STORAGE.md](docs/STORAGE.md)).
- `PSM_DATA_DIR`: Local archive / cache directory (defaults to `~/Documents/postscanmail` for local mode, or `~/.cache/postscanmail` for remote storage backends).
- `PSM_LOCAL_STATE_DIR`: Optional local POSIX directory for `index.db` and `.sync.lock` when archiving mail folders onto an SMB/NFS `mnt://` share.
- `PSM_OCR_ENGINE`: Override automatic OCR selection (`vision` or `tesseract`).

---

## MCP Setup (Claude, Codex & Antigravity)

> Your API key stays in `~/.config/postscanmail/.env` (Homebrew) or `.env` (source checkout)—never embed secrets inside MCP client configs.

If installed via **Homebrew**, point clients directly at `$(brew --prefix)/bin/postscanmail-mcp` (e.g. `/opt/homebrew/bin/postscanmail-mcp`):

```sh
claude mcp add --scope user postscanmail -- /opt/homebrew/bin/postscanmail-mcp
codex mcp add postscanmail -- /opt/homebrew/bin/postscanmail-mcp
agy mcp add postscanmail -- /opt/homebrew/bin/postscanmail-mcp
```

If installed via **PyPI (`uvx`)**, clients can launch the server directly without cloning:

```sh
claude mcp add --scope user postscanmail -- uvx postscanmail-mcp
codex mcp add postscanmail -- uvx postscanmail-mcp
agy mcp add postscanmail -- uvx postscanmail-mcp
```

If running via **Docker**, see [examples/mcp/docker-mcp.json](examples/mcp/docker-mcp.json) and [docs/DOCKER.md](docs/DOCKER.md).

If running from a **source checkout (`uv`)**:

### Claude Code

```sh
claude mcp add --scope user postscanmail -- uv run --directory /path/to/postscanmail postscanmail-mcp
claude mcp list
```

### OpenAI Codex

```sh
codex mcp add postscanmail -- uv run --directory /path/to/postscanmail postscanmail-mcp
codex mcp list
```

### Google Antigravity (AGY)

```sh
agy mcp add postscanmail -- uv run --directory /path/to/postscanmail postscanmail-mcp
agy mcp list
```

### Claude Desktop (and generic JSON MCP clients)

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (use the absolute path from `which uv` for GUI apps):

```json
{
  "mcpServers": {
    "postscanmail": {
      "command": "/Users/YOU/.local/bin/uv",
      "args": ["run", "--directory", "/path/to/postscanmail", "postscanmail-mcp"]
    }
  }
}
```

Ready-to-copy configs for all clients live in [examples/mcp/](examples/mcp/), and the full tool/resource/prompt catalog is in [docs/MCP.md](docs/MCP.md).

You can also browse `postscanmail-mcp`'s tools, check its quality score, or test it online using MCP Inspector on its [Glama MCP server listing](https://glama.ai/mcp/servers/thoughtpunch/postscanmail-mcp):

<a href="https://glama.ai/mcp/servers/thoughtpunch/postscanmail-mcp">
  <img width="380" height="200" src="https://glama.ai/mcp/servers/thoughtpunch/postscanmail-mcp/badge" alt="postscanmail-mcp MCP server on Glama" />
</a>

### MCP Capabilities Overview

| Category | Capabilities |
| --- | --- |
| **Offline Retrieval, Storage, Extraction & Schemas (15 read-only tools)** | `search_passages`, `search_mail`, `read_mail`, `read_mail_text`, `get_mail`, `list_mail`, `recent_mail`, `view_mail_page`, `view_mail_cover`, `mail_stats`, `list_senders`, `audit_mail`, `storage_info`, `get_schema`, `get_mail_extraction` |
| **Local Archive Writes (2 tools)** | `sync_mail(ocr, limit, force)`, `save_mail_extraction(mail_id, extraction, overwrite)` |
| **Remote API Actions (10 tools)** | `open_items`, `cancel_open_items`, `rescan_item`, `cancel_rescan_item`, `shred_item` *(destructive)*, `cancel_shred_items`, `discard_item` *(destructive)*, `cancel_discard_items`, `list_automation_rules`, `set_automation_rule` *(destructive)* |
| **Resources (7)** | `psm://stats`, `psm://storage`, `psm://schemas`, `psm://schemas/{name}`, `psm://mail/{mail_id}/text`, `psm://mail/{mail_id}/meta`, `psm://mail/{mail_id}/schema-doc` |
| **Prompts (5)** | `mail_digest`, `mail_triage`, `mail_search_qa`, `mail_audit`, `mail_extract` |

---

## Slash Commands & Skills

Built-in workflows work out of the box across Claude Code (`.claude/commands/`), Codex & Antigravity (`.agents/skills/`), and any MCP prompt client:

| Command / Skill | Purpose |
| --- | --- |
| `/mail-digest [days]` | Summarize recent mail with deadlines, dollar amounts, and required actions |
| `/mail-triage` | Inspect physical mail held at the facility and recommend forward / keep / shred / discard |
| `/mail-search <question>` | RAG-style Q&A over scanned pages with `(mail_id, page)` citations and visual verification |
| `/mail-audit [low_ppi]` | Report missing PDFs/covers/OCR, thin scans, resolution bands, and held items |
| `/mail-sync [limit]` | Sync the archive and brief newly ingested letters |

See [docs/SLASH_COMMANDS.md](docs/SLASH_COMMANDS.md) for installation into global `~/.claude/commands/` or `~/.gemini/config/skills/`.

---

## CLI Reference (`psm`)

```sh
# Sync & indexing
uv run psm sync                          # pull everything, download new scans, OCR, file, index (idempotent)
uv run psm sync --limit 20               # only process files for the 20 newest items
uv run psm sync --changed-only           # reconcile metadata & process changed or missing content
uv run psm sync --metadata-only          # refresh SQLite metadata without downloading files
uv run psm reindex                       # rebuild FTS5 index from files on disk (offline)

# Search & reading
uv run psm search tax notice             # FTS5 whole-item search (AND default, OR, NOT, "phrase", prefix*)
uv run psm search '"acme bank" OR acme'
uv run psm passages "renewal notice"     # best-matching pages with surrounding text (RAG-style)
uv run psm list --sender acme --since 2026-01-01
uv run psm show 100042 --text            # metadata, AI summary, file paths, and OCR text
uv run psm text 100042 | less            # raw OCR text for piping
uv run psm open 100042                   # open scanned PDF in macOS Preview
uv run psm senders                       # top senders by item count
uv run psm stats                         # archive counts, date range, status breakdown
uv run psm audit                         # scan quality, resolution bands, and held-item report
uv run psm --json list -n 5              # machine-readable JSON for any command

# Storage, Extraction & JSON Schemas
uv run psm storage info                  # inspect active MAIL_STORAGE_PATH engine & destination
uv run psm storage init-mount            # write .psm-volume-id sentinel onto a live mounted mnt:// share
uv run psm storage check                 # verify mount health + sentinel, FTP/WebDAV auth, or S3 bucket
uv run psm storage push                  # mirror archived items and extractions to remote storage backend
uv run psm extract 100042                # offline deterministic JSContact 2.0 / USPS Pub 28 extraction
uv run psm extract --all-missing         # backfill extractions across archived mail
uv run psm schema list                   # list Draft 2020-12 JSON Schemas
uv run psm schema show postal-address    # print PostalAddress schema (or mail-extraction, physical-mail, bundle, ...)
uv run psm schema item 100042            # output one item as a schema-conformant JSON document

# Remote PostScan Mail API actions
uv run psm api rules                     # inspect automation rules
uv run psm api rule auto_ai_summary on   # toggle an automation rule
uv run psm api open 100042               # request open + scan (address_id inferred automatically)
uv run psm api rescan 100042 -c "blurry"
uv run psm api shred 100042              # prompts for confirmation; irreversible
uv run psm api discard 100042            # prompts for confirmation; irreversible
uv run psm api cancel-open|cancel-shred|cancel-discard|cancel-rescan <mail_id>
```

### Daily Background Sync (macOS `launchd`)

```sh
uv run psm schedule install              # daily at 07:30 + once at login
uv run psm schedule status               # check plist, loaded state, last exit code
uv run psm schedule run                  # trigger sync immediately
uv run psm schedule uninstall            # remove launchd agent
tail -f ~/Library/Logs/postscanmail/sync.log
```

---

## Python Library Usage

```python
from postscanmail.config import settings
from postscanmail.api import PostScanMailClient
from postscanmail.store import Store

s = settings()

with PostScanMailClient(s.api_key, s.base_url) as api:  # or call api.close()
    for item in api.iter_items():
        print(item["mail_id"], item["sender_name"])

with Store(s.db_path) as db:
    for hit in db.search("statement"):
        print(hit.mail_id, hit.snippet)
```

---

## Testing & Coverage

The test suite is fast and **100% offline** (HTTP requests use `httpx.MockTransport`; OCR, PDF tools, and `launchctl` are mocked; MCP stdio is tested against an isolated temp directory).

```sh
# Run all tests
uv run python -m unittest discover -s tests -t . -v

# Run with coverage report
uv run coverage run -m unittest discover -s tests -t .
uv run coverage report -m
```

---

## Documentation

| Document | Contents |
| --- | --- |
| [docs/MCP.md](docs/MCP.md) | Complete MCP server reference (27 tools, 7 resources, 5 prompts, client configs) |
| [docs/EXTRACTION.md](docs/EXTRACTION.md) | Standards-based JSContact 2.0 / USPS Pub 28 address & BYOM metadata extraction |
| [docs/DOCKER.md](docs/DOCKER.md) | Optional slim multi-arch Docker & Compose deployment (`ghcr.io/thoughtpunch/postscanmail-mcp`) |
| [docs/STORAGE.md](docs/STORAGE.md) | Configurable storage engines (`local`, `mnt`, `ftp`, `webdav`, `s3`) via `MAIL_STORAGE_PATH` |
| [docs/SCHEMAS.md](docs/SCHEMAS.md) | Draft 2020-12 JSON Schemas for physical mail, addresses, extractions, passages, audits, rules & storage ([schemas/](schemas/)) |
| [docs/SLASH_COMMANDS.md](docs/SLASH_COMMANDS.md) | Slash commands for Claude Code, Codex, Antigravity, and MCP clients |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, Mermaid data-flow diagram, SQLite schema, and safety invariants |
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | Daily `launchd` ingest, scan quality audit, status lifecycle, and physical mail triage |
| [docs/API_NOTES.md](docs/API_NOTES.md) | Observed live PostScan Mail API differences vs. published documentation |
| [CHANGELOG.md](CHANGELOG.md) | Release history |
| [ROADMAP.md](ROADMAP.md) | Planned milestones (`v0.1` pinned, `v0.2`, `v0.3`) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Local development, testing, and PR workflow |
| [CONTRIBUTORS.md](CONTRIBUTORS.md) | Project maintainers and contributors |
| [SECURITY.md](SECURITY.md) | Secret handling, signed URL protections, destructive guardrails, and reporting |
| [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | Community standards |

### TypeScript Companion (`ts/`)

`ts/` contains the earlier Node/TypeScript client, CLI, and MCP server against the same REST API (without the local archive or OCR pipeline):

```sh
cd ts && pnpm install && pnpm run typecheck && pnpm run build
```

---

## Related Projects & Prior Art

### PostScan Mail Ecosystem
- [PostScanMail/api-docs](https://github.com/PostScanMail/api-docs) — Official PostScan Mail Virtual Mailbox Account Docs v2 REST API specification.
- [PostScanMail/api-examples](https://github.com/PostScanMail/api-examples) — Official Node.js, Python, and cURL API examples.
- [PostScanMail/postman-collection](https://github.com/PostScanMail/postman-collection) — Official Postman collection for exploring PostScan Mail endpoints.
- [Kendall-Lang/mailroom-router](https://github.com/Kendall-Lang/mailroom-router) — Phone mail scanner that routes physical mail to PostScan Mail, Anytime Mailbox, or iPostal1.

### Virtual Mailbox CLIs, Archivers & Postal MCP Servers
- [usiegj00/earthclassmail-mcp](https://github.com/usiegj00/earthclassmail-mcp) — MCP server for Earth Class Mail virtual mailboxes.
- [csima/ecm-cli](https://github.com/csima/ecm-cli) — Terminal CLI for managing an Earth Class Mail virtual mailbox.
- [yanokwa/BulkScanDownloader](https://github.com/yanokwa/BulkScanDownloader) — Command-line bulk scan downloader for Earth Class Mail.
- [arbengine/mailbox-mcp](https://github.com/arbengine/mailbox-mcp) — Postal mail API and MCP server (`mailbox.bot`) giving AI agents a street address plus inbound/outbound mail.
- [optimize-overseas/lob-mcp](https://github.com/optimize-overseas/lob-mcp) — MCP server for the Lob API to verify addresses and send physical letters, postcards, and checks.

### Self-Hosted Document / Mail Archives & MCPs
- [paperless-ngx/paperless-ngx](https://github.com/paperless-ngx/paperless-ngx) — Open-source self-hosted document management system with OCR, tagging, and full-text search.
- [clusterzx/paperless-ai](https://github.com/clusterzx/paperless-ai) — AI companion for Paperless-ngx with automated tagging, local OCR, cited Q&A, and MCP support.
- Paperless-ngx MCP servers: [baruchiro/paperless-mcp](https://github.com/baruchiro/paperless-mcp), [barryw/PaperlessMCP](https://github.com/barryw/PaperlessMCP), [freeformz/paperless-ngx-mcp](https://github.com/freeformz/paperless-ngx-mcp), and [cubinet-code/paperless-ngx-mcp](https://github.com/cubinet-code/paperless-ngx-mcp).
- [s1t5/mail-archiver](https://github.com/s1t5/mail-archiver) — Self-hosted email archiver with full-text search, export, and read-only MCP access.

### USPS Informed Delivery & Physical Mail Automations
- [moralmunky/Home-Assistant-Mail-And-Packages](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages) — Home Assistant integration extracting USPS Informed Delivery mail images and package counts.
- [thejeffreystone/usps2mqtt](https://github.com/thejeffreystone/usps2mqtt) & [aneisch/informed-delivery-home-assistant](https://github.com/aneisch/informed-delivery-home-assistant) — IMAP-based USPS Informed Delivery bridges to MQTT and Home Assistant.
- [taslim/usps-mail-alerts](https://github.com/taslim/usps-mail-alerts) — Automates reminders from USPS Informed Delivery digest emails.

---

## License

MIT — see [LICENSE](LICENSE).

<!-- mcp-name: io.github.thoughtpunch/postscanmail-mcp -->
