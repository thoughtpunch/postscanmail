"""Scan-quality audit over the local archive.

For each item: do we have the PDF, cover and text; how many pages; embedded image resolution
(PostScan Mail's PDFs embed one JPEG per page on an A4 canvas, typically ~127 ppi); whether the
PDF looks like an envelope-only scan; and whether the item is still physically at the facility.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .store import Store

GONE_STATUSES = ("Shred Complete", "Recycle Complete", "Forward Complete", "Discard Complete")


@dataclass
class AuditRow:
    mail_id: str
    received: str
    status: str | None
    sender: str | None
    has_pdf: bool
    has_cover: bool
    pages: int | None
    text_chars: int
    min_ppi: int | None
    envelope_only: bool
    held: bool


def _images(pdf: str) -> list[tuple[int, int, int]]:
    """(width, height, x-ppi) for each embedded image, via poppler's pdfimages."""
    try:
        out = subprocess.run(["pdfimages", "-list", pdf], capture_output=True, text=True)
    except FileNotFoundError:
        return []
    rows = []
    for line in out.stdout.splitlines()[2:]:
        f = line.split()
        if len(f) >= 14 and f[2] == "image" and f[12].isdigit():
            rows.append((int(f[3]), int(f[4]), int(f[12])))
    return rows


def _provider_inventory(store: Store) -> set[str] | None:
    has_table = store.db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_inventory'"
    ).fetchone()
    if not has_table:
        return None
    return {r[0] for r in store.db.execute("SELECT mail_id FROM provider_inventory").fetchall()}


def audit(store: Store) -> list[AuditRow]:
    inventory = _provider_inventory(store)
    rows = []
    for r in store.db.execute("SELECT * FROM items ORDER BY received_at DESC").fetchall():
        pdf_file = store.media_path(r, "pdf_path")
        pdf = str(pdf_file) if pdf_file is not None else None
        text_on_disk = store.media_path(r, "text_path") is not None
        text_chars = (r["text_chars"] or 0) if text_on_disk else 0
        imgs = _images(pdf) if pdf else []
        in_account = inventory is None or r["mail_id"] in inventory
        rows.append(
            AuditRow(
                mail_id=r["mail_id"],
                received=(r["received_at"] or "")[:10],
                status=r["status"],
                sender=r["sender"],
                has_pdf=pdf is not None,
                has_cover=store.media_path(r, "cover_path") is not None,
                pages=r["pages"],
                text_chars=text_chars,
                min_ppi=min((p for _, _, p in imgs), default=None),
                envelope_only=bool(imgs) and all(h > 0 and w / h > 1.6 for w, h, _ in imgs),
                held=bool(r["status"]) and r["status"] not in GONE_STATUSES and in_account,
            )
        )
    return rows


def summary(rows: list[AuditRow], low_ppi: int = 100, thin_chars: int = 300) -> dict[str, Any]:
    def band(p: int | None) -> str:
        if p is None:
            return "unknown"
        return "very_low_<100" if p < 100 else "standard_100-140" if p < 140 else "good_140+"

    from collections import Counter

    return {
        "items": len(rows),
        "missing_pdf": [r.mail_id for r in rows if not r.has_pdf],
        "missing_cover": [r.mail_id for r in rows if not r.has_cover],
        "missing_text": [r.mail_id for r in rows if r.text_chars == 0],
        "thin_text": [r.mail_id for r in rows if r.has_pdf and r.text_chars < thin_chars],
        "envelope_only": [r.mail_id for r in rows if r.envelope_only],
        "resolution_bands": dict(Counter(band(r.min_ppi) for r in rows)),
        "low_res": [asdict(r) for r in rows if r.min_ppi is not None and r.min_ppi < low_ppi],
        "held_at_facility": [asdict(r) for r in rows if r.held],
        "status_counts": dict(Counter(r.status for r in rows)),
    }
