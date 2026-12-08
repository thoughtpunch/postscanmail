---
name: mail-triage
description: >-
  Inspect physical mail items still held at the PostScan Mail facility and
  recommend keep, forward, shred, or discard actions. Use when the user invokes
  /mail-triage or asks to clean up held mail.
---

# Mail Triage

Guide the user through deciding what to do with physical mail currently held at the PostScan Mail facility.

## Procedure

1. Call `audit_mail()` and inspect every item listed under `held_at_facility` (including `Scan Complete` and any `Pending` states).
2. Call `read_mail(mail_id)` for each held item, using `view_mail_page` / `view_mail_cover` when OCR is thin or ambiguous.
3. Classify every held item:
   - **Forward** — checks, cards, certificates, legal originals (handled in the PostScan Mail web app).
   - **Keep** — originals tied to open disputes, tax notices, or pending deadlines.
   - **Shred** — statements, bills, or notices with sensitive account/PII data.
   - **Discard** — pure junk mail containing no personal information.
4. Present a markdown table (`mail_id`, status, printed date, sender, summary, recommendation).
5. Stop and wait for explicit confirmation naming specific `mail_id`s before calling `shred_item` or `discard_item` with `confirmed_by_user=True`.
