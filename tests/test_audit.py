import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from postscanmail import audit
from postscanmail.store import Store

from .helpers import item


class AuditModuleTests(unittest.TestCase):
    def test_images_parses_pdfimages_list_and_handles_missing_binary(self):
        sample = (
            "page   num  type   width height color comp bpc  enc interp  object ID x-ppi y-ppi size ratio\n"
            "--------------------------------------------------------------------------------------------\n"
            "   1     0 image    1050  1390  rgb     3   8  jpeg   no         7  0   127   127  120K 2.8%\n"
            "   2     1 smask     500   500  gray    1   8  image  no         8  0    72    72   10K 1.0%\n"
            "   2     2 image    1600   800  rgb     3   8  jpeg   no         9  0   150   150  110K 2.1%\n"
        )
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, sample, "")):
            rows = audit._images("/tmp/sample.pdf")
        self.assertEqual(rows, [(1050, 1390, 127), (1600, 800, 150)])

        with mock.patch("subprocess.run", side_effect=FileNotFoundError("pdfimages")):
            self.assertEqual(audit._images("/tmp/sample.pdf"), [])

    def test_audit_inspects_store_items_missing_text_zero_height_and_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root / "index.db")
            self.addCleanup(store.close)

            pdf1 = root / "1.pdf"
            cov1 = root / "1.jpg"
            txt1 = root / "1.txt"
            pdf1.write_bytes(b"%PDF-1.4\n%%EOF")
            cov1.write_bytes(b"\xff\xd8\xff\xd9")
            txt1.write_text("full text content")

            pdf2 = root / "2.pdf"
            pdf2.write_bytes(b"%PDF-1.4\n%%EOF")

            store.upsert_item(item("1", sender="Tax Agency", received="2026-11-04 10:00:00"))
            store.set_files("1", pdf_path=str(pdf1), cover_path=str(cov1), text_path=str(txt1), text_chars=1200, pages=2)

            rec2 = item("2", sender="Promo", received="2026-11-03 10:00:00")
            rec2["pdf_metadata"]["current_status"] = "Shred Complete"
            store.upsert_item(rec2)
            # text_path points to a missing file -> must report text_chars == 0
            store.set_files("2", pdf_path=str(pdf2), cover_path=None, text_path=str(root / "gone.txt"), text_chars=400, pages=1)

            store.upsert_item(item("3", sender="Unopened", received="2026-11-02 10:00:00"))

            def fake_images(path):
                if Path(path).resolve() == pdf1.resolve():
                    return [(1050, 1390, 150)]
                return [(1600, 800, 80)]

            with mock.patch.object(audit, "_images", side_effect=fake_images):
                rows = audit.audit(store)

            by_id = {r.mail_id: r for r in rows}
            self.assertTrue(by_id["1"].has_pdf)
            self.assertTrue(by_id["1"].has_cover)
            self.assertEqual(by_id["1"].text_chars, 1200)
            self.assertEqual(by_id["1"].min_ppi, 150)
            self.assertFalse(by_id["1"].envelope_only)
            self.assertTrue(by_id["1"].held)

            self.assertTrue(by_id["2"].has_pdf)
            self.assertFalse(by_id["2"].has_cover)
            self.assertEqual(by_id["2"].text_chars, 0)
            self.assertEqual(by_id["2"].min_ppi, 80)
            self.assertTrue(by_id["2"].envelope_only)
            self.assertFalse(by_id["2"].held)

            self.assertFalse(by_id["3"].has_pdf)
            self.assertIsNone(by_id["3"].min_ppi)

            rep = audit.summary(rows)
            self.assertEqual(rep["items"], 3)
            self.assertEqual(rep["missing_pdf"], ["3"])
            self.assertEqual(rep["missing_cover"], ["2", "3"])
            self.assertEqual(rep["missing_text"], ["2", "3"])
            self.assertEqual(rep["envelope_only"], ["2"])
            self.assertEqual(rep["resolution_bands"], {"good_140+": 1, "very_low_<100": 1, "unknown": 1})

            # Zero-height image does not raise ZeroDivisionError; provider_inventory filters held items
            store.db.execute("CREATE TABLE provider_inventory(mail_id TEXT PRIMARY KEY)")
            store.db.execute("INSERT INTO provider_inventory VALUES('3')")
            store.db.commit()
            with mock.patch.object(audit, "_images", return_value=[(100, 0, 120)]):
                inv_rows = audit.audit(store)
            inv_by_id = {r.mail_id: r for r in inv_rows}
            self.assertFalse(inv_by_id["1"].held)
            self.assertFalse(inv_by_id["1"].envelope_only)
            self.assertTrue(inv_by_id["3"].held)


if __name__ == "__main__":
    unittest.main()
