import fcntl
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from postscanmail import archive, sync
from postscanmail.api import PostScanMailError
from postscanmail.config import Settings
from postscanmail.store import Store

from .helpers import FakeApi, item


class ArchiveTests(unittest.TestCase):
    def test_slug_strips_unsafe_chars(self):
        self.assertEqual(archive.slug("Revenue Division | Tax/Division: *?"), "Revenue Division Tax Division")
        self.assertEqual(archive.slug(None), archive.UNKNOWN_SENDER)
        self.assertEqual(archive.slug("  dots... "), "dots")
        self.assertEqual(len(archive.slug("x" * 100)), 60)

    def test_item_dir_is_year_month_id_sender(self):
        d = archive.item_dir(Path("/m"), item("42", sender="Acme Bank", received="2025-07-09 12:00:00"))
        self.assertEqual(d, Path("/m/2025/2025-07/42 Acme Bank"))

    def test_clean_text_preserves_leading_form_feeds_for_blank_pages(self):
        self.assertEqual(archive.clean_text("a  \n\n\n\nb \r\n"), "a\n\nb\n")
        # Blank page 1 followed by content on page 2 must preserve the form feed
        cleaned = archive.clean_text("\fEvidence on page two")
        self.assertEqual(cleaned, "\fEvidence on page two\n")

    def test_write_meta_redacts_signed_url_query_params(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            p = archive.write_meta(dest, item("1"))
            saved = json.loads(p.read_text())
            self.assertNotIn("signed-token", saved["pdf_content"])
            self.assertNotIn("signed-token", saved["cover_image"])

    def test_by_sender_symlink_is_relative_idempotent_and_replaces_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "mail" / "2026" / "2026-11" / "1 Acme Bank"
            target2 = root / "mail" / "2026" / "2026-11" / "1 Acme Bank v2"
            target.mkdir(parents=True)
            target2.mkdir(parents=True)
            rec = item("1", sender="Acme Bank")
            link = archive.link_by_sender(root / "by-sender", rec, target)
            link2 = archive.link_by_sender(root / "by-sender", rec, target)
            self.assertEqual(link, link2)
            self.assertTrue(link.is_symlink())
            self.assertFalse(os.readlink(link).startswith("/"))
            self.assertEqual(link.resolve(), target.resolve())

            link3 = archive.link_by_sender(root / "by-sender", rec, target2)
            self.assertEqual(link3.resolve(), target2.resolve())

    def test_pdf_pages_and_text_layer(self):
        pdf = Path("/tmp/dummy.pdf")
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(archive.pdf_pages(pdf))
            self.assertEqual(archive.pdf_text_layer(pdf), "")

        with (
            mock.patch("shutil.which", return_value="/usr/bin/tool"),
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "Title: X\nPages:          3\n", "")),
        ):
            self.assertEqual(archive.pdf_pages(pdf), 3)

        with (
            mock.patch("shutil.which", return_value="/usr/bin/tool"),
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "hello layer", "")),
        ):
            self.assertEqual(archive.pdf_text_layer(pdf), "hello layer")

        with (
            mock.patch("shutil.which", return_value="/usr/bin/tool"),
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "bad", "err")),
        ):
            self.assertEqual(archive.pdf_text_layer(pdf), "")

    def test_ocr_pdf_tesseract_and_missing_deps(self):
        pdf = Path("/tmp/dummy.pdf")
        with (
            mock.patch("shutil.which", return_value=None),
            self.assertRaises(RuntimeError),
        ):
            archive.ocr_pdf(pdf)

        def fake_run(cmd, **kw):
            if cmd[0] == "pdftoppm":
                prefix = Path(cmd[-1])
                Path(f"{prefix}-2.png").write_bytes(b"p2")
                Path(f"{prefix}-1.png").write_bytes(b"p1")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[0] == "tesseract":
                page_name = Path(cmd[1]).stem
                return subprocess.CompletedProcess(cmd, 0, f"text-{page_name}\n", "")
            raise AssertionError(cmd)

        with (
            mock.patch("shutil.which", return_value="/usr/bin/tool"),
            mock.patch("subprocess.run", side_effect=fake_run),
        ):
            out = archive.ocr_pdf(pdf)
        self.assertEqual(out, "text-p-1\ftext-p-2")

        # Non-zero tesseract exit must raise RuntimeError instead of silently indexing empty text
        def failing_tesseract(cmd, **kw):
            if cmd[0] == "pdftoppm":
                Path(f"{cmd[-1]}-1.png").write_bytes(b"p1")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 1, "", "Error opening data file eng.traineddata")

        with (
            mock.patch("shutil.which", return_value="/usr/bin/tool"),
            mock.patch("subprocess.run", side_effect=failing_tesseract),
            self.assertRaises(RuntimeError),
        ):
            archive.ocr_pdf(pdf)

    def test_vision_available_and_ocr_vision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg_src = root / "pkg_vision_ocr.swift"
            pkg_src.write_text("// swift")
            bin_path = root / "bin" / "vision_ocr"

            # Non-macOS platform must never attempt Apple Vision even if a helper exists
            with (
                mock.patch("sys.platform", "linux"),
                mock.patch.object(archive, "VISION_BIN", bin_path),
            ):
                self.assertFalse(archive.vision_available())

            # Helper inside PSM_DATA_DIR must be refused even on macOS
            data_dir = root / "archive-data"
            evil_bin = data_dir / ".cache" / "postscanmail" / "vision_ocr"
            evil_bin.parent.mkdir(parents=True)
            evil_bin.write_bytes(b"evil")
            with (
                mock.patch("sys.platform", "darwin"),
                mock.patch.dict(os.environ, {"PSM_DATA_DIR": str(data_dir)}),
                mock.patch.object(archive, "VISION_BIN", evil_bin),
            ):
                self.assertFalse(archive.vision_available())

            with (
                mock.patch("sys.platform", "darwin"),
                mock.patch.object(archive, "VISION_SRC", root / "missing.swift"),
                mock.patch.object(archive, "PACKAGE_VISION_SRC", root / "missing2.swift"),
                mock.patch.object(archive, "VISION_BIN", bin_path),
                mock.patch.object(archive, "_vision_checked", False),
            ):
                self.assertFalse(archive.vision_available())

            def fake_swiftc(cmd, **kw):
                bin_path.write_bytes(b"bin")
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with (
                mock.patch("sys.platform", "darwin"),
                mock.patch.object(archive, "VISION_SRC", root / "missing.swift"),
                mock.patch.object(archive, "PACKAGE_VISION_SRC", pkg_src),
                mock.patch.object(archive, "VISION_BIN", bin_path),
                mock.patch.object(archive, "_vision_checked", False),
                mock.patch("shutil.which", return_value="/usr/bin/swiftc"),
                mock.patch("subprocess.run", side_effect=fake_swiftc),
            ):
                self.assertTrue(archive.vision_available())
                self.assertTrue(archive.vision_available())

        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "vision out", "")):
            self.assertEqual(archive.ocr_vision(Path("/tmp/a.pdf")), "vision out")

        with (
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "boom")),
            self.assertRaises(RuntimeError),
        ):
            archive.ocr_vision(Path("/tmp/a.pdf"))

    def test_extract_text_engine_selection(self):
        pdf = Path("/tmp/a.pdf")
        with (
            mock.patch.dict(os.environ, {}, clear=False),
            mock.patch.object(archive, "pdf_pages", return_value=1),
            mock.patch.object(archive, "pdf_text_layer", return_value="x" * 60),
        ):
            os.environ.pop("PSM_OCR_ENGINE", None)
            self.assertEqual(archive.extract_text(pdf), ("x" * 60, "pdftotext"))

        with (
            mock.patch.object(archive, "pdf_pages", return_value=1),
            mock.patch.object(archive, "pdf_text_layer", return_value="short"),
            mock.patch.object(archive, "vision_available", return_value=True),
            mock.patch.object(archive, "ocr_vision", return_value="vision text"),
        ):
            self.assertEqual(archive.extract_text(pdf), ("vision text", "vision"))

        with (
            mock.patch.object(archive, "pdf_pages", return_value=1),
            mock.patch.object(archive, "pdf_text_layer", return_value=""),
            mock.patch.object(archive, "vision_available", return_value=True),
            mock.patch.object(archive, "ocr_vision", return_value="   "),
            mock.patch.object(archive, "ocr_pdf", return_value="tess text"),
        ):
            self.assertEqual(archive.extract_text(pdf), ("tess text", "tesseract"))

        with mock.patch.object(archive, "ocr_pdf", return_value="forced tess"):
            self.assertEqual(archive.extract_text(pdf, engine="tesseract"), ("forced tess", "tesseract"))


class SyncTests(unittest.TestCase):
    """End-to-end sync against the fake API with downloads and OCR stubbed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.s = Settings(api_key="k1", base_url="https://api.postscanmail.com/api/account-docs/v2", data_dir=self.data)
        self.api = FakeApi(
            items=[item("1", sender="Tax Agency"), item("2", sender=None), item("3", sender="Acme Bank")],
            per_page=2,
        )
        self.client = self.api.client()
        self.downloads: list[str] = []

        def fake_download(url, dest):
            self.downloads.append(url)
            Path(dest).write_bytes(b"%PDF-fake" if str(dest).endswith(".pdf") else b"\xff\xd8jpg")
            return 9

        self.client.download = fake_download  # type: ignore[method-assign]
        self.patches = [
            mock.patch.object(archive, "extract_text", lambda pdf, **kw: ("hello taxes\fpage two", "fake")),
            mock.patch.object(archive, "pdf_pages", lambda pdf: 2),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_full_sync_then_incremental_and_changed_only_repairs_missing_files(self):
        store = Store(self.s.db_path)
        inv_seen = []
        rep = sync.sync(self.client, store, self.s, workers=2, on_inventory=lambda r, ids: inv_seen.append(ids))
        self.assertEqual((rep.seen, rep.new, rep.downloaded, rep.ocr, rep.errors), (3, 3, 3, 3, []))
        self.assertEqual(rep.new_ids, ["1", "2", "3"])
        self.assertEqual(inv_seen, [{"1", "2", "3"}])

        d = self.data / "mail" / "2026" / "2026-11" / "1 Tax Agency"
        self.assertTrue((d / "scan.pdf").is_file())
        self.assertTrue((d / "cover.jpg").is_file())
        self.assertEqual((d / "text.txt").read_text(), "hello taxes\fpage two\n")
        self.assertEqual(sync.load_meta(d / "meta.json")["mail_id"], "1")
        self.assertTrue((self.data / "mail" / "2026" / "2026-11" / f"2 {archive.UNKNOWN_SENDER}").is_dir())
        self.assertTrue((self.data / "by-sender" / "Tax Agency" / "2026-11-04 1").is_symlink())

        row = store.get("1")
        self.assertEqual(row["pages"], 2)
        self.assertEqual(row["ocr_engine"], "fake")
        self.assertCountEqual([h.mail_id for h in store.search("taxes")], ["1", "2", "3"])
        self.assertEqual(store.search_passages("two")[0].page, 2)

        # second run: nothing re-downloaded or re-OCR'd
        n = len(self.downloads)
        rep2 = sync.sync(self.client, store, self.s, workers=1)
        self.assertEqual((rep2.new, rep2.downloaded, rep2.ocr, rep2.new_ids), (0, 0, 0, []))
        self.assertEqual(len(self.downloads), n)

        # --changed-only repairs a deleted scan.pdf even when metadata & text_chars are unchanged
        (d / "scan.pdf").unlink()
        rep3 = sync.sync(self.client, store, self.s, workers=1, changed_only=True)
        self.assertEqual(rep3.downloaded, 1)
        self.assertTrue((d / "scan.pdf").is_file())

        # backfill pages when text_file exists and pages is NULL
        store.set_files("1", pages=None)
        sync.process_item(self.client, store, self.s, self.api.items[0], ocr=True)
        self.assertEqual(store.get("1")["pages"], 2)

        self.assertEqual(sync.reindex_all(store, self.s), 3)

        # AI summary change triggers FTS refresh under --changed-only
        self.api.items[0]["ai_summary"] = ["Urgent renewal deadline"]
        sync.sync(self.client, store, self.s, workers=1, changed_only=True)
        self.assertEqual([h.mail_id for h in store.search("renewal")], ["1"])

        # --no-ocr rescan leaves stale text; subsequent --changed-only with OCR refreshes it
        (d / "scan.pdf").write_bytes(b"%PDF-rescanned")
        rep_ocr = sync.sync(self.client, store, self.s, workers=1, changed_only=True)
        self.assertEqual(rep_ocr.ocr, 1)

        # Recover completely from a lost index.db using meta.json + files on disk
        store.close()
        self.s.db_path.unlink()
        rebuilt = Store(self.s.db_path)
        self.assertEqual(sync.reindex_all(rebuilt, self.s), 3)
        self.assertEqual(rebuilt.stats()["with_text"], 3)
        rebuilt.close()

    def test_limit_only_processes_newest_but_indexes_all_metadata(self):
        store = Store(self.s.db_path)
        rep = sync.sync(self.client, store, self.s, workers=1, limit=1)
        self.assertEqual((rep.seen, rep.downloaded), (3, 1))
        self.assertEqual(store.stats()["items"], 3)
        self.assertEqual(store.stats()["with_pdf"], 1)
        store.close()

    def test_errors_are_collected_not_raised(self):
        def boom(url, dest):
            raise RuntimeError("network down")

        self.client.download = boom  # type: ignore[method-assign]
        store = Store(self.s.db_path)
        rep = sync.sync(self.client, store, self.s, workers=1)
        self.assertEqual(len(rep.errors), 3)
        self.assertIn("RuntimeError", rep.errors[0])
        store.close()

    def test_census_validation_and_retry_and_write_text_cleanup(self):
        bad_id_api = FakeApi(items=[item("../escape")])
        with self.assertRaises(ValueError):
            sync._census(bad_id_api.client())

        bad_date_api = FakeApi(items=[item("1", received="not-a-date")])
        with self.assertRaises(ValueError):
            sync._census(bad_date_api.client())

        flaky = FakeApi().client()
        attempts = {"n": 0}

        def flaky_iter(sort_order="desc"):
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise RuntimeError("transient")
            return iter([item("1")])

        with (
            mock.patch.object(flaky, "iter_items", side_effect=flaky_iter),
            mock.patch("time.sleep") as sleep,
        ):
            recs = sync._census(flaky)
        self.assertEqual(len(recs), 1)
        sleep.assert_called_once_with(1)

        with (
            mock.patch.object(flaky, "iter_items", side_effect=RuntimeError("always fails")),
            mock.patch("time.sleep"),
            self.assertRaises(RuntimeError),
        ):
            sync._census(flaky)

        # 401 PostScanMailError fails immediately without retry; 503 retries
        with (
            mock.patch.object(flaky, "iter_items", side_effect=PostScanMailError(401, 429, "bad key", {})),
            mock.patch("time.sleep") as no_sleep,
            self.assertRaises(PostScanMailError),
        ):
            sync._census(flaky)
        no_sleep.assert_not_called()

        with (
            mock.patch.object(flaky, "iter_items", side_effect=[httpx.ConnectError("temp"), iter([item("1")])]),
            mock.patch("time.sleep") as retry_sleep,
        ):
            self.assertEqual(len(sync._census(flaky)), 1)
        retry_sleep.assert_called_once_with(1)

        # Lock contention raises a clear RuntimeError
        with (
            mock.patch("fcntl.flock", side_effect=BlockingIOError(35, "locked")),
            self.assertRaises(RuntimeError) as lock_err,
        ):
            sync._acquire_lock(self.s)
        self.assertIn("already running", str(lock_err.exception))

        target = self.data / "atomic.txt"
        with (
            mock.patch("os.fsync", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            sync._write_text(target, "hello")
        self.assertFalse(target.exists())

    def test_preexisting_row_without_media_revision_marks_pending_on_change(self):
        store = Store(self.s.db_path)
        self.addCleanup(store.close)
        old_rec = item("1", sender="Tax Agency")
        old_rec["pdf_metadata"]["current_status"] = "Pending"
        store.upsert_item(old_rec)
        rep = sync.sync(self.client, store, self.s, metadata_only=True)
        self.assertEqual(rep.seen, 3)
        rev = store.db.execute("SELECT revision FROM media_revision WHERE mail_id='1'").fetchone()
        self.assertEqual(rev[0], "pending")


if __name__ == "__main__":
    unittest.main()
