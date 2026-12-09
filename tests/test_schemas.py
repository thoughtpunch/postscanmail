import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from postscanmail import audit, schemas
from postscanmail.config import Settings
from postscanmail.store import Store

from .helpers import item


class SchemaTests(unittest.TestCase):
    def test_all_schemas_are_valid_draft_2020_12_and_match_exported_files(self):
        repo_schemas_dir = Path(__file__).resolve().parents[1] / "schemas"
        catalog = schemas.list_schemas()
        names = [c["name"] for c in catalog]
        self.assertEqual(
            set(names),
            {
                "physical-mail",
                "mailing-address",
                "postal-address",
                "mail-extraction",
                "mail-passage",
                "mail-audit",
                "storage-config",
                "automation-rule",
                "bundle",
            },
        )

        for name in names:
            schema = schemas.get_schema(name)
            Draft202012Validator.check_schema(schema)
            filename = "postscanmail.schema.json" if name == "bundle" else f"{name}.schema.json"
            static_path = repo_schemas_dir / filename
            self.assertTrue(static_path.is_file(), f"Missing static schema file: {static_path}")
            self.assertEqual(json.loads(static_path.read_text()), schema)

        with self.assertRaises(ValueError):
            schemas.get_schema("does-not-exist")

    def test_export_schemas_writes_all_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            written = schemas.export_schemas(Path(tmp))
            self.assertEqual(len(written), 9)
            for p in written:
                Draft202012Validator.check_schema(json.loads(p.read_text()))

    def test_live_objects_validate_against_schemas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s = Settings(api_key="k1", base_url="https://api.postscanmail.com/api/account-docs/v2", data_dir=root)
            store = Store(s.db_path)
            self.addCleanup(store.close)

            pdf = root / "100.pdf"
            txt = root / "100.txt"
            pdf.write_bytes(b"%PDF-1.4\n%%EOF")
            txt.write_text("Acme Bank annual notice\fpage two summary")
            store.upsert_item(item("100", sender="Acme Bank", ai_summary=["Annual notice"]))
            store.set_files("100", dir="mail/2026/2026-11/100 Acme Bank", pdf_path=str(pdf), text_path=str(txt), text_chars=39, pages=2, ocr_engine="fake")
            store.reindex_fts("100")

            # StorageConfig validation
            storage_doc = s.storage_backend().info()
            Draft202012Validator(schemas.get_schema("storage-config")).validate(storage_doc)

            # PhysicalMailItem + MailingAddress validation
            row = store.get("100")
            mail_doc = schemas.mail_item_document(row, storage_doc)
            self.assertNotIn("extraction", mail_doc)
            schemas.validate_schema("physical-mail", mail_doc)
            schemas.validate_schema("mailing-address", mail_doc["address"])
            # Embedded MailExtraction validates offline via referencing.Registry
            sample_ext = {
                "schema_version": "1.0",
                "mail_id": "100",
                "observed": {"sender_raw": "Acme Bank", "recipient_raw": "Alex", "envelope_text": None, "letter_date_raw": None},
                "normalized": {
                    "parties": {
                        "sender": {
                            "name": None,
                            "organization": "Acme Bank",
                            "address": {
                                "jscontact": {"@type": "Address", "countryCode": "US", "full": "101 W MAIN ST PMB 300, MIAMI, FL 33101"},
                                "usps_pub28": {"pmb": "300", "city": "MIAMI", "state": "FL", "zip5": "33101"},
                            },
                        },
                        "recipient": None,
                    },
                    "postal": {
                        "processing_category": "letter",
                        "service_class": "first_class_mail",
                        "packaging": "window_envelope",
                        "postage_payment": "meter",
                        "extra_services": ["certified_mail"],
                        "endorsements": ["return_service_requested"],
                        "postmark_date": "2026-11-04",
                        "tracking_numbers": ["9407111899562537864112"],
                    },
                },
                "resolved": {"sender_id": None, "sender_name": None, "match_score": None, "alias_source": None},
                "document": {
                    "document_type": "bank_statement",
                    "printed_date": "2026-11-02",
                    "due_dates": ["2026-12-01"],
                    "amounts": [{"label": "Balance Due", "amount": "142.50", "currency": "USD"}],
                    "summary": "Monthly statement",
                },
                "provenance": {
                    "ingested_at": "2026-11-05T00:00:00Z",
                    "method": "mcp_agent",
                    "source_revision": "abc123",
                    "normalizer_version": "1.0.0",
                    "reported_model": "claude",
                },
                "field_provenance": {
                    "document.amounts": {"source": "pdf_text", "evidence_ref": "p.1", "confidence": 0.95},
                },
            }
            schemas.validate_schema("mail-extraction", sample_ext)
            enriched_doc = schemas.mail_item_document(row, storage_doc, extraction=sample_ext)
            schemas.validate_schema("physical-mail", enriched_doc)
            # Invalid payload rejected with safe path message
            with self.assertRaises(ValueError) as ctx_err:
                schemas.validate_schema("mail-extraction", {"schema_version": "1.0"})
            self.assertIn("Schema validation failed", str(ctx_err.exception))
            # Unknown ocr_engine normalized to None
            self.assertIsNone(mail_doc["archive"]["ocr_engine"])

            # Scalar or None ai_summary still normalizes to list[str] and validates
            scalar_doc = schemas.mail_item_document({**dict(row), "ai_summary": json.dumps("Single summary")})
            self.assertEqual(scalar_doc["ai_summary"], ["Single summary"])
            Draft202012Validator(schemas.get_schema("physical-mail")).validate(scalar_doc)

            none_doc = schemas.mail_item_document({**dict(row), "ai_summary": None})
            self.assertEqual(none_doc["ai_summary"], [])
            Draft202012Validator(schemas.get_schema("physical-mail")).validate(none_doc)

            # MailPassage validation
            passage = store.search_passages("summary")[0].__dict__
            Draft202012Validator(schemas.get_schema("mail-passage")).validate(passage)

            # MailAuditReport validation
            audit_doc = audit.summary(
                [audit.AuditRow("100", "2026-11-04", "Scan Complete", "Acme Bank", True, False, 2, 39, 127, False, True)]
            )
            Draft202012Validator(schemas.get_schema("mail-audit")).validate(audit_doc)

            # AutomationRule validation
            rule_doc = {
                "user_full_name": "Alex",
                "auto_scan": True,
                "auto_shred": False,
                "auto_discard": False,
                "auto_ai_summary": True,
                "last_changed_at": "2026-11-04 10:00:00",
            }
            Draft202012Validator(schemas.get_schema("automation-rule")).validate(rule_doc)


if __name__ == "__main__":
    unittest.main()
