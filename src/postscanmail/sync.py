"""Sync: pull every item from the API, download files, OCR, file into folders, index."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
from urllib.parse import urlsplit
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx

from . import archive
from .api import PostScanMailClient, PostScanMailError
from .config import Settings
from .storage import StorageBackend
from .store import Store

log = logging.getLogger("postscanmail.sync")


@dataclass
class SyncReport:
    seen: int = 0
    new: int = 0
    downloaded: int = 0
    ocr: int = 0
    uploaded: int = 0
    new_ids: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _revision(rec):
    # Provider signatures rotate; their query parameters carry no revision information.
    return (
        rec.get("pdf_metadata"),
        rec.get("sender_name"),
        rec.get("address_id"),
        rec.get("ai_summary"),
        tuple(urlsplit(rec.get(k) or "").path for k in ("cover_image", "pdf_content")),
    )


def _census(client):
    for attempt in range(3):
        try:
            records = list(client.iter_items("desc"))
            for rec in records:
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", str(rec["mail_id"])):
                    raise ValueError("Invalid provider item identity")
                received = (rec.get("pdf_metadata") or {}).get("received_at")
                if received and not re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", str(received)):
                    raise ValueError("Invalid provider date")
            return records
        except (RuntimeError, httpx.HTTPError, PostScanMailError) as exc:
            if isinstance(exc, PostScanMailError) and exc.http_status < 500:
                raise
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def _write_text(path: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".tmp-", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    tmp.replace(path)


def process_item(
    client: PostScanMailClient,
    store: Store,
    s: Settings,
    rec: dict[str, Any],
    *,
    ocr: bool = True,
    force: bool = False,
    storage: StorageBackend | None = None,
) -> dict[str, Any]:
    """Download cover + PDF, extract text, write meta, link by sender, mirror to storage, index. Idempotent."""
    mail_id = str(rec["mail_id"])
    backend = storage or s.storage_backend()
    dest = archive.item_dir(s.mail_dir, rec)
    dest.mkdir(parents=True, exist_ok=True)
    row = store.get(mail_id)
    out: dict[str, Any] = {"mail_id": mail_id, "downloaded": False, "ocr": False, "uploaded": 0}

    archive.write_meta(dest, rec)
    if backend.supports_symlinks:
        archive.link_by_sender(s.by_sender_dir, rec, dest)

    cover = dest / "cover.jpg"
    if rec.get("cover_image") and (force or not cover.is_file()):
        client.download(rec["cover_image"], cover)

    pdf = dest / "scan.pdf"
    if rec.get("pdf_content") and (force or not pdf.is_file()):
        client.download(rec["pdf_content"], pdf)
        out["downloaded"] = True

    rel_dir = dest.relative_to(s.data_dir).as_posix()
    fields: dict[str, Any] = {
        "dir": rel_dir,
        "cover_path": cover.relative_to(s.data_dir).as_posix() if cover.is_file() else None,
        "pdf_path": pdf.relative_to(s.data_dir).as_posix() if pdf.is_file() else None,
    }

    text_file = dest / "text.txt"
    fingerprint = dest / ".ocr-sha256"
    digest = ""
    if pdf.is_file():
        with pdf.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
    changed = fingerprint.is_file() and fingerprint.read_text().strip() != digest
    need_text = pdf.is_file() and ocr and (changed or (out["downloaded"] and not fingerprint.is_file()) or not text_file.is_file() or not (row and row["text_chars"]))
    if need_text:
        text, engine = archive.extract_text(pdf)
        text = archive.clean_text(text)
        _write_text(text_file, text)
        fields.update(
            text_path=text_file.relative_to(s.data_dir).as_posix(),
            text_chars=len(text.strip()),
            ocr_engine=engine,
            pages=archive.pdf_pages(pdf),
        )
        out["ocr"] = engine != "pdftotext"
    elif text_file.is_file():
        fields.update(
            text_path=text_file.relative_to(s.data_dir).as_posix(),
            text_chars=len(text_file.read_text(errors="replace").strip()),
        )
        if row and not row["pages"]:
            fields["pages"] = archive.pdf_pages(pdf) if pdf.is_file() else None

    if ocr and pdf.is_file() and text_file.is_file():
        if not fingerprint.is_file() or fingerprint.read_text().strip() != digest:
            _write_text(fingerprint, digest)
    remote_marker = dest / ".remote-synced"
    if backend.spec.is_remote and (out["downloaded"] or out["ocr"] or force or not remote_marker.is_file()):
        out["uploaded"] = len(backend.sync_item_dir(dest, rel_dir))
        _write_text(remote_marker, digest or "synced")
    store.set_files(mail_id, **fields)
    store.reindex_fts(mail_id)
    return out


def _sync_locked(
    client: PostScanMailClient,
    store: Store,
    s: Settings,
    *,
    ocr: bool = True,
    force: bool = False,
    reconcile_files: bool = False,
    changed_only: bool = False,
    metadata_only: bool = False,
    on_inventory: Callable[[SyncReport, set[str]], None] | None = None,
    workers: int = 4,
    limit: int | None = None,
    progress: Callable[[str], None] | None = None,
) -> SyncReport:
    report = SyncReport()
    say = progress or (lambda m: None)
    backend = s.storage_backend()
    s.mail_dir.mkdir(parents=True, exist_ok=True)

    records = _census(client)
    report.seen = len(records)
    candidates = []
    refresh = set()
    # Keep the last complete provider census distinct from the historical archive.
    store.db.execute("CREATE TABLE IF NOT EXISTS provider_inventory(mail_id TEXT PRIMARY KEY)")
    store.db.execute("CREATE TABLE IF NOT EXISTS media_revision(mail_id TEXT PRIMARY KEY, revision TEXT, checked REAL)")
    revisions = {}
    for rec in records:
        key = str(rec["mail_id"])
        row = store.get(key)
        revision = hashlib.sha256(json.dumps(_revision(rec), sort_keys=True).encode()).hexdigest()
        revisions[key] = revision
        done = store.db.execute("SELECT revision,checked FROM media_revision WHERE mail_id=?", (key,)).fetchone()
        changed = done is not None and done[0] != revision
        if done is None and row and row["raw"]:
            changed = _revision(json.loads(row["raw"])) != _revision(rec)
        # Scatter revalidation of otherwise silent replacements over a month.
        rotation = int(hashlib.sha256(key.encode()).hexdigest()[:8],16) % 28
        due = reconcile_files and rotation == int(time.time() // 86400) % 28 and (
            done is None or done[1] < time.time() - 86400)
        if done is None and row and changed:
            with store.db:
                store.db.execute("INSERT OR IGNORE INTO media_revision VALUES(?,?,0)", (key,"pending"))
        if changed or due:
            refresh.add(key)
        dest = archive.item_dir(s.mail_dir, rec)
        pdf_file = dest / "scan.pdf"
        fp_file = dest / ".ocr-sha256"
        stale_ocr = False
        if ocr and pdf_file.is_file():
            with pdf_file.open("rb") as fh:
                cur_digest = hashlib.file_digest(fh, "sha256").hexdigest()
            stale_ocr = not fp_file.is_file() or fp_file.read_text().strip() != cur_digest
        missing_media = (
            (bool(rec.get("pdf_content")) and not pdf_file.is_file())
            or (bool(rec.get("cover_image")) and not (dest / "cover.jpg").is_file())
            or (bool(rec.get("pdf_content")) and (not row or not row["text_chars"] or not (dest / "text.txt").is_file()))
            or stale_ocr
        )
        if changed or due or done is None or missing_media:
            candidates.append(rec)
        if not row:
            report.new += 1
            report.new_ids.append(key)
        store.upsert_item(rec)
    with store.db:
        store.db.execute("DELETE FROM provider_inventory")
        store.db.executemany("INSERT INTO provider_inventory VALUES(?)", ((k,) for k in revisions))
    if on_inventory is not None:
        on_inventory(report, set(revisions))
    if metadata_only:
        return report
    if changed_only:
        records = candidates
    say(f"{report.seen} items in account ({report.new} new); processing files")
    if limit:
        records = records[:limit]

    # A fresh Store per worker: sqlite connections are not shared across threads.
    def work(rec: dict[str, Any]) -> dict[str, Any]:
        st = Store(s.db_path, data_dir=s.data_dir)
        try:
            key = str(rec["mail_id"])
            result = process_item(client, st, s, rec, ocr=ocr, force=force or key in refresh, storage=backend)
            with st.db:
                st.db.execute("INSERT OR REPLACE INTO media_revision VALUES(?,?,?)", (key, revisions[key], time.time()))
            return result
        finally:
            st.close()

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(work, r): r for r in records}
        for fut in as_completed(futures):
            rec = futures[fut]
            done += 1
            try:
                res = fut.result()
                report.downloaded += res["downloaded"]
                report.ocr += res["ocr"]
                report.uploaded += res["uploaded"]
                if res["downloaded"] or res["ocr"]:
                    say(f"[{done}/{len(records)}] {rec['mail_id']} {rec.get('sender_name') or ''}  dl={res['downloaded']} ocr={res['ocr']}")
            except Exception as e:  # keep going; report at the end
                safe_error = f"network download or local media processing failed ({type(e).__name__})"
                msg = f"{rec['mail_id']}: {safe_error}"
                report.errors.append(msg)
                log.warning(msg)
                say(f"[{done}/{len(records)}] ERROR {msg}")
    if backend.spec.is_remote:
        report.uploaded += _mirror_dirty_extractions(s, backend, force=force)
    return report


def _extraction_mirror_state_path(s: Settings) -> Path:
    return s.extractions_dir / ".remote-extractions-synced.json"


def _mirror_dirty_extractions(s: Settings, backend: StorageBackend, *, force: bool = False) -> int:
    """Mirror new or updated extractions/<mail_id>.json files to remote storage, clearing dirty state only on success."""
    ext_dir = s.extractions_dir
    if not ext_dir.is_dir():
        return 0
    state_path = _extraction_mirror_state_path(s)
    synced: dict[str, str] = {}
    if state_path.is_file() and not state_path.is_symlink():
        try:
            loaded = json.loads(state_path.read_text())
            if isinstance(loaded, dict):
                synced = {str(k): str(v) for k, v in loaded.items()}
        except (OSError, ValueError):
            synced = {}
    uploaded = 0
    dirty = False
    for path in sorted(ext_dir.iterdir()):
        if path.name.startswith(".") or path.suffix != ".json" or path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as fh:
            digest = hashlib.file_digest(fh, "sha256").hexdigest()
        if not force and synced.get(path.name) == digest:
            continue
        backend.upload_file(path, f"extractions/{path.name}")
        synced[path.name] = digest
        uploaded += 1
        dirty = True
    if dirty:
        _write_text(state_path, json.dumps(synced, indent=2, sort_keys=True) + "\n")
    return uploaded


def _cleanup_stale_temps(directory: Path) -> None:
    if not directory.is_dir():
        return
    for tmp in directory.glob(".tmp-*"):
        if not tmp.is_symlink() and tmp.is_file():
            tmp.unlink(missing_ok=True)


def _acquire_lock(s: Settings, *, timeout: float = 0.0):
    s.ensure_storage_ready()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.state_dir.mkdir(parents=True, exist_ok=True)
    lock = s.lock_path
    handle = lock.open("a")
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _cleanup_stale_temps(s.extractions_dir)
            return handle
        except BlockingIOError:
            if time.monotonic() >= deadline:
                handle.close()
                raise RuntimeError("Another sync or storage push is already running") from None
            time.sleep(0.05)


def sync(client, store, s, **options):
    with _acquire_lock(s):
        return _sync_locked(client, store, s, **options)


def _contained_dir(root: Path, rel_dir: str) -> Path:
    base = root.resolve()
    target = (base / rel_dir).resolve()
    if not target.is_relative_to(base) or target == base:
        raise ValueError(f"Refusing to access path outside archive root: {rel_dir}")
    return target


def push_to_storage(store: Store, s: Settings, storage: StorageBackend | None = None) -> dict[str, int]:
    """Push all locally archived item folders and extractions to the configured storage destination."""
    with _acquire_lock(s):
        backend = storage or s.storage_backend()
        items = 0
        files = 0
        for row in store.db.execute("SELECT dir FROM items WHERE dir IS NOT NULL").fetchall():
            rel_dir = row["dir"]
            local_dir = _contained_dir(s.data_dir, rel_dir)
            if local_dir.is_dir():
                files += len(backend.sync_item_dir(local_dir, rel_dir))
                items += 1
        if backend.spec.is_remote:
            files += _mirror_dirty_extractions(s, backend, force=True)
        return {"items": items, "files_uploaded": files}


def reindex_all(store: Store, s: Settings) -> int:
    """Rebuild FTS5 index and extractions table from disk under .sync.lock."""
    from .extract import ingest_extractions_from_disk

    with _acquire_lock(s):
        if s.mail_dir.is_dir():
            for meta_path in sorted(s.mail_dir.rglob("meta.json")):
                dest = meta_path.parent
                rec = load_meta(meta_path)
                mail_id = str(rec["mail_id"])
                existing = store.get(mail_id)
                if existing is None:
                    store.upsert_item(rec)
                pdf = dest / "scan.pdf"
                cover = dest / "cover.jpg"
                text_file = dest / "text.txt"
                fields: dict[str, Any] = {
                    "dir": dest.relative_to(s.data_dir).as_posix(),
                    "cover_path": cover.relative_to(s.data_dir).as_posix() if cover.is_file() else None,
                    "pdf_path": pdf.relative_to(s.data_dir).as_posix() if pdf.is_file() else None,
                }
                if text_file.is_file():
                    fields["text_path"] = text_file.relative_to(s.data_dir).as_posix()
                    fields["text_chars"] = len(text_file.read_text(errors="replace").strip())
                if pdf.is_file() and (existing is None or not existing["pages"]):
                    fields["pages"] = archive.pdf_pages(pdf)
                store.set_files(mail_id, **fields)
        ingest_extractions_from_disk(store, s)
        n = 0
        for row in store.db.execute("SELECT mail_id FROM items").fetchall():
            store.reindex_fts(row["mail_id"])
            n += 1
        return n


def load_meta(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())
