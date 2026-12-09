"""JSON Schema (Draft 2020-12) representations of physical mail, addresses, and archive entities."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .storage import SUPPORTED_ENGINES

SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_BASE_ID = "https://raw.githubusercontent.com/thoughtpunch/postscanmail/main/schemas"

MAILING_ADDRESS_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/mailing-address.schema.json",
    "title": "MailingAddress",
    "description": "Virtual mailbox mailing address associated with received physical mail items.",
    "type": "object",
    "additionalProperties": False,
    "required": ["address_id"],
    "properties": {
        "address_id": {
            "type": "string",
            "description": "PostScan Mail address identifier (normalized from the live API's integer).",
        },
        "city": {"type": ["string", "null"], "description": "Facility or recipient city."},
        "state": {"type": ["string", "null"], "description": "State, province, or region."},
        "postal_code": {"type": ["string", "null"], "description": "ZIP or postal code."},
        "country": {"type": ["string", "null"], "description": "Optional ISO country name or code."},
    },
}

STORAGE_CONFIG_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/storage-config.schema.json",
    "title": "StorageConfig",
    "description": "Configured storage engine and destination resolved from MAIL_STORAGE_PATH / MAIL_STORAGE_ENGINE.",
    "type": "object",
    "additionalProperties": True,
    "required": ["engine", "path", "local_cache_dir", "remote", "supports_symlinks", "supported_engines"],
    "properties": {
        "engine": {
            "type": "string",
            "enum": list(SUPPORTED_ENGINES),
            "description": "Active storage backend engine (local, mnt, ftp, webdav, or s3).",
        },
        "path": {
            "type": "string",
            "description": "Configured destination path or credential-redacted URI.",
        },
        "local_cache_dir": {
            "type": "string",
            "description": "Local directory holding index.db and staged OCR artifacts.",
        },
        "remote": {
            "type": "boolean",
            "description": "True when archived files are mirrored to a remote destination (ftp, webdav, s3).",
        },
        "supports_symlinks": {
            "type": "boolean",
            "description": "Whether the destination natively preserves relative by-sender symlinks.",
        },
        "supported_engines": {
            "type": "array",
            "items": {"type": "string", "enum": list(SUPPORTED_ENGINES)},
        },
        "endpoint_url": {
            "type": "string",
            "description": "Optional custom S3-compatible endpoint URL (redacted).",
        },
        "verified": {
            "type": "boolean",
            "description": "Present after running a live reachability or mount check.",
        },
    },
}

PHYSICAL_MAIL_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/physical-mail.schema.json",
    "title": "PhysicalMailItem",
    "description": "Canonical JSON representation of a scanned physical mail item archived from PostScan Mail.",
    "type": "object",
    "additionalProperties": False,
    "required": ["mail_id", "address", "ai_summary", "archive"],
    "properties": {
        "mail_id": {
            "type": "string",
            "pattern": "^[A-Za-z0-9_-]{1,100}$",
            "description": "Unique PostScan Mail item identifier.",
        },
        "sender": {"type": ["string", "null"], "description": "Sender name recognized on the envelope or scan."},
        "received_at": {
            "type": ["string", "null"],
            "description": "Provider timestamp of the latest status change (not guaranteed physical delivery date).",
        },
        "status": {
            "type": ["string", "null"],
            "description": "Current physical lifecycle status (e.g. Scan Complete, Shred Pending, Shred Complete, Recycle Complete, Forward Complete).",
        },
        "folder": {"type": ["string", "null"], "description": "Virtual mailbox folder name (e.g. Inbox)."},
        "assigned_user": {"type": ["string", "null"], "description": "Mailbox recipient or assigned user."},
        "address": {
            "$ref": "#/$defs/MailingAddress",
            "description": "Mailing address metadata for this item.",
        },
        "ai_summary": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Optional provider-generated AI summary bullets.",
        },
        "ai_summary_version": {"type": ["string", "null"]},
        "archive": {
            "type": "object",
            "additionalProperties": False,
            "required": ["has_pdf", "has_cover", "has_text"],
            "properties": {
                "dir": {"type": ["string", "null"], "description": "Archive folder relative to data_dir."},
                "has_pdf": {"type": "boolean"},
                "has_cover": {"type": "boolean"},
                "has_text": {"type": "boolean"},
                "pages": {"type": ["integer", "null"], "minimum": 0},
                "text_chars": {"type": ["integer", "null"], "minimum": 0},
                "ocr_engine": {
                    "type": ["string", "null"],
                    "enum": ["pdftotext", "vision", "tesseract", None],
                    "description": "Text extraction engine used to populate text.txt.",
                },
            },
        },
        "storage": {
            "$ref": "#/$defs/StorageConfig",
            "description": "Optional storage destination metadata where this item is archived.",
        },
        "first_seen_at": {"type": ["string", "null"]},
        "updated_at": {"type": ["string", "null"]},
    },
    "$defs": {
        "MailingAddress": {k: v for k, v in MAILING_ADDRESS_SCHEMA.items() if k not in ("$schema", "$id")},
        "StorageConfig": {k: v for k, v in STORAGE_CONFIG_SCHEMA.items() if k not in ("$schema", "$id")},
    },
}

MAIL_PASSAGE_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/mail-passage.schema.json",
    "title": "MailPassage",
    "description": "Page-level FTS5 retrieval hit (RAG passage) from a scanned physical mail item.",
    "type": "object",
    "additionalProperties": False,
    "required": ["mail_id", "page", "text", "rank"],
    "properties": {
        "mail_id": {"type": "string"},
        "page": {"type": "integer", "minimum": 1, "description": "1-based scanned PDF page number."},
        "sender": {"type": ["string", "null"]},
        "received_at": {"type": ["string", "null"]},
        "text": {"type": "string", "description": "OCR snippet around the matching terms."},
        "rank": {"type": "number", "description": "SQLite FTS5 BM25 relevance score (lower is better)."},
    },
}

MAIL_AUDIT_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/mail-audit.schema.json",
    "title": "MailAuditReport",
    "description": "Scan-quality, OCR coverage, resolution, and physical-holding audit report.",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "items",
        "missing_pdf",
        "missing_cover",
        "missing_text",
        "thin_text",
        "envelope_only",
        "resolution_bands",
        "low_res",
        "held_at_facility",
        "status_counts",
    ],
    "properties": {
        "items": {"type": "integer", "minimum": 0},
        "missing_pdf": {"type": "array", "items": {"type": "string"}},
        "missing_cover": {"type": "array", "items": {"type": "string"}},
        "missing_text": {"type": "array", "items": {"type": "string"}},
        "thin_text": {"type": "array", "items": {"type": "string"}},
        "envelope_only": {"type": "array", "items": {"type": "string"}},
        "resolution_bands": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0}},
        "low_res": {"type": "array", "items": {"$ref": "#/$defs/AuditRow"}},
        "held_at_facility": {"type": "array", "items": {"$ref": "#/$defs/AuditRow"}},
        "status_counts": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0}},
    },
    "$defs": {
        "AuditRow": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "mail_id",
                "received",
                "status",
                "sender",
                "has_pdf",
                "has_cover",
                "pages",
                "text_chars",
                "min_ppi",
                "envelope_only",
                "held",
            ],
            "properties": {
                "mail_id": {"type": "string"},
                "received": {"type": "string"},
                "status": {"type": ["string", "null"]},
                "sender": {"type": ["string", "null"]},
                "has_pdf": {"type": "boolean"},
                "has_cover": {"type": "boolean"},
                "pages": {"type": ["integer", "null"]},
                "text_chars": {"type": "integer", "minimum": 0},
                "min_ppi": {"type": ["integer", "null"]},
                "envelope_only": {"type": "boolean"},
                "held": {"type": "boolean"},
            },
        },
    },
}

AUTOMATION_RULE_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/automation-rule.schema.json",
    "title": "AutomationRule",
    "description": "Per-user PostScan Mail account automation flags.",
    "type": "object",
    "additionalProperties": True,
    "required": ["user_full_name", "auto_scan", "auto_shred", "auto_discard", "auto_ai_summary"],
    "properties": {
        "user_full_name": {"type": "string"},
        "auto_scan": {"type": "boolean"},
        "auto_shred": {"type": "boolean"},
        "auto_discard": {"type": "boolean"},
        "auto_ai_summary": {"type": "boolean"},
        "last_changed_at": {"type": ["string", "null"]},
    },
}

SCHEMAS: dict[str, dict[str, Any]] = {
    "physical-mail": PHYSICAL_MAIL_SCHEMA,
    "mailing-address": MAILING_ADDRESS_SCHEMA,
    "mail-passage": MAIL_PASSAGE_SCHEMA,
    "mail-audit": MAIL_AUDIT_SCHEMA,
    "storage-config": STORAGE_CONFIG_SCHEMA,
    "automation-rule": AUTOMATION_RULE_SCHEMA,
}


def bundle_schema() -> dict[str, Any]:
    """Unified Draft 2020-12 JSON Schema catalog containing all entity definitions."""
    defs: dict[str, Any] = {}
    for schema in SCHEMAS.values():
        title = schema["title"]
        body = {k: v for k, v in schema.items() if k not in ("$schema", "$id", "$defs")}
        defs[title] = body
        for sub_name, sub_def in schema.get("$defs", {}).items():
            defs.setdefault(sub_name, sub_def)
    return {
        "$schema": SCHEMA_DRAFT,
        "$id": f"{SCHEMA_BASE_ID}/postscanmail.schema.json",
        "title": "PostScanMailSchemaBundle",
        "description": "Complete JSON Schema definitions for PostScan Mail physical mail, addresses, passages, audits, automation rules, and storage destinations.",
        "$defs": defs,
    }


def list_schemas() -> list[dict[str, str]]:
    """Summary catalog of all available schema names, titles, and $id URIs."""
    items = [
        {"name": name, "title": s["title"], "id": s["$id"], "description": s["description"]}
        for name, s in SCHEMAS.items()
    ]
    b = bundle_schema()
    items.append({"name": "bundle", "title": b["title"], "id": b["$id"], "description": b["description"]})
    return items


def get_schema(name: str = "bundle") -> dict[str, Any]:
    """Return a Draft 2020-12 JSON Schema by name (or 'bundle' for all definitions)."""
    key = name.strip().lower()
    if key in ("bundle", "all", "postscanmail"):
        return bundle_schema()
    if key not in SCHEMAS:
        valid = ", ".join([*SCHEMAS.keys(), "bundle"])
        raise ValueError(f"Unknown schema {name!r}; available: {valid}")
    return SCHEMAS[key]


def export_schemas(dest_dir: Path) -> list[Path]:
    """Write every individual schema plus postscanmail.schema.json to dest_dir."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, schema in SCHEMAS.items():
        p = dest_dir / f"{name}.schema.json"
        p.write_text(json.dumps(schema, indent=2) + "\n")
        written.append(p)
    bundle_path = dest_dir / "postscanmail.schema.json"
    bundle_path.write_text(json.dumps(bundle_schema(), indent=2) + "\n")
    written.append(bundle_path)
    return written


def mail_item_document(row: sqlite3.Row | dict[str, Any], storage_info: dict[str, Any] | None = None) -> dict[str, Any]:
    """Project a local Store item row into a PhysicalMailItem JSON Schema-conformant document."""
    d = dict(row)
    raw_summary = d.get("ai_summary")
    decoded = json.loads(raw_summary) if isinstance(raw_summary, str) else raw_summary
    if decoded is None:
        summary: list[str] = []
    elif isinstance(decoded, list):
        summary = [str(x) for x in decoded]
    else:
        summary = [str(decoded)]
    ocr_engine = d.get("ocr_engine")
    if ocr_engine not in ("pdftotext", "vision", "tesseract"):
        ocr_engine = None
    doc: dict[str, Any] = {
        "mail_id": str(d["mail_id"]),
        "sender": d.get("sender"),
        "received_at": d.get("received_at"),
        "status": d.get("status"),
        "folder": d.get("folder"),
        "assigned_user": d.get("assigned_user"),
        "address": {
            "address_id": str(d.get("address_id") or ""),
            "city": d.get("city"),
            "state": d.get("state"),
            "postal_code": d.get("postal_code"),
        },
        "ai_summary": summary,
        "ai_summary_version": d.get("ai_summary_version"),
        "archive": {
            "dir": d.get("dir"),
            "has_pdf": bool(d.get("pdf_path") and Path(d["pdf_path"]).is_file()),
            "has_cover": bool(d.get("cover_path") and Path(d["cover_path"]).is_file()),
            "has_text": bool(d.get("text_path") and Path(d["text_path"]).is_file()),
            "pages": d.get("pages"),
            "text_chars": d.get("text_chars"),
            "ocr_engine": ocr_engine,
        },
        "first_seen_at": d.get("first_seen_at"),
        "updated_at": d.get("updated_at"),
    }
    if storage_info is not None:
        doc["storage"] = storage_info
    return doc
