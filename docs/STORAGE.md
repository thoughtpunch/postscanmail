# Storage Backends (`MAIL_STORAGE_PATH`)

`postscanmail` supports five configurable archive destinations via `MAIL_STORAGE_PATH` (and optional `MAIL_STORAGE_ENGINE`). For backward compatibility, `PSM_DATA_DIR` continues to work when `MAIL_STORAGE_PATH` is unset.

## Supported Destinations

| Engine | `MAIL_STORAGE_PATH` Examples | Notes |
| --- | --- | --- |
| **`local`** *(default)* | `~/Documents/postscanmail`, `/data/mail`, `file:///data/mail` | Local filesystem, iCloud Drive, Dropbox, or Syncthing folder. Preserves relative `by-sender/` symlinks. |
| **`mnt`** | `mnt:///Volumes/NAS/postscanmail` or `/mnt/mail` + `MAIL_STORAGE_ENGINE=mnt` | Mounted SMB/NFS/NAS/FUSE/external volume. Verifies an ancestor mount point is mounted, a `.psm-volume-id` sentinel exists (created once via `psm storage init-mount`), and the destination is writable before any write so detached shares or container bind mounts never silently fill the local disk. Skips symlinks cleanly for FAT/exFAT/SMB compatibility. |
| **`ftp`** | `ftps://nas.local/postscanmail`, `ftp://nas.local:2121/mail` | Uses Python stdlib `ftplib` (`FTP_TLS` for `ftps://` with `prot_p()`, `FTP` for `ftp://`). Zero extra dependencies. |
| **`webdav`** | `webdavs://cloud.example/dav/mail`, `webdav://nas.local/webdav/mail` | Works with Nextcloud, OwnCloud, Synology NAS, and Fastmail Files over `httpx` (`MKCOL` + `PUT`). Zero extra dependencies. |
| **`s3`** | `s3://my-mail-bucket/postscanmail` | Amazon S3, Cloudflare R2, MinIO, or Backblaze B2 (set `MAIL_STORAGE_ENDPOINT` and `MAIL_STORAGE_REGION`). Install the optional `[s3]` extra (`uv sync --extra s3` or `uv tool install 'postscanmail-mcp[s3]'`). |

## Credentials, Local State & Cache

- **Avoid putting passwords in URIs**: Prefer `MAIL_STORAGE_USER` and `MAIL_STORAGE_PASSWORD` in `.env` or your environment. `storage_info()` and `psm storage info` automatically strip embedded userinfo/query tokens before printing.
- **SQLite state on NAS mounts (`PSM_LOCAL_STATE_DIR`)**: For `mnt://` shares over SMB/NFS (especially inside Docker), set `PSM_LOCAL_STATE_DIR` to a local POSIX directory (e.g. `/var/lib/psm`) so `index.db` and `.sync.lock` stay off the network filesystem while `mail/` and `extractions/` are written to the mounted share.
- **Local staging & search index**: For remote engines (`ftp`, `webdav`, `s3`), SQLite (`index.db`) and OCR staging live locally in `$PSM_DATA_DIR` (default `~/.cache/postscanmail`), while each synced item folder (`scan.pdf`, `cover.jpg`, `text.txt`, `meta.json`) and `extractions/<mail_id>.json` are mirrored to the remote destination.

## CLI & MCP Commands

```sh
uv run psm storage info        # inspect active engine, redacted destination, and cache dir
uv run psm storage init-mount  # write .psm-volume-id sentinel onto a live mounted mnt:// share
uv run psm storage check       # verify mount health + sentinel, FTP/WebDAV auth, or S3 bucket access
uv run psm storage push        # push all locally archived items and extractions to the destination
```

Over MCP:
- Tool: `storage_info(verify=False)`
- Resource: `psm://storage`
