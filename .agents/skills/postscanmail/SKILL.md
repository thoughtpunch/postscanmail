---
name: postscanmail
description: >-
  Search, read, view, audit, sync, and safely triage physical mail archived from
  PostScan Mail via the postscanmail MCP server or psm CLI. Use when the user asks
  about physical letters, scanned mail, notices, statements, or mailbox actions.
---

# PostScan Mail Operations Skill

Use the `postscanmail` MCP server (or `uv run psm ...` when operating from a shell) to query and manage the user's physical mail archive safely and accurately.

## Retrieval Workflow

1. **Content Q&A**: Start with `search_passages(query)` for RAG-style page-level retrieval with surrounding context.
2. **Letter Discovery**: Use `search_mail(query)` for ranked whole-item matches ("which letters mention X?").
3. **Full Inspection**: Use `read_mail(mail_id)` for metadata, AI summary, and full OCR text (pages separated by `\f`).
4. **Visual Verification**: Call `view_mail_page(mail_id, page, dpi)` or `view_mail_cover(mail_id)` whenever OCR looks garbled, or when tables, checkboxes, signatures, logos, or fine print matter.
5. **Recent Changes**: Use `recent_mail(days)` to inspect recent provider status changes. Remember `received_at` reflects the last provider status change, not guaranteed physical arrival—always prefer the date printed inside the letter.
6. **Health & Triage**: Use `audit_mail()` and `mail_stats()` to check scan completeness, resolution, missing OCR, and items still held at the facility.
7. **Sync**: Call `sync_mail()` if the archive may be stale (a daily macOS launchd job can also keep it synced).

## Safety & Privacy Rules

- **Irreversible destruction**: `shred_item` and `discard_item` physically destroy mail. NEVER call them without explicit user confirmation naming the exact `mail_id` and sender.
- **Account-wide rules**: Never enable `auto_shred` or `auto_discard` via MCP; destructive automation must be confirmed interactively by the owner.
- **Secrets**: Never print `.env`, `POSTSCANMAIL_API_KEY`, or signed `cover_image` / `pdf_content` URLs into logs, commits, or configs.
- **Archive integrity**: Never delete, move, or manually edit files inside `~/Documents/postscanmail` (or `$PSM_DATA_DIR`) outside `psm sync` / `sync_mail`, except through validated `save_mail_extraction` writes (which persist to `extractions/<mail_id>.json` without mutating raw `meta.json`).
