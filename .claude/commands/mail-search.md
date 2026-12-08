---
description: Search scanned physical mail passages and answer a question with page citations
argument-hint: "<question or FTS5 query>"
allowed-tools: mcp__postscanmail__search_passages, mcp__postscanmail__search_mail, mcp__postscanmail__read_mail, mcp__postscanmail__view_mail_page, mcp__postscanmail__get_mail
---

Answer the following question from my PostScan Mail archive:

> $ARGUMENTS

Workflow:
1. Start with `search_passages` using targeted FTS5 terms (`AND`, `OR`, `NOT`, `"exact phrase"`, `prefix*`).
2. Run `search_mail` if you also need a ranked list of all matching letters.
3. Call `read_mail(mail_id)` on the top matches to verify surrounding context.
4. If dollar amounts, dates, tables, handwriting, or checkboxes could be misread by OCR, verify with `view_mail_page(mail_id, page)`.
5. Cite every factual claim with `(mail_id <id>, p.<page>)` and include the date printed on the letter.
