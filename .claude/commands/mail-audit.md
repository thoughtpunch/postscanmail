---
description: Audit PostScan Mail archive health, scan resolution, missing OCR, and held items
argument-hint: "[low_ppi, default 100]"
allowed-tools: mcp__postscanmail__audit_mail, mcp__postscanmail__mail_stats, mcp__postscanmail__list_senders
---

Run a full archive health and scan-quality audit using PPI threshold `$ARGUMENTS` (default: `100` if empty).

1. Call `mail_stats()` and `audit_mail(low_ppi=<N>)`.
2. Report:
   - Total archived items, date range, and status distribution.
   - Missing PDFs, missing covers, missing OCR text, and thin OCR items.
   - Envelope-only scans and low-resolution scans below the threshold.
   - Count of items still physically held at the facility.
3. Recommend concrete follow-up steps (e.g., `sync_mail`, `open_items`, or `rescan_item` for unreadable held items).
