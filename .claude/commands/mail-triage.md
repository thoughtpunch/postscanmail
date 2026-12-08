---
description: Triage physical mail still held at the PostScan Mail facility (forward, keep, shred, or discard)
allowed-tools: mcp__postscanmail__audit_mail, mcp__postscanmail__list_mail, mcp__postscanmail__read_mail, mcp__postscanmail__view_mail_page, mcp__postscanmail__view_mail_cover
---

Walk me through triaging all physical mail currently held at the PostScan Mail facility (including `Scan Complete` and any `Pending` states).

1. Call `audit_mail()` and inspect every item listed under `held_at_facility`.
2. Call `read_mail(mail_id)` on each held item. Use `view_mail_page(mail_id, page)` or `view_mail_cover(mail_id)` if OCR is thin or ambiguous.
3. Recommend one action per item:
   - **Forward** — checks, bank/ID cards, legal originals, certificates (note: forwarding is done in the PostScan Mail web app).
   - **Keep** — originals tied to open disputes, tax notices, or active deadlines.
   - **Shred** — statements, notices, or letters containing account numbers or personal data.
   - **Discard** — pure junk mail with no personal data.
4. Present a markdown table with `mail_id`, status, printed date, sender, one-line summary, and recommendation.
5. **Safety rule**: Never call `shred_item` or `discard_item` with `confirmed_by_user=True` until I explicitly confirm the specific `mail_id` and sender.
