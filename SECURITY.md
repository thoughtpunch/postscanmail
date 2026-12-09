# Security Policy

Physical mail contains highly sensitive personal, financial, tax, medical, and legal information. `postscanmail` is designed with local-first storage, signed-URL redaction, and explicit destructive-action guardrails.

## Security & Privacy Model

1. **API keys stay out of client configs**: `POSTSCANMAIL_API_KEY` is read from trusted `.env` files (`$PSM_ENV_FILE`, `~/.config/postscanmail/.env`, or the repository root `.env`) or process environment variables—never from arbitrary working directories and never stored in MCP JSON/TOML client configs. Base URL overrides (`PSM_BASE_URL`) are ignored in `.env` files and require HTTPS without embedded credentials.
2. **Signed asset URLs are redacted**: PostScan Mail's `cover_image` and `pdf_content` URLs grant temporary unauthenticated download access. `postscanmail` validates same-origin HTTPS before downloading, omits `x-api-key` on media requests, enforces a 128 MiB size cap, validates PDF/JPEG/PNG headers and trailers, writes atomically via `os.replace`, and strips query/signature tokens before saving `meta.json`, writing SQLite `raw` JSON, or printing `psm api items`.
3. **Destructive actions are explicitly guarded**:
   - `shred_item` and `discard_item` carry `destructiveHint=True` in MCP and default to a non-executing confirmation preview (`confirmed_by_user=False`). Physical destruction only executes when `confirmed_by_user=True` is explicitly passed after user confirmation.
   - CLI `psm api shred` / `psm api discard` require interactive confirmation (and `ts/` requires `--yes`).
   - Account-wide destructive automation toggles (`auto_shred`, `auto_discard`) are blocked from being enabled via MCP and require explicit owner confirmation in the CLI.
4. **Where your data lives & flows**:
   - By default, `PSM_DATA_DIR` points to `~/Documents/postscanmail`, which syncs with iCloud Drive on macOS if Desktop & Documents sync is enabled. Set `PSM_DATA_DIR` to a local non-synced directory (for example `~/postscanmail-data`) if you prefer strictly local-only storage.
   - When connected to an AI client over MCP, text snippets, OCR text, and rendered page images returned by retrieval tools are sent to your configured AI model provider just like any other MCP tool result.

## Supported Versions

| Version | Supported |
| --- | --- |
| `0.1.x` | Yes |
| `< 0.1.0` | No |

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Use GitHub's private vulnerability reporting feature at
[thoughtpunch/postscanmail-mcp/security/advisories/new](https://github.com/thoughtpunch/postscanmail-mcp/security/advisories/new)
with:

- A description of the issue and potential impact
- Steps to reproduce (without including real API keys or real mail scans)
- Any suggested fix or mitigation

Maintainers will review and respond on a best-effort basis as promptly as possible.
