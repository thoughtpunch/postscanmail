"""Pluggable storage backends for archived physical mail.

Supports five destinations via MAIL_STORAGE_PATH (and optional MAIL_STORAGE_ENGINE):
  1. local  — Local filesystem directory (plain path or file:///...)
  2. mnt    — Mounted NAS / SMB / NFS / external volume (mnt:///Volumes/... or MAIL_STORAGE_ENGINE=mnt)
  3. ftp    — Remote FTP / FTPS server (ftp://host/path or ftps://host/path)
  4. webdav — WebDAV / Nextcloud / OwnCloud / Synology (webdav:// or webdavs://)
  5. s3     — Amazon S3 / R2 / MinIO / B2 object storage (s3://bucket/prefix)
"""

from __future__ import annotations

import ftplib
import os
import posixpath
import ssl
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit, urlunsplit

import httpx

StorageEngine = Literal["local", "mnt", "ftp", "webdav", "s3"]
SUPPORTED_ENGINES: tuple[StorageEngine, ...] = ("local", "mnt", "ftp", "webdav", "s3")
MOUNT_SENTINEL = ".psm-volume-id"


def redact_storage_uri(uri: str) -> str:
    """Strip embedded credentials and query tokens from a storage path or URI."""
    if "://" not in uri:
        return uri
    parts = urlsplit(uri)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    netloc = f"{host}:{parts.port}" if parts.port else host
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def detect_engine(storage_path: str, explicit_engine: str | None = None) -> StorageEngine:
    """Resolve the storage engine from explicit override or MAIL_STORAGE_PATH scheme."""
    if explicit_engine:
        eng = explicit_engine.strip().lower()
        aliases = {"file": "local", "files": "local", "fs": "local", "mount": "mnt", "ftps": "ftp", "webdavs": "webdav"}
        eng = aliases.get(eng, eng)
        if eng not in SUPPORTED_ENGINES:
            raise ValueError(f"Unsupported storage engine {explicit_engine!r}; choose from {', '.join(SUPPORTED_ENGINES)}")
        return eng  # type: ignore[return-value]

    lower = storage_path.strip().lower()
    if lower.startswith(("ftp://", "ftps://")):
        return "ftp"
    if lower.startswith(("webdav://", "webdavs://")):
        return "webdav"
    if lower.startswith("s3://"):
        return "s3"
    if lower.startswith(("mnt://", "mount://")):
        return "mnt"
    return "local"


def _local_path_from_uri(storage_path: str) -> Path:
    lower = storage_path.strip().lower()
    for prefix in ("file://", "mnt://", "mount://"):
        if lower.startswith(prefix):
            parts = urlsplit(storage_path)
            raw = unquote(parts.path)
            if parts.netloc and parts.netloc != "localhost":
                raw = f"/{parts.netloc}{raw}"
            return Path(raw).expanduser()
    return Path(storage_path).expanduser()


def _iter_uploadable_files(local_dir: Path) -> list[Path]:
    """Return regular, non-hidden, non-symlink files inside local_dir."""
    return [
        p
        for p in sorted(local_dir.iterdir())
        if not p.name.startswith(".") and not p.is_symlink() and p.is_file()
    ]


def _nearest_existing(path: Path) -> Path:
    cur = path
    while not cur.exists() and cur != cur.parent:
        cur = cur.parent
    return cur


@dataclass(frozen=True)
class StorageSpec:
    engine: StorageEngine
    raw_path: str
    local_cache_dir: Path
    endpoint_url: str | None = None
    username: str | None = None
    password: str | None = None
    region: str | None = None

    @property
    def redacted_path(self) -> str:
        return redact_storage_uri(self.raw_path)

    @property
    def is_remote(self) -> bool:
        return self.engine in ("ftp", "webdav", "s3")

    def to_dict(self, *, verified: bool | None = None, supports_symlinks: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {
            "engine": self.engine,
            "path": self.redacted_path,
            "local_cache_dir": str(self.local_cache_dir),
            "remote": self.is_remote,
            "supports_symlinks": supports_symlinks,
            "supported_engines": list(SUPPORTED_ENGINES),
        }
        if self.endpoint_url:
            out["endpoint_url"] = redact_storage_uri(self.endpoint_url)
        if verified is not None:
            out["verified"] = verified
        return out


class StorageBackend(ABC):
    """Abstract archive destination for physical mail files."""

    supports_symlinks: bool = True

    def __init__(self, spec: StorageSpec):
        self.spec = spec

    @abstractmethod
    def check(self) -> dict[str, Any]:
        """Read-only verification of destination reachability / mount health."""

    @abstractmethod
    def sync_item_dir(self, local_dir: Path, rel_dir: str) -> list[str]:
        """Mirror an archived item's files to the destination. Returns uploaded relative file keys."""

    def upload_file(self, local_path: Path, rel_path: str) -> str:
        """Upload a single file to a relative destination key (remote backends override)."""
        return rel_path

    def info(self) -> dict[str, Any]:
        return self.spec.to_dict(supports_symlinks=self.supports_symlinks)


class LocalStorageBackend(StorageBackend):
    """Local filesystem directory (file:// or plain path)."""

    supports_symlinks = True

    def __init__(self, spec: StorageSpec):
        super().__init__(spec)
        self.root = _local_path_from_uri(spec.raw_path)

    def check(self) -> dict[str, Any]:
        probe = _nearest_existing(self.root)
        writable = os.access(probe, os.W_OK)
        return {
            **self.spec.to_dict(verified=writable, supports_symlinks=True),
            "resolved_path": str(self.root),
            "exists": self.root.exists(),
            "writable": writable,
        }

    def sync_item_dir(self, local_dir: Path, rel_dir: str) -> list[str]:
        return []


class MountStorageBackend(LocalStorageBackend):
    """Mounted external volume / NAS / SMB / NFS / FUSE destination (mnt:// or MAIL_STORAGE_ENGINE=mnt).

    Verifies an ancestor mount point is mounted, a `.psm-volume-id` sentinel exists on the live
    volume (created once via `psm storage init-mount`), and the destination is writable before any
    write so detached NAS shares or container bind mounts never silently fill the local disk.
    """

    supports_symlinks = False

    def _find_mount_root(self) -> Path | None:
        cur = self.root.resolve(strict=False)
        while True:
            if cur.exists() and cur.is_mount():
                return cur
            if cur == cur.parent:
                return None
            cur = cur.parent

    def _require_mounted(self) -> Path:
        mount_root = self._find_mount_root()
        mounted = mount_root is not None and mount_root != Path(mount_root.anchor)
        if not mounted:
            raise RuntimeError(f"Mount destination {self.root} is not mounted on a separate volume")
        return mount_root

    def init_mount(self) -> dict[str, Any]:
        """Initialize the volume sentinel `.psm-volume-id` on a live mounted share (idempotent)."""
        self._require_mounted()
        self.root.mkdir(parents=True, exist_ok=True)
        sentinel = self.root / MOUNT_SENTINEL
        if sentinel.is_symlink():
            raise RuntimeError(f"Refusing to use symlinked mount sentinel {sentinel}")
        if not sentinel.is_file() or not sentinel.read_text(encoding="utf-8", errors="replace").strip():
            sentinel.write_text(f"{uuid.uuid4()}\n", encoding="utf-8")
        return self.check()

    def check(self) -> dict[str, Any]:
        mount_root = self._require_mounted()
        sentinel = self.root / MOUNT_SENTINEL
        if sentinel.is_symlink() or not sentinel.is_file():
            raise RuntimeError(
                f"Mount sentinel {sentinel} not found; run 'psm storage init-mount' while the volume is mounted"
            )
        volume_id = sentinel.read_text(encoding="utf-8", errors="replace").strip()
        if not volume_id:
            raise RuntimeError(
                f"Mount sentinel {sentinel} is empty; run 'psm storage init-mount' while the volume is mounted"
            )
        writable = os.access(self.root, os.W_OK)
        if not writable:
            raise RuntimeError(f"Mount destination {self.root} is not writable")
        return {
            **self.spec.to_dict(verified=True, supports_symlinks=False),
            "resolved_path": str(self.root),
            "mount_point": str(mount_root),
            "sentinel": str(sentinel),
            "volume_id": volume_id,
            "exists": True,
            "writable": True,
        }


class FtpStorageBackend(StorageBackend):
    """Remote FTP / FTPS destination (ftp:// or ftps://) using stdlib ftplib."""

    supports_symlinks = False

    def __init__(self, spec: StorageSpec):
        super().__init__(spec)
        parts = urlsplit(spec.raw_path)
        if not parts.hostname:
            raise ValueError("FTP storage URI must include a hostname (e.g. ftps://nas.local/mail)")
        self.use_tls = parts.scheme.lower() == "ftps"
        self.host = parts.hostname
        self.port = parts.port or 21
        self.base_dir = unquote(parts.path).rstrip("/") or "/"
        self.username = spec.username or unquote(parts.username or "") or "anonymous"
        self.password = spec.password if spec.password is not None else unquote(parts.password or "")

    def _connect(self) -> ftplib.FTP:
        ftp: ftplib.FTP = (
            ftplib.FTP_TLS(context=ssl.create_default_context()) if self.use_tls else ftplib.FTP()
        )
        ftp.connect(self.host, self.port, timeout=30)
        ftp.login(self.username, self.password)
        if self.use_tls:
            ftp.prot_p()  # type: ignore[attr-defined]
        return ftp

    @staticmethod
    def _close_ftp(ftp: ftplib.FTP) -> None:
        try:
            ftp.quit()
        except Exception:
            ftp.close()

    @staticmethod
    def _ensure_dirs(ftp: ftplib.FTP, remote_dir: str) -> None:
        cur = ""
        for part in [p for p in remote_dir.split("/") if p]:
            cur = f"{cur}/{part}"
            try:
                ftp.mkd(cur)
            except ftplib.error_perm:
                pass

    def check(self) -> dict[str, Any]:
        ftp = self._connect()
        try:
            ftp.cwd(self.base_dir)
        finally:
            self._close_ftp(ftp)
        return {**self.spec.to_dict(verified=True, supports_symlinks=False), "tls": self.use_tls}

    def sync_item_dir(self, local_dir: Path, rel_dir: str) -> list[str]:
        uploaded: list[str] = []
        remote_dir = posixpath.join(self.base_dir, rel_dir.replace("\\", "/"))
        ftp = self._connect()
        try:
            self._ensure_dirs(ftp, remote_dir)
            ftp.cwd(remote_dir)
            for path in _iter_uploadable_files(local_dir):
                with path.open("rb") as fh:
                    ftp.storbinary(f"STOR {path.name}", fh)
                uploaded.append(posixpath.join(rel_dir, path.name))
        finally:
            self._close_ftp(ftp)
        return uploaded

    def upload_file(self, local_path: Path, rel_path: str) -> str:
        rel_posix = rel_path.replace("\\", "/").lstrip("/")
        rel_dir, name = posixpath.split(rel_posix)
        remote_dir = posixpath.join(self.base_dir, rel_dir) if rel_dir else self.base_dir
        ftp = self._connect()
        try:
            self._ensure_dirs(ftp, remote_dir)
            ftp.cwd(remote_dir)
            with local_path.open("rb") as fh:
                ftp.storbinary(f"STOR {name}", fh)
        finally:
            self._close_ftp(ftp)
        return rel_posix


class WebDavStorageBackend(StorageBackend):
    """WebDAV / Nextcloud / OwnCloud / Synology destination (webdav://, webdavs://, https://) over httpx."""

    supports_symlinks = False

    def __init__(self, spec: StorageSpec):
        super().__init__(spec)
        parts = urlsplit(spec.raw_path)
        if not parts.hostname:
            raise ValueError("WebDAV storage URI must include a hostname (e.g. webdavs://cloud.example/dav/mail)")
        http_scheme = "https" if parts.scheme.lower() in ("webdavs", "https") else "http"
        host = f"{parts.hostname}:{parts.port}" if parts.port else parts.hostname
        self.base_url = urlunsplit((http_scheme, host, parts.path.rstrip("/"), "", ""))
        self.username = spec.username or unquote(parts.username or "")
        self.password = spec.password if spec.password is not None else unquote(parts.password or "")

    def _client(self) -> httpx.Client:
        auth = (self.username, self.password) if self.username else None
        return httpx.Client(auth=auth, timeout=60.0)

    def _mkcol_chain(self, client: httpx.Client, rel_dir: str) -> None:
        cur = self.base_url
        for part in [p for p in rel_dir.replace("\\", "/").split("/") if p]:
            cur = f"{cur}/{quote(part, safe='')}"
            r = client.request("MKCOL", cur)
            if r.status_code not in (200, 201, 204, 301, 405):
                raise RuntimeError(f"WebDAV MKCOL failed for {part} (HTTP {r.status_code})")

    def check(self) -> dict[str, Any]:
        with self._client() as client:
            r = client.request("OPTIONS", self.base_url)
            if not (200 <= r.status_code < 300):
                raise RuntimeError(f"WebDAV check failed (HTTP {r.status_code})")
        return {**self.spec.to_dict(verified=True, supports_symlinks=False), "http_status": r.status_code}

    def sync_item_dir(self, local_dir: Path, rel_dir: str) -> list[str]:
        uploaded: list[str] = []
        segments = [quote(p, safe="") for p in rel_dir.replace("\\", "/").strip("/").split("/") if p]
        with self._client() as client:
            self._mkcol_chain(client, rel_dir)
            base = "/".join([self.base_url, *segments])
            for path in _iter_uploadable_files(local_dir):
                target_url = f"{base}/{quote(path.name, safe='')}"
                r = client.put(target_url, content=path.read_bytes())
                if not (200 <= r.status_code < 300):
                    raise RuntimeError(f"WebDAV PUT failed for {path.name} (HTTP {r.status_code})")
                uploaded.append(posixpath.join(rel_dir, path.name))
        return uploaded

    def upload_file(self, local_path: Path, rel_path: str) -> str:
        rel_posix = rel_path.replace("\\", "/").lstrip("/")
        rel_dir, name = posixpath.split(rel_posix)
        segments = [quote(p, safe="") for p in rel_dir.split("/") if p]
        with self._client() as client:
            if rel_dir:
                self._mkcol_chain(client, rel_dir)
            base = "/".join([self.base_url, *segments]) if segments else self.base_url
            r = client.put(f"{base}/{quote(name, safe='')}", content=local_path.read_bytes())
            if not (200 <= r.status_code < 300):
                raise RuntimeError(f"WebDAV PUT failed for {name} (HTTP {r.status_code})")
        return rel_posix


class S3StorageBackend(StorageBackend):
    """Amazon S3 / R2 / MinIO / Backblaze B2 object storage (s3://bucket/prefix).

    Uses optional `boto3` when installed (`pip install boto3` or `uv add boto3`).
    """

    supports_symlinks = False

    def __init__(self, spec: StorageSpec):
        super().__init__(spec)
        parts = urlsplit(spec.raw_path)
        if not parts.netloc:
            raise ValueError("S3 storage URI must include a bucket name (e.g. s3://my-bucket/postscanmail)")
        self.bucket = parts.netloc
        self.prefix = parts.path.strip("/")
        self._lock = threading.Lock()
        self._client_instance: Any = None

    def _s3_client(self) -> Any:
        with self._lock:
            if self._client_instance is not None:
                return self._client_instance
            try:
                import boto3  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError("S3 storage backend requires optional dependency 'boto3' (install with: uv add boto3)") from exc
            session_kwargs: dict[str, Any] = {}
            if self.spec.username:
                session_kwargs["aws_access_key_id"] = self.spec.username
            if self.spec.password is not None:
                session_kwargs["aws_secret_access_key"] = self.spec.password
            if self.spec.region:
                session_kwargs["region_name"] = self.spec.region
            session = boto3.session.Session(**session_kwargs)
            client_kwargs: dict[str, Any] = {}
            if self.spec.endpoint_url:
                client_kwargs["endpoint_url"] = self.spec.endpoint_url
            self._client_instance = session.client("s3", **client_kwargs)
            return self._client_instance

    def _key(self, rel_dir: str, filename: str) -> str:
        rel = posixpath.join(rel_dir.replace("\\", "/").strip("/"), filename)
        return f"{self.prefix}/{rel}" if self.prefix else rel

    def check(self) -> dict[str, Any]:
        s3 = self._s3_client()
        s3.head_bucket(Bucket=self.bucket)
        return {**self.spec.to_dict(verified=True, supports_symlinks=False), "bucket": self.bucket, "prefix": self.prefix}

    def sync_item_dir(self, local_dir: Path, rel_dir: str) -> list[str]:
        s3 = self._s3_client()
        uploaded: list[str] = []
        for path in _iter_uploadable_files(local_dir):
            key = self._key(rel_dir, path.name)
            s3.upload_file(str(path), self.bucket, key)
            uploaded.append(key)
        return uploaded

    def upload_file(self, local_path: Path, rel_path: str) -> str:
        rel_posix = rel_path.replace("\\", "/").lstrip("/")
        rel_dir, name = posixpath.split(rel_posix)
        key = self._key(rel_dir, name) if rel_dir else (f"{self.prefix}/{name}" if self.prefix else name)
        self._s3_client().upload_file(str(local_path), self.bucket, key)
        return key


def build_storage(spec: StorageSpec) -> StorageBackend:
    """Instantiate the configured StorageBackend for a StorageSpec."""
    backends: dict[StorageEngine, type[StorageBackend]] = {
        "local": LocalStorageBackend,
        "mnt": MountStorageBackend,
        "ftp": FtpStorageBackend,
        "webdav": WebDavStorageBackend,
        "s3": S3StorageBackend,
    }
    return backends[spec.engine](spec)
