---
name: mail-audit
description: >-
  Audit local PostScan Mail archive completeness, OCR coverage, scan resolution,
  envelope-only items, and held physical mail. Use when the user invokes
  /mail-audit or asks to check archive health.
---

# Mail Archive Audit

Evaluate the integrity and scan quality of the local PostScan Mail archive.

## Procedure

1. Call `mail_stats()` and `audit_mail(low_ppi=100)` (or the user's requested PPI threshold).
2. Summarize:
   - Total items, date range, and status breakdown.
   - Missing PDFs, missing cover images, missing OCR text, and thin OCR text.
   - Envelope-only scans and low-resolution scans.
   - Items still held at the facility.
3. Recommend concrete follow-up actions (`sync_mail`, `open_items`, or `rescan_item` for unreadable held items).
