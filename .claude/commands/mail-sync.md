---
description: Sync the local PostScan Mail archive with the live API and summarize newly ingested mail
argument-hint: "[limit]"
allowed-tools: mcp__postscanmail__sync_mail, mcp__postscanmail__read_mail, mcp__postscanmail__mail_stats
---

Refresh the local PostScan Mail archive and summarize any newly ingested items. Optional limit: `$ARGUMENTS`.

1. Call `sync_mail()` (if an integer limit was supplied in `$ARGUMENTS`, pass `limit=<N>`).
2. Report `seen`, `new`, `downloaded`, `ocr`, `new_ids`, and whether any `errors` occurred.
3. For each `mail_id` listed in `new_ids`, call `read_mail(mail_id)` and summarize the letter clearly with printed dates, deadlines, dollar amounts, and recommended actions.
4. If `new_ids` is empty, report that the archive is already up to date (do not summarize older items from `recent_mail` as newly ingested).
