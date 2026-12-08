# Operations guide

How the archive stays current, how to audit it, and how to triage physical mail.

## Daily ingest

`co.thoughtpunch.postscanmail.sync` is a launchd user agent that runs `psm sync -j 4` every day at
07:30 and once at login. Logs: `~/Library/Logs/postscanmail/sync.log` and `sync.err.log`.

```sh
uv run psm schedule status      # installed, loaded, last exit code, schedule
uv run psm schedule run         # run now
uv run psm schedule install --hour 6 --minute 0
```

Each run pulls every page of `GET /items` (20 items per page, e.g. ~15 requests for 300 items), upserts metadata,
downloads any missing PDF or cover, OCRs new PDFs, rewrites `meta.json`, refreshes the by-sender
symlinks, and reindexes. Nothing already on disk is re-downloaded unless `--force` is given.

## Lifecycle of a mail item

Statuses observed from the live API, in rough order:

| Status | Meaning |
|---|---|
| Scan Complete | Opened and scanned; paper still held at the facility |
| Shred Pending / Discard Pending | Destruction requested, not yet done; cancellable |
| Shred Complete | Securely destroyed |
| Recycle Complete | Discarded (recycled) |
| Forward Complete | Mailed to you |

Only items that are not Complete can be acted on. The `received_at` field is the timestamp of the
last status change, not the delivery date: a letter recycled on Nov 9 shows Nov 9 even if it was
delivered in August. Use the date printed in the letter for anything that matters.

## Scan quality audit

```sh
uv run psm audit            # table
uv run psm --json audit     # full report
```

Checks every item for a PDF, a cover image, OCR text, envelope-only scans (all embedded images
wider than tall), embedded image resolution, and whether the paper is still held.

What to expect: PostScan Mail embeds one JPEG per page at roughly 1050 x 1390 px on an A4
canvas, about 127 ppi. Some items are ~150 ppi; forwarded packages and a few older items are
50 to 90 ppi. That is the native data the API serves, so there is no higher-resolution download.
Apple Vision OCR reads the 127 ppi scans reliably, including dollar amounts and account numbers.
A `rescan_item` request can be sent for a held item whose scan is unreadable.

## Triage workflow

1. `uv run psm audit` or the MCP `list_mail(status="Scan Complete")` to see what is held.
2. Read each with `psm show <id> --text` or the MCP `read_mail`; `view_mail_page` when layout matters.
3. Decide per item:
   - **Forward** anything with physical value: checks, cards, certificates, documents needing an original.
   - **Keep** originals tied to open disputes (tax notices with a response deadline).
   - **Shred** financial statements, collection letters, anything with account numbers.
   - **Discard** (recycle) only true junk with no personal data.
4. Act:
   ```sh
   uv run psm api shred <id>               # prompts; keeps the digital copy
   uv run psm api discard <id>
   uv run psm api cancel-shred <id>        # while Shred Pending
   uv run psm sync && uv run psm list --status Pending
   ```
   Forwarding is not in the public API; do it in the PostScan Mail web app.

The MCP tools `shred_item` and `discard_item` do the same: they are annotated destructive and default
to a non-executing preview (`confirmed_by_user=False`), so an agent must confirm the specific `mail_id`
and sender with you before passing `confirmed_by_user=True`. Pass `delete_digital_copy=true` only if
you also want the scan removed from PostScan Mail; the local archive keeps its copy regardless.

## Summarising recent mail with Claude

With the MCP server connected, ask for example: "Summarise all mail from the last 30 days with
deadlines and action items." Claude calls `recent_mail`, then `read_mail` per item. For a specific
question use `search_passages`, which returns the best-matching pages rather than whole letters.

## Backups

The data dir defaults to `~/Documents/postscanmail`, inside iCloud Drive's Desktop & Documents
sync. iCloud preserves the relative `by-sender` symlinks. If iCloud evicts files to free space,
`psm sync` will not re-download them (they still exist as placeholders); open the folder in Finder
to re-hydrate, or set `PSM_DATA_DIR` to a non-iCloud path.

To rebuild the index from files on disk without touching the API: `uv run psm reindex`.
