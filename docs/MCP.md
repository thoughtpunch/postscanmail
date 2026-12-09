# MCP Server Reference

> **Unofficial & Unaffiliated:** This MCP server is an independent community project and is in no way affiliated with or endorsed by PostScan Mail. We make no claim to the "PostScan Mail" trademark. For official API docs and examples to build your own integration, see [PostScanMail/api-docs](https://github.com/PostScanMail/api-docs), [PostScanMail/api-examples](https://github.com/PostScanMail/api-examples), and [PostScanMail/postman-collection](https://github.com/PostScanMail/postman-collection).

`postscanmail-mcp` exposes your local OCR'd PostScan Mail archive and the PostScan Mail REST API over stdio using the [Model Context Protocol (MCP)](https://modelcontextprotocol.io).

All local retrieval tools run **completely offline** against the SQLite + FTS5 archive (`~/Documents/postscanmail/index.db` or `$PSM_DATA_DIR/index.db`). Only `sync_mail` and the remote action tools contact the PostScan Mail API.

---

## Client Setup

> **Secret hygiene:** `POSTSCANMAIL_API_KEY` is read automatically from `~/.config/postscanmail/.env` (Homebrew installs), `.env` in the repository root, or your environment. Do **not** embed API keys in MCP client configuration files.

### Homebrew Installs (macOS & Linux)

If you installed via `brew install thoughtpunch/tap/postscanmail`, register the linked binary directly (use `/usr/local/bin/postscanmail-mcp` on Intel macOS):

```sh
claude mcp add --scope user postscanmail -- /opt/homebrew/bin/postscanmail-mcp
codex mcp add postscanmail -- /opt/homebrew/bin/postscanmail-mcp
agy mcp add postscanmail -- /opt/homebrew/bin/postscanmail-mcp
```

### PyPI (`uvx`) Installs

If you prefer running straight from PyPI without cloning:

```sh
claude mcp add --scope user postscanmail -- uvx postscanmail-mcp
codex mcp add postscanmail -- uvx postscanmail-mcp
agy mcp add postscanmail -- uvx postscanmail-mcp
```

### Docker Installs

See [examples/mcp/docker-mcp.json](../examples/mcp/docker-mcp.json) and [docs/DOCKER.md](DOCKER.md) for a hardened `--read-only` stdio container configuration.

### Claude Code (Source Checkout)

Register globally across all projects (user scope):

```sh
claude mcp add --scope user postscanmail -- uv run --directory /path/to/postscanmail postscanmail-mcp
claude mcp list
```

Or add a project-scoped `.mcp.json` using [examples/mcp/claude-code.mcp.json](../examples/mcp/claude-code.mcp.json).

### Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (use the absolute path to `uv`, since GUI apps do not inherit your shell `PATH`; see [examples/mcp/claude-desktop.json](../examples/mcp/claude-desktop.json)):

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

### OpenAI Codex

Register via CLI:

```sh
codex mcp add postscanmail -- uv run --directory /path/to/postscanmail postscanmail-mcp
codex mcp list
```

Or add to `~/.codex/config.toml` (see [examples/mcp/codex.config.toml](../examples/mcp/codex.config.toml)):

```toml
[mcp_servers.postscanmail]
command = "uv"
args = ["run", "--directory", "/path/to/postscanmail", "postscanmail-mcp"]
```

### Google Antigravity (AGY)

Register via CLI:

```sh
agy mcp add postscanmail -- uv run --directory /path/to/postscanmail postscanmail-mcp
agy mcp list
```

Or add to `~/.gemini/config/mcp_config.json` (see [examples/mcp/antigravity.mcp_config.json](../examples/mcp/antigravity.mcp_config.json)):

```json
{
  "mcpServers": {
    "postscanmail": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/postscanmail", "postscanmail-mcp"]
    }
  }
}
```

### Cursor, OpenCode & Other MCP Clients

Use any stdio MCP configuration pointing to:
- **Command**: `uv` (or absolute path from `which uv`)
- **Args**: `["run", "--directory", "/path/to/postscanmail", "postscanmail-mcp"]`

---

## Tools (27)

### Local Archive Retrieval, Storage & Schemas (Read-Only, Offline, Fast)

| Tool | Annotations | Description |
| --- | --- | --- |
| `search_passages(query, limit=10)` | `readOnlyHint` | RAG-style page-level FTS5 search with surrounding context. Best for answering specific content questions. |
| `search_mail(query, limit=20)` | `readOnlyHint` | Ranked whole-item FTS5 search across sender names, AI summaries, and OCR text. Best for "which letters mention X?". |
| `read_mail(mail_id, max_chars=40000)` | `readOnlyHint` | Full item metadata, AI summary, and OCR text (pages separated by `\f`), plus `truncated` flag. |
| `read_mail_text(mail_id, max_chars=20000)` | `readOnlyHint` | Raw OCR text of one scanned item. |
| `get_mail(mail_id)` | `readOnlyHint` | Item metadata, AI summary, and local file paths. |
| `list_mail(limit=50, offset=0, sender, status, since, until)` | `readOnlyHint` | List archived items newest-first with optional substring and `YYYY-MM-DD` filters. |
| `recent_mail(days=14, limit=50)` | `readOnlyHint` | Items whose provider status changed within the last `N` days. (Delivery dates require printed-letter or arrival evidence.) |
| `view_mail_page(mail_id, page=1, dpi=110)` | `readOnlyHint` | Render a 1-based scanned PDF page as PNG (`dpi` clamped to `50..200`) for visual inspection of tables, checkboxes, handwriting, or blurry OCR. |
| `view_mail_cover(mail_id)` | `readOnlyHint` | Return the envelope/cover photo image. |
| `mail_stats()` | `readOnlyHint` | Archive counts, date range, status breakdown, and data directory. |
| `list_senders(limit=50)` | `readOnlyHint` | Senders ranked by total item count and latest status date. |
| `audit_mail(low_ppi=100, thin_chars=300)` | `readOnlyHint` | Scan-quality and completeness report: missing PDFs/covers/text, thin OCR, envelope-only scans, resolution bands, and held items. |
| `storage_info(verify=False)` | `readOnlyHint` | Return the active `MAIL_STORAGE_PATH` engine (`local`, `mnt`, `ftp`, `webdav`, `s3`), redacted destination, and cache dir; set `verify=True` to test connectivity/mount status. |
| `get_schema(name="bundle")` | `readOnlyHint` | Return a Draft 2020-12 JSON Schema (`physical-mail`, `mailing-address`, `mail-passage`, `mail-audit`, `storage-config`, `automation-rule`, or `bundle`). |

### Archive Sync

| Tool | Description |
| --- | --- |
| `sync_mail(ocr=True, limit=None, force=False)` | Pull latest items from PostScan Mail, download missing scans/covers atomically, run OCR, update `by-sender` symlinks, and refresh FTS5 indices. Idempotent. |

### Remote PostScan Mail API Actions

| Tool | Annotations | Description |
| --- | --- | --- |
| `list_automation_rules()` | `readOnlyHint` | Per-user `auto_scan`, `auto_shred`, `auto_discard`, `auto_ai_summary` flags. |
| `set_automation_rule(automation_name, is_active)` | `destructiveHint` | Toggle an account-wide rule. Enabling `auto_shred` or `auto_discard` is blocked over MCP and must be confirmed interactively in the CLI or web portal. |
| `open_items(mail_ids, address_id=None)` | `openWorldHint` | Ask the mail center to open and scan unopened envelopes (grouped per item's `address_id`; may incur scan fees). |
| `cancel_open_items(mail_ids, address_id=None)` | — | Cancel pending open-and-scan requests. |
| `rescan_item(mail_id, rescan_type=2, comment=None, address_id=None)` | `openWorldHint` | Request a rescan (e.g., blurry pages). |
| `cancel_rescan_item(mail_id, address_id=None)` | — | Cancel a pending rescan request. |
| `shred_item(mail_id, delete_digital_copy=False, address_id=None, confirmed_by_user=False)` | `destructiveHint` | **IRREVERSIBLE:** Defaults to a dry-run preview (`confirmed_by_user=False`). Only shreds after explicit user confirmation and `confirmed_by_user=True`. |
| `cancel_shred_items(mail_ids, address_id=None)` | — | Cancel pending shred requests. |
| `discard_item(mail_id, delete_digital_copy=False, address_id=None, confirmed_by_user=False)` | `destructiveHint` | **IRREVERSIBLE:** Defaults to a dry-run preview (`confirmed_by_user=False`). Only recycles after explicit user confirmation and `confirmed_by_user=True`. |
| `cancel_discard_items(mail_ids, address_id=None)` | — | Cancel pending discard requests. |

---

## Resources (7)

| URI | MIME Type | Description |
| --- | --- | --- |
| `psm://stats` | `application/json` | Live JSON archive statistics summary. |
| `psm://storage` | `application/json` | Active storage engine & redacted destination configuration. |
| `psm://schemas` | `application/json` | Catalog of all Draft 2020-12 JSON Schemas exposed by this server. |
| `psm://schemas/{name}` | `application/schema+json` | Draft 2020-12 JSON Schema for a specific entity or `bundle`. |
| `psm://mail/{mail_id}/text` | `text/plain` | Complete OCR text of a mail item (up to 10M chars). |
| `psm://mail/{mail_id}/meta` | `application/json` | Item metadata and AI summary as formatted JSON. |
| `psm://mail/{mail_id}/schema-doc` | `application/json` | Schema-conformant `PhysicalMailItem` JSON document (including nested `MailingAddress` and archive state). |

---

## Prompts (4)

MCP prompts appear as slash commands in MCP-capable clients (for example `/mcp__postscanmail__mail_digest` in Claude Code):

| Prompt | Arguments | Purpose |
| --- | --- | --- |
| `mail_digest` | `days=14` | Summarize recent mail with deadlines, amounts due, and next actions. |
| `mail_triage` | — | Review items held at the facility and recommend forward/keep/shred/discard safely. |
| `mail_search_qa` | `question` | RAG-style Q&A over scanned mail with `(mail_id, page)` citations. |
| `mail_audit` | `low_ppi=100` | Audit scan completeness, OCR coverage, resolution, and held items. |

---

## Troubleshooting

- **`uv` not found in GUI clients (Claude Desktop)**: Use the full path from `which uv` (typically `/Users/<you>/.local/bin/uv` or `/opt/homebrew/bin/uv`).
- **`pdftoppm failed` on `view_mail_page`**: Install Poppler (`brew install poppler` on macOS, `apt install poppler-utils` on Debian/Ubuntu).
- **Empty archive**: Run `uv run psm sync` or call `sync_mail()` once after setting `POSTSCANMAIL_API_KEY` in `.env`.
- **Testing against an isolated archive**: Set `PSM_DATA_DIR=/tmp/test-psm` in the server environment when running test harnesses.
