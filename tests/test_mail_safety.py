import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from .helpers import FakeApi, item


class MailSafety(unittest.TestCase):
    def test_duplicate_and_drifting_census(self):
        c = FakeApi().client()
        for pages in (
            [
                {"total": 2, "data": [item("1")], "last_page": 2},
                {"total": 3, "data": [item("2")]},
            ],
            [{"total": 2, "data": [item("1"), item("1")]}],
        ):
            with (
                patch.object(c, "list_items", side_effect=pages),
                self.assertRaises(RuntimeError),
            ):
                list(c.iter_items())

    def test_signed_transfer_is_atomic_and_has_no_api_credentials(self):
        client = FakeApi().client()
        url = "https://api.postscanmail.com/asset?sig=secret"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scan.pdf"
            path.write_bytes(b"previous")
            for response in (
                httpx.Response(
                    302, headers={"location": "https://other.example/secret"}
                ),
                httpx.Response(200, content=b"%PDF-incomplete"),
            ):
                with (
                    patch(
                        "httpx.stream", return_value=contextlib.nullcontext(response)
                    ) as call,
                    self.assertRaises(ValueError) as error,
                ):
                    client.download(url, path)
                self.assertNotIn("secret", str(error.exception))
                self.assertNotIn("headers", call.call_args.kwargs)
                self.assertEqual(path.read_bytes(), b"previous")
                self.assertEqual(list(path.parent.iterdir()), [path])
            with patch(
                "httpx.stream",
                return_value=contextlib.nullcontext(
                    httpx.Response(200, content=b"%PDF-file\n%%EOF")
                ),
            ):
                client.download(url, path)
            self.assertEqual(path.read_bytes(), b"%PDF-file\n%%EOF")

    def test_eviction_and_same_item_rescan_after_metadata_poll(self):
        from . import test_archive_sync
        from postscanmail import sync
        from postscanmail.store import Store

        fixture = test_archive_sync.SyncTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        store = Store(fixture.s.db_path)
        self.addCleanup(store.close)
        sync.sync(fixture.client, store, fixture.s, workers=1)
        page = store.media_path(store.get("1"), "pdf_path")
        self.assertIsNotNone(page)
        page.unlink()
        sync.sync(fixture.client, store, fixture.s, workers=1, reconcile_files=True)
        self.assertTrue(page.exists())
        fixture.api.items[0]["pdf_metadata"]["current_status"] = "Re-Scanned"
        fixture.downloads.clear()
        sync.sync(fixture.client, store, fixture.s, metadata_only=True)
        self.assertFalse(fixture.downloads)
        sync.sync(fixture.client, store, fixture.s, changed_only=True, workers=1)
        self.assertTrue(any("/1/scan.pdf" in u for u in fixture.downloads))
        fixture.downloads.clear()
        sync.sync(fixture.client, store, fixture.s, changed_only=True, workers=1)
        self.assertFalse(fixture.downloads)
