# PostScan Mail Live API Field Notes

The live PostScan Mail Account Docs v2 API (`https://api.postscanmail.com/api/account-docs/v2`) diverges from the published spec at [PostScanMail/api-docs](https://github.com/PostScanMail/api-docs) in several important ways. `src/postscanmail/api.py` encodes the observed live behavior.

## Observed Divergences

| Area | Published Docs | Observed Live API |
| --- | --- | --- |
| **Auth header** | Various examples (plus an obsolete blog post referencing `/v1/mailboxes` with Bearer auth) | Single `x-api-key: <key>` header. `/v1/mailboxes` does not exist. |
| **Paginated lists** | Bare Laravel paginator object | Wrapped in `{"status": 1, "data": {<Laravel paginator>}}`. Empty pages may contain the string sentinel `"No items are received yet."` inside `data`. |
| **Error responses** | `{"code": ..., "message": ...}` | `{"status": 0, "errors": [{"code": ..., "msg": ..., "uuid": ...}]}` (sometimes with HTTP 200!). |
| **`address_id` type** | String | Integer (e.g. `9001`). No "list addresses" endpoint exists—read `address_id` off items. |
| **Filtering & Webhooks** | — | No webhooks and no server-side search/filter query params on `GET /items`; `sync` polls paginated `GET /items` (20 items/page, `sort_order=asc|desc`). |
| **Signed media URLs** | Documented as asset links | `cover_image` and `pdf_content` are pre-signed URLs that work **without** `x-api-key`. Signatures rotate on each poll; never log them or use query params for change detection. |
| **`received_at` semantics** | Implies receipt date | Reflects the timestamp of the **last provider status change** (e.g. shredding/recycling updates it), not guaranteed physical arrival date. Always inspect the date printed inside the letter. |
| **`rescan_type`** | Undocumented integer | Official examples pass `2` (used as default in `psm api rescan` and `rescan_item`). |
| **Forwarding** | — | Not exposed in the public Account Docs v2 API; request physical mail forwarding in the PostScan Mail web portal. |
