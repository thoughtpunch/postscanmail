# JSON Schemas (Draft 2020-12)

`postscanmail` exposes machine-verified **JSON Schema (Draft 2020-12)** definitions for physical mail items, mailing addresses, RAG passages, audit reports, automation rules, and storage configurations.

## Available Schemas

| Name | Title | Static File | Purpose |
| --- | --- | --- | --- |
| `physical-mail` | `PhysicalMailItem` | [schemas/physical-mail.schema.json](../schemas/physical-mail.schema.json) | Canonical archived physical mail item (metadata, status, nested `MailingAddress`, AI summary, OCR/archive flags, optional `StorageConfig`). |
| `mailing-address` | `MailingAddress` | [schemas/mailing-address.schema.json](../schemas/mailing-address.schema.json) | Virtual mailbox mailing address (`address_id`, `city`, `state`, `postal_code`, optional `country`). |
| `mail-passage` | `MailPassage` | [schemas/mail-passage.schema.json](../schemas/mail-passage.schema.json) | Page-level FTS5 passage hit with 1-based `page`, OCR snippet, and BM25 `rank`. |
| `mail-audit` | `MailAuditReport` | [schemas/mail-audit.schema.json](../schemas/mail-audit.schema.json) | Archive completeness, OCR coverage, resolution bands, and held-item report. |
| `storage-config` | `StorageConfig` | [schemas/storage-config.schema.json](../schemas/storage-config.schema.json) | Configured `MAIL_STORAGE_PATH` destination and engine (`local`, `mnt`, `ftp`, `webdav`, `s3`). |
| `automation-rule` | `AutomationRule` | [schemas/automation-rule.schema.json](../schemas/automation-rule.schema.json) | Per-user PostScan Mail automation flags (`auto_scan`, `auto_shred`, `auto_discard`, `auto_ai_summary`). |
| `bundle` | `PostScanMailSchemaBundle` | [schemas/postscanmail.schema.json](../schemas/postscanmail.schema.json) | Unified root schema bundling every `$defs` entry for codegen and tooling. |

## CLI Usage

```sh
uv run psm schema list                     # table of available schemas
uv run psm schema show physical-mail       # print Draft 2020-12 JSON Schema
uv run psm schema show mailing-address     # print MailingAddress JSON Schema
uv run psm schema show                     # print unified bundle schema
uv run psm schema item 100042              # project one archived item into a PhysicalMailItem JSON document
uv run psm schema export ./my-schemas      # write all .schema.json files to disk
```

## MCP Tools & Resources

- **Tool**: `get_schema(name="bundle")` — fetch any schema directly inside Claude, Codex, or Antigravity.
- **Resources**:
  - `psm://schemas` — JSON catalog of all available schemas
  - `psm://schemas/{name}` — Draft 2020-12 JSON Schema (`application/schema+json`)
  - `psm://mail/{mail_id}/schema-doc` — schema-conformant `PhysicalMailItem` JSON representation of one item

## Python Usage

```python
from postscanmail import schemas
from jsonschema import Draft202012Validator

schema = schemas.get_schema("physical-mail")
Draft202012Validator.check_schema(schema)
```
