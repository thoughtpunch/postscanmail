"""Configuration: API key, base URL, storage engine/path, and signed-URL redaction."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .storage import StorageBackend, StorageEngine, StorageSpec, _local_path_from_uri, build_storage, detect_engine

DEFAULT_BASE_URL = "https://api.postscanmail.com/api/account-docs/v2"
DEFAULT_DATA_DIR = "~/Documents/postscanmail"
DEFAULT_REMOTE_CACHE_DIR = "~/.cache/postscanmail"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
USER_CONFIG_ENV = Path.home() / ".config" / "postscanmail" / ".env"
_DOTENV_DISALLOWED_KEYS = frozenset({"PSM_BASE_URL"})
_SIGNED_URL_FIELDS = ("cover_image", "pdf_content")


def redact_url(url: str | None) -> str | None:
    """Strip query/fragment credentials from a pre-signed asset URL before persisting or printing."""
    if not url:
        return url
    parts = urlsplit(url)
    if not parts.query and not parts.fragment:
        return url
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def redact_signed_urls(rec: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of an API item record with pre-signed URL query strings removed."""
    cleaned = dict(rec)
    for field in _SIGNED_URL_FIELDS:
        val = cleaned.get(field)
        if isinstance(val, str):
            cleaned[field] = redact_url(val)
    return cleaned


def _dotenv_candidates() -> list[Path]:
    paths: list[Path] = []
    explicit = os.environ.get("PSM_ENV_FILE")
    if explicit:
        paths.append(Path(explicit).expanduser())
    paths.extend((USER_CONFIG_ENV, PROJECT_ROOT / ".env"))
    return paths


def load_dotenv() -> None:
    """Load trusted .env files without overriding existing env vars or accepting base URL overrides."""
    for candidate in _dotenv_candidates():
        if not candidate.is_file():
            continue
        for raw in candidate.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:]
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if key in _DOTENV_DISALLOWED_KEYS:
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    api_key: str | None
    base_url: str
    data_dir: Path
    storage_engine: StorageEngine = "local"
    storage_path: str | None = None
    storage_endpoint: str | None = None
    storage_user: str | None = None
    storage_password: str | None = None
    storage_region: str | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "index.db"

    @property
    def mail_dir(self) -> Path:
        return self.data_dir / "mail"

    @property
    def by_sender_dir(self) -> Path:
        return self.data_dir / "by-sender"

    @property
    def storage_spec(self) -> StorageSpec:
        return StorageSpec(
            engine=self.storage_engine,
            raw_path=self.storage_path or str(self.data_dir),
            local_cache_dir=self.data_dir,
            endpoint_url=self.storage_endpoint,
            username=self.storage_user,
            password=self.storage_password,
            region=self.storage_region,
        )

    def storage_backend(self) -> StorageBackend:
        return build_storage(self.storage_spec)

    def ensure_storage_ready(self) -> None:
        """Verify mounted volume readiness before any directory creation or SQLite open."""
        if self.storage_engine == "mnt":
            self.storage_backend().check()


def settings() -> Settings:
    load_dotenv()
    api_key = os.environ.get("PSM_API_KEY") or os.environ.get("POSTSCANMAIL_API_KEY")
    base_url = (os.environ.get("PSM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")

    raw_storage_path = os.environ.get("MAIL_STORAGE_PATH")
    explicit_engine = os.environ.get("MAIL_STORAGE_ENGINE")
    env_data_dir = os.environ.get("PSM_DATA_DIR")

    if raw_storage_path:
        engine = detect_engine(raw_storage_path, explicit_engine)
        if engine in ("local", "mnt"):
            data_dir = _local_path_from_uri(raw_storage_path)
        else:
            data_dir = Path(env_data_dir or DEFAULT_REMOTE_CACHE_DIR).expanduser()
        storage_path = raw_storage_path
    else:
        data_dir = Path(env_data_dir or DEFAULT_DATA_DIR).expanduser()
        engine = detect_engine(str(data_dir), explicit_engine)
        storage_path = str(data_dir)

    return Settings(
        api_key=api_key,
        base_url=base_url,
        data_dir=data_dir,
        storage_engine=engine,
        storage_path=storage_path,
        storage_endpoint=os.environ.get("MAIL_STORAGE_ENDPOINT"),
        storage_user=os.environ.get("MAIL_STORAGE_USER"),
        storage_password=os.environ.get("MAIL_STORAGE_PASSWORD"),
        storage_region=os.environ.get("MAIL_STORAGE_REGION"),
    )
