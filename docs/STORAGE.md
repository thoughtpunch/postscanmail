# Storage Backends (`MAIL_STORAGE_PATH`)

`postscanmail` supports five configurable archive destinations via `MAIL_STORAGE_PATH` (and optional `MAIL_STORAGE_ENGINE`). For backward compatibility, `PSM_DATA_DIR` continues to work when `MAIL_STORAGE_PATH` is unset.

## Supported Destinations

| Engine | `MAIL_STORAGE_PATH` Examples | Notes |
| --- | --- | --- |
| **`local`** *(default)* | `~/Documents/postscanmail`, `/data/mail`, `file:///data/mail` | Local filesystem, iCloud Drive, Dropbox, or Syncthing folder. Preserves relative `by-sender/` symlinks. |
| **`mnt`** | `mnt:///Volumes/NAS/postscanmail` or `/mnt/mail` + `MAIL_STORAGE_ENGINE=mnt` | Mounted SMB/NFS/NAS/FUSE/external volume. Verifies an ancestor mount point is mounted before writing so a detached share never silently fills your local boot drive. Skips symlinks cleanly for FAT/exFAT/SMB compatibility. |
| **`ftp`** | `ftps://nas.local/postscanmail`, `ftp://nas.local:2121/mail` | Uses Python stdlib `ftplib` (`FTP_TLS` for `ftps://` with `prot_p()`, `FTP` for `ftp://`). Zero extra dependencies. |
| **`webdav`** | `webdavs://cloud.example/dav/mail`, `webdav://nas.local/webdav/mail` | Works with Nextcloud, OwnCloud, Synology NAS, and Fastmail Files over `httpx` (`MKCOL` + `PUT`). Zero extra dependencies. |
| **`s3`** | `s3://my-mail-bucket/postscanmail` | Amazon S3, Cloudflare R2, MinIO, or Backblaze B2 (set `MAIL_STORAGE_ENDPOINT` and `MAIL_STORAGE_REGION`). Requires optional `boto3` (`uv add boto3`). |

## Credentials & Local Cache

- **Avoid putting passwords in URIs**: Prefer `MAIL_STORAGE_USER` and `MAIL_STORAGE_PASSWORD` in `.env` or your environment. `storage_info()` and `psm storage info` automatically strip embedded userinfo/query tokens before printing.
- **Local staging & search index**: For remote engines (`ftp`, `webdav`, `s3`), SQLite (`index.db`) and OCR staging live locally in `$PSM_DATA_DIR` (default `~/.cache/postscanmail`), while each synced item folder (`scan.pdf`, `cover.jpg`, `text.txt`, `meta.json`) is mirrored to the remote destination.

## CLI & MCP Commands

```sh
uv run psm storage info    # inspect active engine, redacted destination, and cache dir
uv run psm storage check   # verify mount health, FTP/WebDAV auth, or S3 bucket access
uv run psm storage push    # push all locally archived item folders to the destination
```

Over MCP:
- Tool: `storage_info(verify=False)`
- Resource: `psm://storage`
