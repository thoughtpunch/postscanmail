---
description: Summarize recent PostScan Mail items with deadlines, dollar amounts, and action items
argument-hint: "[days, default 14]"
allowed-tools: mcp__postscanmail__recent_mail, mcp__postscanmail__read_mail, mcp__postscanmail__view_mail_page, mcp__postscanmail__view_mail_cover, mcp__postscanmail__sync_mail
---

Generate a concise digest of physical mail updated over the requested lookback window: `$ARGUMENTS` (default: `14` days if empty).

1. Call `recent_mail(days=<N>)` to retrieve recent provider status changes.
2. For each relevant item, call `read_mail(mail_id)` to review metadata, AI summary, and OCR text.
3. If OCR text looks garbled or a table, checkbox, or printed date matters, inspect the scan directly with `view_mail_page(mail_id, page)`.
4. Remember that `received_at` reflects the last provider status change rather than guaranteed physical delivery date—cite the date printed inside the letter whenever available.
5. Group the briefing into:
   - **Action Required** (deadlines, amounts due, response instructions, `mail_id`)
   - **Informational** (statements, confirmations, notices)
   - **Shred / Discard Candidates** (informational only; never call destructive tools without explicit confirmation)
