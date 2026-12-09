"""PostScan Mail: download, OCR, organize, index and search your virtual mailbox."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("postscanmail-mcp")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0.3.1"
