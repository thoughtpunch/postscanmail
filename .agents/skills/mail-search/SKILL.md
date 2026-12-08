---
name: mail-search
description: >-
  Answer questions from scanned physical mail using RAG-style passage search,
  full-text reads, and visual page verification with exact citations. Use when
  the user invokes /mail-search or asks a factual question about past mail.
---

# Mail Search & Q&A

Retrieve authoritative answers from the local PostScan Mail FTS5 archive.

## Procedure

1. Run `search_passages(query)` with targeted FTS5 operators (`AND`, `OR`, `NOT`, `"phrase"`, `prefix*`).
2. Run `search_mail(query)` if a full list of matching letters is needed.
3. Read full context with `read_mail(mail_id)` on the strongest hits.
4. Visually double-check numbers, tables, checkboxes, or low-quality scans with `view_mail_page(mail_id, page)`.
5. Cite every claim with `(mail_id <id>, p.<page>)` and include the date printed on the letter.
