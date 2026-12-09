# Agent notes

Instructions for any coding agent (Claude Code, OpenAI Codex, Antigravity/AGY, opencode) working in
this repo. `CLAUDE.md` has the project map; this file is about how to behave.

## Before you change things

- Run the tests: `uv run python -m unittest discover -s tests -t . -v`. They are fast and offline.
- Check coverage: `uv run coverage run -m unittest discover -s tests -t . && uv run coverage report -m --fail-under=100`.
- Keep `CHANGELOG.md` (under `## [Unreleased]`) and `README.md` updated as you ship changes, and commit cleanly on a feature branch for a PR into protected `main`.
- The live PostScan Mail API differs from its docs. Trust `src/postscanmail/api.py` and
  `docs/API_NOTES.md` over https://github.com/PostScanMail/api-docs when they disagree.
- The user's real mail archive defaults to `~/Documents/postscanmail` (or `$PSM_DATA_DIR`). Do not
  delete, move, or rewrite files there outside of `psm sync`. Never commit anything from it.
- `.env` holds the API key. Never print it, commit it, or copy it into client configs.

## Using the MCP server as an agent

The server can be registered in Claude Code, Claude Desktop, OpenAI Codex, and Antigravity (AGY)
(see `docs/MCP.md`). For mail questions:

1. `search_passages(query)` for content questions; `search_mail(query)` for "which letters mention X".
2. `read_mail(mail_id)` for the full text; `view_mail_page(mail_id, page)` when OCR looks wrong or
   layout matters (tables, checkboxes, handwriting).
3. `recent_mail(days)` for recent provider status changes (prefer the printed letter date over `received_at`).
4. `audit_mail()` / `mail_stats()` for archive health and held physical items.
5. `sync_mail()` if the archive may be stale (the launchd job runs daily at 07:30).

`shred_item` and `discard_item` destroy physical mail and default to a non-executing confirmation
preview (`confirmed_by_user=False`). Always confirm with the user, naming the specific `mail_id`
and sender, before passing `confirmed_by_user=True`.
