import json
import tempfile
import unittest
from pathlib import Path

from postscanmail.archive import clean_text
from postscanmail.store import Store, row_to_dict

from .helpers import item


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "index.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _add(self, mail_id: str, text: str, **kw):
        self.store.upsert_item(item(mail_id, **kw))
        p = Path(self.tmp.name) / f"{mail_id}.txt"
        p.write_text(text)
        self.store.set_files(mail_id, text_path=str(p), text_chars=len(text), pages=text.count("\f") + 1)
        self.store.reindex_fts(mail_id)

    def test_context_manager_and_row_to_dict_edges(self):
        with Store(Path(self.tmp.name) / "ctx.db") as st:
            st.upsert_item(item("1", sender="Tax Agency"))
            self.assertIsNone(row_to_dict(None))
            raw_dict = row_to_dict(st.get("1"), include_raw=True)
            self.assertIn("raw", raw_dict)
            # Signed URL query parameters must be redacted in stored raw JSON
            raw_obj = json.loads(raw_dict["raw"])
            self.assertNotIn("signed-token", raw_obj["pdf_content"])
            self.assertNotIn("signed-token", raw_obj["cover_image"])
            st.reindex_fts("missing")
            self.assertIsNone(st.page_text("1", 1))

    def test_upsert_flattens_metadata_and_is_idempotent(self):
        self.store.upsert_item(item("1", sender="Tax Agency", received="2026-01-02 03:04:05"))
        self.store.upsert_item(item("1", sender="Tax Agency", received="2026-01-02 03:04:05"))
        row = row_to_dict(self.store.get("1"))
        self.assertEqual(row["sender"], "Tax Agency")
        self.assertEqual(row["address_id"], "9001")
        self.assertEqual(row["city"], "Springfield")
        self.assertEqual(row["status"], "Scan Complete")
        self.assertEqual(self.store.stats()["items"], 1)

    def test_search_ranks_items_snippets_and_punctuation_fallback(self):
        self._add("1", "Dear Alex, your Acme Bank 1099-INT statement is attached.", sender="Acme Bank")
        self._add("2", "Notice 1001 from Example Utility regarding AT&T billing.", sender="Example Utility")
        hits = self.store.search("acme")
        self.assertEqual([h.mail_id for h in hits], ["1"])
        self.assertIn("[Acme]", hits[0].snippet)
        self.assertEqual([h.mail_id for h in self.store.search("utility OR billing")], ["2"])
        self.assertEqual(self.store.search("nothinghere"), [])

        # Punctuated natural queries must not crash FTS5
        self.assertEqual([h.mail_id for h in self.store.search("1099-INT")], ["1"])
        self.assertEqual([h.mail_id for h in self.store.search("AT&T billing?")], ["2"])
        self.assertEqual(self.store.search("???"), [])
        self.assertEqual(len(self.store.search("acme", limit=-5)), 1)

    def test_passages_are_page_level_and_preserve_blank_first_page(self):
        self._add("1", "page one about taxes\fpage two about a renewal offer\fpage three", sender="Acme Corp")
        hits = self.store.search_passages("renewal")
        self.assertEqual((hits[0].mail_id, hits[0].page), ("1", 2))
        self.assertIn("renewal", hits[0].text)
        self.assertEqual(self.store.page_text("1", 3).strip(), "page three")
        self.assertIsNone(self.store.page_text("1", 4))

        # Blank cover page followed by content on page 2 must still cite page 2
        self._add("2", clean_text("\fEvidence on the second page"), sender="Acme Corp")
        p_hits = self.store.search_passages("Evidence?")
        self.assertEqual((p_hits[0].mail_id, p_hits[0].page), ("2", 2))

    def test_list_filters(self):
        self._add("1", "a", sender="Tax Agency", received="2026-01-10 00:00:00")
        self._add("2", "b", sender="Acme Bank", received="2026-03-10 00:00:00")
        self.store.set_files("2", pdf_path="/tmp/2.pdf")
        rec3 = item("3", sender="Example Card", received="2026-02-10 00:00:00")
        rec3["pdf_metadata"]["current_status"] = "Shred Complete"
        self.store.upsert_item(rec3)
        self.assertEqual([r["mail_id"] for r in self.store.list()], ["2", "3", "1"])
        self.assertEqual([r["mail_id"] for r in self.store.list(sender="tax")], ["1"])
        self.assertEqual([r["mail_id"] for r in self.store.list(status="Shred")], ["3"])
        self.assertEqual([r["mail_id"] for r in self.store.list(since="2026-02-01")], ["2", "3"])
        self.assertEqual([r["mail_id"] for r in self.store.list(until="2026-01-31")], ["1"])
        self.assertEqual([r["mail_id"] for r in self.store.list(missing_pdf=True)], ["3", "1"])
        self.assertEqual([r["mail_id"] for r in self.store.list(missing_text=True)], ["3"])

    def test_senders_and_stats(self):
        self._add("1", "x", sender="Acme Bank")
        self._add("2", "y", sender="Acme Bank")
        self._add("3", "z", sender=None)
        senders = self.store.senders()
        self.assertEqual((senders[0]["sender"], senders[0]["n"]), ("Acme Bank", 2))
        self.assertEqual(senders[1]["sender"], "(unknown)")
        st = self.store.stats()
        self.assertEqual((st["items"], st["with_text"], st["pages"]), (3, 3, 3))


class PortabilityTests(unittest.TestCase):
    def test_relative_and_legacy_absolute_paths_survive_archive_move_and_local_state_dir(self):
        import os
        import shutil
        from unittest import mock
        from postscanmail import config, sync
        from postscanmail.store import Store, resolve_media_path

        with tempfile.TemporaryDirectory() as tmp:
            root_a = Path(tmp) / "host-archive"
            root_b = Path(tmp) / "container-data"
            state_dir = Path(tmp) / "local-state"
            item_dir = root_a / "mail" / "2026" / "2026-11" / "99 Acme"
            item_dir.mkdir(parents=True)
            (item_dir / "meta.json").write_text('{"mail_id":"99","sender_name":"Acme"}')
            (item_dir / "text.txt").write_text("Page one hello\fPage two world")
            (item_dir / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")

            # Seed DB with legacy absolute path from root_a
            s_a = config.Settings(api_key="k", base_url="https://api.postscanmail.com/api/account-docs/v2", data_dir=root_a)
            st_a = Store(s_a.db_path, data_dir=root_a)
            st_a.upsert_item(item("99", sender="Acme", received="2026-11-01 00:00:00"))
            st_a.set_files(
                "99",
                dir="mail/2026/2026-11/99 Acme",
                pdf_path=str(item_dir / "scan.pdf"),
                text_path=str(item_dir / "text.txt"),
                text_chars=29,
                pages=2,
            )
            st_a.reindex_fts("99")
            st_a.close()

            # Move archive to root_b (simulating container /data mount) and separate state dir via PSM_LOCAL_STATE_DIR
            shutil.move(str(root_a), str(root_b))
            with mock.patch.dict(os.environ, {"PSM_DATA_DIR": str(root_b), "PSM_LOCAL_STATE_DIR": str(state_dir)}):
                s_b = config.settings()
            self.assertEqual(s_b.state_dir, state_dir)
            self.assertEqual(s_b.db_path, state_dir / "index.db")
            self.assertEqual(s_b.lock_path, state_dir / ".sync.lock")

            # Open legacy DB moved into root_b — legacy absolute path must resolve inside root_b via rel_dir fallback
            st_b = Store(root_b / "index.db", data_dir=root_b)
            self.addCleanup(st_b.close)
            self.assertEqual(st_b.page_text("99", 2), "Page two world")
            self.assertIsNone(st_b.page_text("99", 99))
            self.assertIsNone(resolve_media_path(root_b, None))
            self.assertIsNone(resolve_media_path(root_b, "../escape.txt"))
            # Missing text file returns None from page_text
            st_b.set_files("99", text_path="mail/2026/2026-11/99 Acme/missing.txt")
            self.assertIsNone(st_b.page_text("99", 1))

            # Reindex normalizes paths to portable relative POSIX paths and preserves FTS
            s_rel = config.Settings(api_key="k", base_url="https://api.postscanmail.com/api/account-docs/v2", data_dir=root_b)
            self.assertEqual(sync.reindex_all(st_b, s_rel), 1)
            row = st_b.get("99")
            self.assertEqual(row["pdf_path"], "mail/2026/2026-11/99 Acme/scan.pdf")
            self.assertEqual(row["text_path"], "mail/2026/2026-11/99 Acme/text.txt")
            self.assertEqual([h.mail_id for h in st_b.search("world")], ["99"])


class AuditTests(unittest.TestCase):
    def test_summary_flags_missing_and_held(self):
        from postscanmail.audit import AuditRow, summary

        rows = [
            AuditRow("1", "2026-01-01", "Scan Complete", "Tax Agency", True, True, 2, 900, 127, False, True),
            AuditRow("2", "2026-01-01", "Shred Complete", "Acme Bank", False, True, None, 0, None, False, False),
            AuditRow("3", "2026-01-01", "Shred Pending", None, True, True, 1, 50, 51, True, True),
        ]
        rep = summary(rows)
        self.assertEqual(rep["missing_pdf"], ["2"])
        self.assertEqual(rep["missing_text"], ["2"])
        self.assertEqual(rep["thin_text"], ["3"])
        self.assertEqual(rep["envelope_only"], ["3"])
        self.assertEqual([r["mail_id"] for r in rep["low_res"]], ["3"])
        self.assertEqual([r["mail_id"] for r in rep["held_at_facility"]], ["1", "3"])
        self.assertEqual(rep["resolution_bands"], {"standard_100-140": 1, "unknown": 1, "very_low_<100": 1})


if __name__ == "__main__":
    unittest.main()
