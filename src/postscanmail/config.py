"""Configuration: API key, base URL, data directory, and signed-URL redaction."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

DEFAULT_BASE_URL = "https://api.postscanmail.com/api/account-docs/v2"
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

    @property
    def db_path(self) -> Path:
        return self.data_dir / "index.db"

    @property
    def mail_dir(self) -> Path:
        return self.data_dir / "mail"

    @property
    def by_sender_dir(self) -> Path:
        return self.data_dir / "by-sender"


def settings() -> Settings:
    load_dotenv()
    api_key = os.environ.get("PSM_API_KEY") or os.environ.get("POSTSCANMAIL_API_KEY")
    base_url = (os.environ.get("PSM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
    data_dir = Path(os.environ.get("PSM_DATA_DIR") or "~/Documents/postscanmail").expanduser()
    return Settings(api_key=api_key, base_url=base_url, data_dir=data_dir)
