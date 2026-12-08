---
name: mail-digest
description: >-
  Summarize recent PostScan Mail items with deadlines, dollar amounts, and
  recommended follow-up actions. Use when the user invokes /mail-digest or asks
  for a summary of recent physical mail.
---

# Mail Digest

Produce a structured briefing of recent physical mail from the `postscanmail` MCP server.

## Procedure

1. Determine the lookback window (default `14` days unless the user specifies another period).
2. Call `recent_mail(days=<N>)`. If the user asks to fetch fresh mail first, call `sync_mail()` before `recent_mail`.
3. For each relevant item, call `read_mail(mail_id)`.
4. If OCR is unclear or layout/dates matter, call `view_mail_page(mail_id, page)`.
5. Cite printed letter dates (since `received_at` tracks the latest provider status update).
6. Output a concise briefing grouped into:
   - **Action Required** (deadlines, amounts due, next steps, `mail_id`)
   - **Informational**
   - **Shred / Discard Candidates** (informational only; never call destructive tools without confirmation)
