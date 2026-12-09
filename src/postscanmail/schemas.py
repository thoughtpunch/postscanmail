"""JSON Schema (Draft 2020-12) representations of physical mail, addresses, extractions, and archive entities."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .storage import SUPPORTED_ENGINES

SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_BASE_ID = "https://raw.githubusercontent.com/thoughtpunch/postscanmail/main/schemas"
ALT_SCHEMA_BASE_ID = "https://raw.githubusercontent.com/thoughtpunch/postscanmail-mcp/main/schemas"

DMM_PROCESSING_CATEGORIES = ("letter", "flat", "machinable_parcel", "nonstandard_parcel")
DMM_SERVICE_CLASSES = (
    "priority_mail_express",
    "priority_mail",
    "first_class_mail",
    "periodicals",
    "usps_marketing_mail",
    "parcel_select",
    "bound_printed_matter",
    "media_mail",
    "library_mail",
    "usps_ground_advantage",
)
DMM_PACKAGING = ("envelope", "window_envelope", "flat_envelope", "postcard", "box", "tube", "wrapper")
DMM_POSTAGE_PAYMENTS = ("stamp", "meter", "permit_imprint", "pc_postage", "business_reply", "penalty_mail")
DMM_EXTRA_SERVICES = (
    "certified_mail",
    "registered_mail",
    "insured_mail",
    "return_receipt",
    "signature_confirmation",
    "restricted_delivery",
    "adult_signature",
)
DMM_ENDORSEMENTS = (
    "return_service_requested",
    "address_service_requested",
    "forwarding_service_requested",
    "change_service_requested",
    "electronic_service_requested",
    "temp_return_service_requested",
)
JSCONTACT_COMPONENT_KINDS = (
    "apartment",
    "block",
    "building",
    "country",
    "direction",
    "district",
    "floor",
    "landmark",
    "locality",
    "name",
    "number",
    "postOfficeBox",
    "postcode",
    "region",
    "room",
    "separator",
    "subdistrict",
)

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

POSTAL_ADDRESS_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/postal-address.schema.json",
    "title": "PostalAddress",
    "description": "RFC 9553/9982 (JSContact 2.0) postal address with optional sibling USPS Publication 28 structured fields (distinguishing PMB from PO BOX).",
    "type": "object",
    "additionalProperties": False,
    "required": ["jscontact"],
    "properties": {
        "jscontact": {
            "type": "object",
            "additionalProperties": False,
            "required": ["@type", "full"],
            "properties": {
                "@type": {"const": "Address"},
                "countryCode": {
                    "type": ["string", "null"],
                    "pattern": "^[A-Z]{2}$",
                    "description": "ISO 3166-1 alpha-2 country code.",
                },
                "full": {"type": "string", "minLength": 1, "maxLength": 512},
                "components": {
                    "type": "array",
                    "maxItems": 32,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["kind", "value"],
                        "properties": {
                            "kind": {"type": "string", "enum": list(JSCONTACT_COMPONENT_KINDS)},
                            "value": {"type": "string", "minLength": 1, "maxLength": 128},
                        },
                    },
                },
            },
        },
        "usps_pub28": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "description": "Optional USPS Publication 28 structured components for US addresses (sibling wrapper preserving strict JSContact conformance).",
            "properties": {
                "recipient": {"type": ["string", "null"], "maxLength": 200},
                "firm": {"type": ["string", "null"], "maxLength": 200},
                "attention": {"type": ["string", "null"], "maxLength": 200},
                "primary_number": {"type": ["string", "null"], "maxLength": 32},
                "predirectional": {"type": ["string", "null"], "maxLength": 8},
                "street_name": {"type": ["string", "null"], "maxLength": 128},
                "street_suffix": {"type": ["string", "null"], "maxLength": 16},
                "postdirectional": {"type": ["string", "null"], "maxLength": 8},
                "secondary_unit_designator": {"type": ["string", "null"], "maxLength": 16},
                "secondary_unit_number": {"type": ["string", "null"], "maxLength": 32},
                "pmb": {"type": ["string", "null"], "maxLength": 32, "description": "Private Mailbox identifier (distinct from PO BOX)."},
                "po_box": {"type": ["string", "null"], "maxLength": 32, "description": "USPS PO Box number (never used for PMB)."},
                "city": {"type": ["string", "null"], "maxLength": 100},
                "state": {"type": ["string", "null"], "pattern": "^[A-Z]{2}$"},
                "zip5": {"type": ["string", "null"], "pattern": "^[0-9]{5}$"},
                "zip4": {"type": ["string", "null"], "pattern": "^[0-9]{4}$"},
                "urbanization": {"type": ["string", "null"], "maxLength": 100},
            },
        },
    },
}

_PARTY_DEF: dict[str, Any] = {
    "type": ["object", "null"],
    "additionalProperties": False,
    "properties": {
        "name": {"type": ["string", "null"], "maxLength": 200},
        "organization": {"type": ["string", "null"], "maxLength": 200},
        "address": {
            "anyOf": [
                {"$ref": f"{SCHEMA_BASE_ID}/postal-address.schema.json"},
                {"type": "null"},
            ],
        },
    },
}

MAIL_EXTRACTION_SCHEMA: dict[str, Any] = {
    "$schema": SCHEMA_DRAFT,
    "$id": f"{SCHEMA_BASE_ID}/mail-extraction.schema.json",
    "title": "MailExtraction",
    "description": "Four-layer downstream extraction (observed, normalized, resolved, document) with USPS DMM enums and top-level plus per-field provenance.",
    "type": "object",
    "additionalProperties": False,
    "required": ["schema_version", "mail_id", "observed", "normalized", "resolved", "document", "provenance", "field_provenance"],
    "properties": {
        "schema_version": {"const": "1.0"},
        "mail_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,100}$"},
        "observed": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "sender_raw": {"type": ["string", "null"], "maxLength": 512},
                "recipient_raw": {"type": ["string", "null"], "maxLength": 512},
                "envelope_text": {"type": ["string", "null"], "maxLength": 4096},
                "letter_date_raw": {"type": ["string", "null"], "maxLength": 128},
            },
        },
        "normalized": {
            "type": "object",
            "additionalProperties": False,
            "required": ["parties", "postal"],
            "properties": {
                "parties": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "sender": {"$ref": "#/$defs/MailParty"},
                        "recipient": {"$ref": "#/$defs/MailParty"},
                    },
                },
                "postal": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "processing_category": {"type": ["string", "null"], "enum": [*DMM_PROCESSING_CATEGORIES, None]},
                        "service_class": {"type": ["string", "null"], "enum": [*DMM_SERVICE_CLASSES, None]},
                        "packaging": {"type": ["string", "null"], "enum": [*DMM_PACKAGING, None]},
                        "postage_payment": {"type": ["string", "null"], "enum": [*DMM_POSTAGE_PAYMENTS, None]},
                        "extra_services": {
                            "type": "array",
                            "maxItems": 10,
                            "uniqueItems": True,
                            "items": {"type": "string", "enum": list(DMM_EXTRA_SERVICES)},
                        },
                        "endorsements": {
                            "type": "array",
                            "maxItems": 10,
                            "uniqueItems": True,
                            "items": {"type": "string", "enum": list(DMM_ENDORSEMENTS)},
                        },
                        "postmark_date": {"type": ["string", "null"], "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
                        "tracking_numbers": {
                            "type": "array",
                            "maxItems": 10,
                            "items": {"type": "string", "minLength": 4, "maxLength": 64},
                        },
                    },
                },
            },
        },
        "resolved": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "sender_id": {"type": ["string", "null"], "maxLength": 100},
                "sender_name": {"type": ["string", "null"], "maxLength": 200},
                "match_score": {"type": ["number", "null"], "minimum": 0.0, "maximum": 1.0},
                "alias_source": {"type": ["string", "null"], "maxLength": 100},
            },
        },
        "document": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "document_type": {"type": ["string", "null"], "maxLength": 100},
                "printed_date": {"type": ["string", "null"], "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
                "due_dates": {
                    "type": "array",
                    "maxItems": 10,
                    "items": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
                },
                "amounts": {
                    "type": "array",
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["amount", "currency"],
                        "properties": {
                            "label": {"type": ["string", "null"], "maxLength": 100},
                            "amount": {"type": "string", "pattern": "^-?[0-9]+(?:\\.[0-9]{1,2})?$"},
                            "currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
                        },
                    },
                },
                "summary": {"type": ["string", "null"], "maxLength": 1000},
            },
        },
        "provenance": {
            "type": "object",
            "additionalProperties": False,
            "required": ["ingested_at", "method", "source_revision", "normalizer_version"],
            "properties": {
                "ingested_at": {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T.+Z$"},
                "method": {"type": "string", "enum": ["deterministic", "llm", "mcp_agent", "user"]},
                "source_revision": {"type": "string", "minLength": 1, "maxLength": 128},
                "normalizer_version": {"type": "string", "minLength": 1, "maxLength": 64},
                "reported_model": {"type": ["string", "null"], "maxLength": 128},
            },
        },
        "field_provenance": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source", "confidence"],
                "properties": {
                    "source": {
                        "type": "string",
                        "enum": ["postscanmail_api", "cover_ocr", "pdf_text", "deterministic", "alias_table", "llm", "mcp_agent", "user"],
                    },
                    "evidence_ref": {"type": ["string", "null"], "maxLength": 128},
                    "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                },
            },
        },
    },
    "$defs": {
        "MailParty": _PARTY_DEF,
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
        "extraction": {
            "anyOf": [
                {"$ref": f"{SCHEMA_BASE_ID}/mail-extraction.schema.json"},
                {"type": "null"},
            ],
            "description": "Optional downstream MailExtraction record (omitted when absent).",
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
    "postal-address": POSTAL_ADDRESS_SCHEMA,
    "mail-extraction": MAIL_EXTRACTION_SCHEMA,
    "mail-passage": MAIL_PASSAGE_SCHEMA,
    "mail-audit": MAIL_AUDIT_SCHEMA,
    "storage-config": STORAGE_CONFIG_SCHEMA,
    "automation-rule": AUTOMATION_RULE_SCHEMA,
}


def schema_registry() -> Registry:
    """Offline referencing.Registry mapping every in-repo schema (canonical + alternate $id URIs)."""
    pairs: list[tuple[str, Resource]] = []
    for name, schema in SCHEMAS.items():
        res = Resource.from_contents(schema)
        pairs.append((schema["$id"], res))
        pairs.append((f"{ALT_SCHEMA_BASE_ID}/{name}.schema.json", res))
    bundle = bundle_schema()
    bundle_res = Resource.from_contents(bundle)
    pairs.append((bundle["$id"], bundle_res))
    pairs.append((f"{ALT_SCHEMA_BASE_ID}/postscanmail.schema.json", bundle_res))
    return Registry().with_resources(pairs)


def validate_schema(name: str, instance: Any) -> None:
    """Strictly validate instance against Draft 2020-12 schema offline; raise ValueError with safe paths."""
    schema = get_schema(name)
    validator = Draft202012Validator(schema, registry=schema_registry())
    errors = sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path))
    if errors:
        parts = []
        for err in errors[:5]:
            loc = ".".join(str(p) for p in err.absolute_path) or "$"
            parts.append(f"{loc}: {err.message}")
        raise ValueError(f"Schema validation failed for {name}: " + "; ".join(parts))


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
        "description": "Complete JSON Schema definitions for PostScan Mail physical mail, addresses, extractions, passages, audits, automation rules, and storage destinations.",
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


def mail_item_document(
    row: sqlite3.Row | dict[str, Any],
    storage_info: dict[str, Any] | None = None,
    extraction: dict[str, Any] | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Project a local Store item row into a PhysicalMailItem JSON Schema-conformant document."""
    from .store import resolve_media_path

    d = dict(row)

    def _has_media(col: str) -> bool:
        val = d.get(col)
        if not val:
            return False
        if data_dir is not None:
            return resolve_media_path(data_dir, val, rel_dir=d.get("dir")) is not None
        return Path(val).is_file()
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
            "has_pdf": _has_media("pdf_path"),
            "has_cover": _has_media("cover_path"),
            "has_text": _has_media("text_path"),
            "pages": d.get("pages"),
            "text_chars": d.get("text_chars"),
            "ocr_engine": ocr_engine,
        },
        "first_seen_at": d.get("first_seen_at"),
        "updated_at": d.get("updated_at"),
    }
    if storage_info is not None:
        doc["storage"] = storage_info
    if extraction is not None:
        doc["extraction"] = extraction
    return doc
