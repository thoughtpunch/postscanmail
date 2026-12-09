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
_DOTENV_ALLOWED_KEYS = frozenset({
    "PSM_API_KEY",
    "POSTSCANMAIL_API_KEY",
    "PSM_DATA_DIR",
    "MAIL_STORAGE_PATH",
    "MAIL_STORAGE_ENGINE",
    "MAIL_STORAGE_ENDPOINT",
    "MAIL_STORAGE_USER",
    "MAIL_STORAGE_PASSWORD",
    "MAIL_STORAGE_REGION",
    "PSM_OCR_ENGINE",
    "PSM_LLM_MODEL",
    "PSM_LLM_API_KEY",
    "PSM_SENDER_MATCH_THRESHOLD",
})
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


def _candidate_data_roots() -> list[Path]:
    roots: list[Path] = []
    raw_storage = os.environ.get("MAIL_STORAGE_PATH")
    if raw_storage and detect_engine(raw_storage, os.environ.get("MAIL_STORAGE_ENGINE")) in ("local", "mnt"):
        roots.append(_local_path_from_uri(raw_storage).resolve())
    env_data = os.environ.get("PSM_DATA_DIR")
    if env_data:
        roots.append(Path(env_data).expanduser().resolve())
    roots.append(Path(DEFAULT_DATA_DIR).expanduser().resolve())
    return roots


def _inside_any_root(candidate: Path, roots: list[Path]) -> bool:
    resolved = candidate.resolve()
    return any(resolved.is_relative_to(r) for r in roots)


def load_dotenv() -> None:
    """Load allowlisted keys from trusted .env files, refusing any file inside the archive data dir."""
    data_roots = _candidate_data_roots()
    for candidate in _dotenv_candidates():
        if not candidate.is_file() or _inside_any_root(candidate, data_roots):
            continue
        for raw in candidate.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:]
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if key not in _DOTENV_ALLOWED_KEYS:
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
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_insecure_hosts: tuple[str, ...] = ()
    local_state_dir: Path | None = None

    @property
    def state_dir(self) -> Path:
        return self.local_state_dir if self.local_state_dir is not None else self.data_dir

    @property
    def db_path(self) -> Path:
        return self.state_dir / "index.db"

    @property
    def lock_path(self) -> Path:
        return self.state_dir / ".sync.lock"

    @property
    def mail_dir(self) -> Path:
        return self.data_dir / "mail"

    @property
    def by_sender_dir(self) -> Path:
        return self.data_dir / "by-sender"

    @property
    def extractions_dir(self) -> Path:
        return self.data_dir / "extractions"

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
            res = self.storage_backend().check()
            if not res.get("verified"):
                raise RuntimeError(f"Mount destination {self.data_dir} is not ready")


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

    raw_insecure = os.environ.get("PSM_LLM_INSECURE_HOSTS") or ""
    insecure_hosts = tuple(h.strip().lower() for h in raw_insecure.split(",") if h.strip())
    llm_base = (os.environ.get("PSM_LLM_BASE_URL") or "").strip().rstrip("/") or None
    raw_state_dir = (os.environ.get("PSM_LOCAL_STATE_DIR") or "").strip()
    local_state_dir = Path(raw_state_dir).expanduser() if raw_state_dir else None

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
        llm_base_url=llm_base,
        llm_model=(os.environ.get("PSM_LLM_MODEL") or "").strip() or None,
        llm_api_key=(os.environ.get("PSM_LLM_API_KEY") or "").strip() or None,
        llm_insecure_hosts=insecure_hosts,
        local_state_dir=local_state_dir,
    )
