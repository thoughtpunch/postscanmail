"""SQLite index with FTS5 full-text search over sender, AI summary and OCR text."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import redact_signed_urls

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  mail_id        TEXT PRIMARY KEY,
  address_id     TEXT,
  sender         TEXT,
  received_at    TEXT,
  status         TEXT,
  folder         TEXT,
  assigned_user  TEXT,
  city           TEXT,
  state          TEXT,
  postal_code    TEXT,
  ai_summary     TEXT,      -- JSON array of strings
  ai_summary_version TEXT,
  dir            TEXT,      -- archive directory, relative to data_dir
  cover_path     TEXT,
  pdf_path       TEXT,
  text_path      TEXT,
  pages          INTEGER,
  text_chars     INTEGER,
  ocr_engine     TEXT,      -- 'pdftotext' | 'tesseract' | NULL
  raw            TEXT,      -- last raw API record (JSON)
  first_seen_at  TEXT DEFAULT (datetime('now')),
  updated_at     TEXT
);
CREATE INDEX IF NOT EXISTS items_received ON items(received_at DESC);
CREATE INDEX IF NOT EXISTS items_sender ON items(sender);
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
  mail_id UNINDEXED, sender, summary, body, tokenize='porter unicode61'
);
-- one row per scanned page, for passage-level (RAG-style) retrieval
CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
  mail_id UNINDEXED, page UNINDEXED, sender, body, tokenize='porter unicode61'
);
CREATE TABLE IF NOT EXISTS extractions (
  mail_id          TEXT PRIMARY KEY,
  canonical_sender TEXT,
  recipient_name   TEXT,
  printed_date     TEXT,
  document_type    TEXT,
  due_date         TEXT,
  source_revision  TEXT,
  method           TEXT,
  extracted_at     TEXT,
  data_json        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS extractions_sender ON extractions(canonical_sender);
CREATE INDEX IF NOT EXISTS extractions_printed ON extractions(printed_date DESC);
CREATE INDEX IF NOT EXISTS extractions_doctype ON extractions(document_type);
"""


@dataclass
class Hit:
    mail_id: str
    sender: str | None
    received_at: str | None
    status: str | None
    snippet: str
    rank: float


@dataclass
class Passage:
    mail_id: str
    page: int
    sender: str | None
    received_at: str | None
    text: str
    rank: float


def resolve_media_path(data_dir: Path, raw_path: str | None, *, rel_dir: str | None = None) -> Path | None:
    """Resolve a stored relative or legacy absolute media path strictly within data_dir."""
    if not raw_path:
        return None
    root = data_dir.resolve()
    p = Path(raw_path)
    candidates: list[Path] = []
    if not p.is_absolute():
        candidates.append((root / p).resolve())
    else:
        candidates.append(p.resolve())
        if rel_dir:
            candidates.append((root / rel_dir / p.name).resolve())
    for cand in candidates:
        if cand.is_relative_to(root) and cand.is_file():
            return cand
    return None


class Store:
    def __init__(self, db_path: Path, data_dir: Path | None = None):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.data_dir = (data_dir or db_path.parent).resolve()
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def media_path(self, row: sqlite3.Row, col: str) -> Path | None:
        return resolve_media_path(self.data_dir, row[col], rel_dir=row["dir"])

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # ---- writes -------------------------------------------------------------

    def upsert_item(self, rec: dict[str, Any]) -> None:
        meta = rec.get("pdf_metadata") or {}
        addr = meta.get("uploaded_from_address") or {}
        row = {
            "mail_id": str(rec["mail_id"]),
            "address_id": str(rec.get("address_id") or ""),
            "sender": rec.get("sender_name"),
            "received_at": meta.get("received_at"),
            "status": meta.get("current_status"),
            "folder": meta.get("current_folder_name"),
            "assigned_user": meta.get("assigned_user"),
            "city": addr.get("city"),
            "state": addr.get("state"),
            "postal_code": addr.get("postal_code"),
            "ai_summary": json.dumps(rec.get("ai_summary") or []),
            "ai_summary_version": rec.get("ai_summary_version"),
            "raw": json.dumps(redact_signed_urls(rec)),
        }
        cols = ", ".join(row)
        sets = ", ".join(f"{k}=excluded.{k}" for k in row if k != "mail_id")
        self.db.execute(
            f"INSERT INTO items ({cols}, updated_at) VALUES ({', '.join(':' + k for k in row)}, datetime('now')) "
            f"ON CONFLICT(mail_id) DO UPDATE SET {sets}, updated_at=datetime('now')",
            row,
        )
        self.db.commit()

    def set_files(self, mail_id: str, **fields: Any) -> None:
        sets = ", ".join(f"{k}=:{k}" for k in fields)
        self.db.execute(f"UPDATE items SET {sets}, updated_at=datetime('now') WHERE mail_id=:mail_id", {**fields, "mail_id": mail_id})
        self.db.commit()

    def upsert_extraction(self, mail_id: str, doc: dict[str, Any]) -> None:
        resolved = doc.get("resolved") or {}
        parties = (doc.get("normalized") or {}).get("parties") or {}
        sender = parties.get("sender") or {}
        recipient = parties.get("recipient") or {}
        document = doc.get("document") or {}
        prov = doc.get("provenance") or {}
        due_dates = document.get("due_dates") or []
        row = {
            "mail_id": str(mail_id),
            "canonical_sender": resolved.get("sender_name") or sender.get("organization") or sender.get("name"),
            "recipient_name": recipient.get("name") or recipient.get("organization"),
            "printed_date": document.get("printed_date"),
            "document_type": document.get("document_type"),
            "due_date": due_dates[0] if due_dates else None,
            "source_revision": prov.get("source_revision"),
            "method": prov.get("method"),
            "extracted_at": prov.get("ingested_at"),
            "data_json": json.dumps(doc, sort_keys=True),
        }
        cols = ", ".join(row)
        sets = ", ".join(f"{k}=excluded.{k}" for k in row if k != "mail_id")
        self.db.execute(
            f"INSERT INTO extractions ({cols}) VALUES ({', '.join(':' + k for k in row)}) "
            f"ON CONFLICT(mail_id) DO UPDATE SET {sets}",
            row,
        )
        self.db.commit()

    def get_extraction(self, mail_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT data_json FROM extractions WHERE mail_id=?", (str(mail_id),)).fetchone()
        return json.loads(row["data_json"]) if row else None

    def reindex_fts(self, mail_id: str, body: str | None = None) -> None:
        row = self.get(mail_id)
        if row is None:
            return
        if body is None and row["text_path"]:
            p = self.media_path(row, "text_path")
            body = p.read_text(errors="replace") if p is not None else ""
        summary = " ".join(json.loads(row["ai_summary"] or "[]"))
        ext = self.db.execute(
            "SELECT canonical_sender, document_type FROM extractions WHERE mail_id=?", (str(mail_id),)
        ).fetchone()
        sender_text = " ".join(
            part for part in (row["sender"], ext["canonical_sender"] if ext else None) if part
        )
        if ext and ext["document_type"]:
            summary = f"{summary} {ext['document_type']}".strip()
        self.db.execute("DELETE FROM items_fts WHERE mail_id=?", (mail_id,))
        self.db.execute(
            "INSERT INTO items_fts (mail_id, sender, summary, body) VALUES (?,?,?,?)",
            (mail_id, sender_text, summary, body or ""),
        )
        self.db.execute("DELETE FROM pages_fts WHERE mail_id=?", (mail_id,))
        for i, page_text in enumerate((body or "").split("\f"), start=1):
            if page_text.strip():
                self.db.execute(
                    "INSERT INTO pages_fts (mail_id, page, sender, body) VALUES (?,?,?,?)",
                    (mail_id, i, sender_text, page_text),
                )
        self.db.commit()

    # ---- reads --------------------------------------------------------------

    def get(self, mail_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM items WHERE mail_id=?", (str(mail_id),)).fetchone()

    def list(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        sender: str | None = None,
        status: str | None = None,
        since: str | None = None,
        until: str | None = None,
        missing_pdf: bool = False,
        missing_text: bool = False,
        canonical_sender: str | None = None,
        document_type: str | None = None,
        printed_after: str | None = None,
        printed_before: str | None = None,
    ) -> list[sqlite3.Row]:
        where, args = [], []
        if sender:
            where.append("i.sender LIKE ?"); args.append(f"%{sender}%")
        if status:
            where.append("i.status LIKE ?"); args.append(f"%{status}%")
        if since:
            where.append("i.received_at >= ?"); args.append(since)
        if until:
            where.append("i.received_at <= ?"); args.append(until + ("" if " " in until else " 23:59:59"))
        if missing_pdf:
            where.append("i.pdf_path IS NULL")
        if missing_text:
            where.append("(i.text_path IS NULL OR i.text_chars IS NULL OR i.text_chars = 0)")
        if canonical_sender:
            where.append("e.canonical_sender LIKE ?"); args.append(f"%{canonical_sender}%")
        if document_type:
            where.append("e.document_type LIKE ?"); args.append(f"%{document_type}%")
        if printed_after:
            where.append("e.printed_date >= ?"); args.append(printed_after)
        if printed_before:
            where.append("e.printed_date <= ?"); args.append(printed_before)
        sql = (
            "SELECT i.* FROM items i LEFT JOIN extractions e ON e.mail_id = i.mail_id"
            + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY i.received_at DESC LIMIT ? OFFSET ?"
        )
        return self.db.execute(sql, [*args, max(1, limit), max(0, offset)]).fetchall()

    @staticmethod
    def _safe_fts_query(query: str) -> str | None:
        tokens = re.findall(r"\w+", query, flags=re.UNICODE)
        if not tokens:
            return None
        return " ".join(f'"{t}"' for t in tokens)

    def _run_fts(self, sql: str, build_params, query: str) -> list[sqlite3.Row]:
        try:
            return self.db.execute(sql, build_params(query)).fetchall()
        except sqlite3.OperationalError:
            safe = self._safe_fts_query(query)
            if not safe:
                return []
            return self.db.execute(sql, build_params(safe)).fetchall()

    def search(self, query: str, limit: int = 20) -> list[Hit]:
        lim = max(1, limit)
        sql = """
            SELECT f.mail_id, i.sender, i.received_at, i.status, bm25(items_fts, 0, 5.0, 3.0, 1.0) AS rank,
                   snippet(items_fts, 3, '[', ']', ' … ', 18) AS snippet
            FROM items_fts f JOIN items i ON i.mail_id = f.mail_id
            WHERE items_fts MATCH ? ORDER BY rank LIMIT ?
            """
        rows = self._run_fts(sql, lambda q: (q, lim), query)
        return [Hit(r["mail_id"], r["sender"], r["received_at"], r["status"], r["snippet"], r["rank"]) for r in rows]

    def search_passages(self, query: str, limit: int = 10, context_tokens: int = 60) -> list[Passage]:
        """Best-matching pages with a window of text around the hits (RAG-style retrieval)."""
        lim = max(1, limit)
        sql = """
            SELECT p.mail_id, p.page, i.sender, i.received_at, bm25(pages_fts, 0, 0, 2.0, 1.0) AS rank,
                   snippet(pages_fts, 3, '', '', ' … ', ?) AS text
            FROM pages_fts p JOIN items i ON i.mail_id = p.mail_id
            WHERE pages_fts MATCH ? ORDER BY rank LIMIT ?
            """
        rows = self._run_fts(sql, lambda q: (context_tokens, q, lim), query)
        return [Passage(r["mail_id"], r["page"], r["sender"], r["received_at"], r["text"], r["rank"]) for r in rows]

    def page_text(self, mail_id: str, page: int) -> str | None:
        row = self.get(mail_id)
        if row is None or not row["text_path"]:
            return None
        p = self.media_path(row, "text_path")
        if p is None:
            return None
        pages = p.read_text(errors="replace").split("\f")
        return pages[page - 1] if 1 <= page <= len(pages) else None

    def stats(self) -> dict[str, Any]:
        q = lambda sql: self.db.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "items": q("SELECT COUNT(*) FROM items"),
            "with_pdf": q("SELECT COUNT(*) FROM items WHERE pdf_path IS NOT NULL"),
            "with_text": q("SELECT COUNT(*) FROM items WHERE text_chars > 0"),
            "pages": q("SELECT COALESCE(SUM(pages),0) FROM items"),
            "senders": q("SELECT COUNT(DISTINCT sender) FROM items"),
            "oldest": q("SELECT MIN(received_at) FROM items"),
            "newest": q("SELECT MAX(received_at) FROM items"),
            "by_status": {r[0]: r[1] for r in self.db.execute("SELECT status, COUNT(*) FROM items GROUP BY status ORDER BY 2 DESC")},
        }

    def senders(self, limit: int = 100) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT COALESCE(sender,'(unknown)') AS sender, COUNT(*) AS n, MAX(received_at) AS last FROM items GROUP BY sender ORDER BY n DESC LIMIT ?",
            (limit,),
        ).fetchall()


def row_to_dict(row: sqlite3.Row | None, *, include_raw: bool = False) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    d["ai_summary"] = json.loads(d.get("ai_summary") or "[]")
    if not include_raw:
        d.pop("raw", None)
    return d
