import contextlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from postscanmail.api import PostScanMailClient, PostScanMailError

from .helpers import BASE, FakeApi, item


class ApiClientTests(unittest.TestCase):
    def test_requires_api_key_and_valid_https_base_url(self):
        with self.assertRaises(RuntimeError):
            PostScanMailClient(None)
        for bad_url in ("http://api.postscanmail.com", "https://user:pass@api.postscanmail.com", "not-a-url"):
            with self.assertRaises(ValueError):
                PostScanMailClient("k1", base_url=bad_url)

    def test_context_manager_closes_client(self):
        with FakeApi().client() as c:
            self.assertEqual(c.list_items()["total"], 3)
        self.assertTrue(c._http.is_closed)

    def test_list_items_unwraps_live_paginator(self):
        page = FakeApi().client().list_items(page=1)
        self.assertEqual([i["mail_id"] for i in page["data"]], ["1", "2"])
        self.assertEqual(page["total"], 3)
        self.assertEqual(page["last_page"], 2)

    def test_iter_items_walks_all_pages_and_drops_sentinel(self):
        api = FakeApi(items=[item(str(i)) for i in range(5)], per_page=2)
        ids = [i["mail_id"] for i in api.client().iter_items()]
        self.assertEqual(ids, ["0", "1", "2", "3", "4"])
        self.assertEqual(len([r for r in api.requests if r.url.path.endswith("/items")]), 3)

    def test_iter_items_rejects_unexpected_page_and_missing_items(self):
        c = FakeApi().client()
        with (
            mock.patch.object(c, "list_items", return_value={"total": 2, "current_page": 9, "data": [item("1")]}),
            self.assertRaises(RuntimeError),
        ):
            list(c.iter_items())

        with (
            mock.patch.object(c, "list_items", return_value={"total": 5, "current_page": 1, "last_page": 1, "data": [item("1")]}),
            self.assertRaises(RuntimeError),
        ):
            list(c.iter_items())

    def test_sort_order_and_page_are_sent(self):
        api = FakeApi()
        api.client().list_items(page=2, sort_order="asc")
        self.assertEqual(dict(api.requests[-1].url.params), {"page": "2", "sort_order": "asc"})

    def test_error_envelope_is_parsed(self):
        with self.assertRaises(PostScanMailError) as cm:
            FakeApi().client(api_key="wrong").list_items()
        self.assertEqual(cm.exception.http_status, 401)
        self.assertEqual(cm.exception.code, 429)
        self.assertIn("Key is not correct", str(cm.exception))

    def test_rate_limit_retries_and_non_json_error(self):
        calls = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            if calls["n"] == 1:
                return httpx.Response(429, text="slow down")
            return httpx.Response(502, text="bad gateway")

        c = PostScanMailClient("k1", BASE)
        c._http = httpx.Client(base_url=BASE, headers=c._http.headers, transport=httpx.MockTransport(handler))
        with (
            mock.patch("time.sleep") as sleep,
            self.assertRaises(PostScanMailError) as cm,
        ):
            c.list_items()
        sleep.assert_called_once_with(1)
        self.assertEqual(cm.exception.http_status, 502)
        self.assertIsNone(cm.exception.code)
        self.assertIn("HTTP 502", str(cm.exception))

    def test_page_rejects_malformed_shapes(self):
        with self.assertRaises(PostScanMailError):
            PostScanMailClient._page(["not-a-dict"])
        with self.assertRaises(PostScanMailError):
            PostScanMailClient._page({"data": [123]})
        with self.assertRaises(PostScanMailError):
            PostScanMailClient._page({"data": "not-a-list"})

    def test_item_actions_hit_address_scoped_paths(self):
        api = FakeApi()
        c = api.client()
        c.open_items(9001, ["1", "2"])
        c.cancel_open_items(9001, ["1"])
        c.shred_item(9001, "1", delete_digital_copy=True)
        c.cancel_shred_items(9001, ["1"])
        c.discard_item(9001, "2", delete_digital_copy=False)
        c.cancel_discard_items(9001, ["2"])
        c.rescan_item("9001", "1", 2, "blurry")
        c.rescan_item("9001", "2", 2)
        c.cancel_rescan_item(9001, "1")
        paths = [r.url.path.split("/v2")[1] for r in api.requests]
        self.assertEqual(paths, [
            "/addresses/9001/items/actions/open",
            "/addresses/9001/items/actions/open/cancel",
            "/addresses/9001/items/actions/shred",
            "/addresses/9001/items/actions/shred/cancel",
            "/addresses/9001/items/actions/discard",
            "/addresses/9001/items/actions/discard/cancel",
            "/addresses/9001/items/actions/rescan",
            "/addresses/9001/items/actions/rescan",
            "/addresses/9001/items/actions/rescan/cancel",
        ])
        self.assertEqual(json.loads(api.requests[0].content), {"mail_ids": ["1", "2"]})
        self.assertEqual(json.loads(api.requests[2].content), {"mail_id": "1", "delete_digital_copy": True})
        self.assertEqual(json.loads(api.requests[4].content), {"mail_id": "2", "delete_digital_copy": False})
        self.assertEqual(json.loads(api.requests[6].content), {"mail_id": "1", "rescan_type": 2, "comment": "blurry"})
        self.assertEqual(json.loads(api.requests[7].content), {"mail_id": "2", "rescan_type": 2})

        for bad_addr in ("../../x?", "9001#frag", "9001/extra", ""):
            with self.assertRaises(ValueError):
                c.open_items(bad_addr, ["1"])

    def test_set_system_rule_sends_int_flag(self):
        api = FakeApi()
        api.client().set_system_rule("auto_shred", False)
        self.assertEqual(api.requests[-1].method, "PUT")
        self.assertEqual(json.loads(api.requests[-1].content), {"automation_name": "auto_shred", "is_active": 0})

    def test_list_system_rules(self):
        rules = FakeApi().client().list_system_rules()["data"]
        self.assertEqual(rules[0]["user_full_name"], "Alex")

    def test_download_image_formats_and_error_conditions(self):
        c = FakeApi().client()
        url = "https://api.postscanmail.com/signed/asset"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Valid JPEG
            jpg = root / "cover.jpg"
            with mock.patch("httpx.stream", return_value=contextlib.nullcontext(httpx.Response(200, content=b"\xff\xd8\xffBODY\xff\xd9"))):
                n = c.download(url, jpg)
            self.assertEqual(n, 9)

            # Valid PNG
            png = root / "cover.png"
            png_bytes = b"\x89PNG\r\n\x1a\nBODY\x00\x00\x00\x00IEND\xaeB`\x82"
            with mock.patch("httpx.stream", return_value=contextlib.nullcontext(httpx.Response(200, content=png_bytes))):
                n = c.download(url, png)
            self.assertEqual(n, len(png_bytes))

            # HTTP error status
            with (
                mock.patch("httpx.stream", return_value=contextlib.nullcontext(httpx.Response(404))),
                self.assertRaises(RuntimeError),
            ):
                c.download(url, jpg)

            # Size limit exceeded
            class HugeResponse:
                is_redirect = False
                status_code = 200

                def iter_bytes(self):
                    yield b"x" * (65 * 1024 * 1024)
                    yield b"x" * (65 * 1024 * 1024)

            with (
                mock.patch("httpx.stream", return_value=contextlib.nullcontext(HugeResponse())),
                self.assertRaises(ValueError),
            ):
                c.download(url, jpg)

            # Too many same-origin redirects
            redir = httpx.Response(302, headers={"location": "/signed/next"})
            with (
                mock.patch("httpx.stream", return_value=contextlib.nullcontext(redir)),
                self.assertRaises(ValueError),
            ):
                c.download(url, jpg)

            # Transport error wrapped without leaking URL
            with (
                mock.patch("httpx.stream", side_effect=httpx.ConnectError("boom")),
                self.assertRaises(RuntimeError) as cm,
            ):
                c.download(url + "?sig=topsecret", jpg)
            self.assertNotIn("topsecret", str(cm.exception))

            # Non-default API port must match asset port
            c_port = PostScanMailClient("k1", "https://api.postscanmail.com:8443/api/account-docs/v2")
            with self.assertRaises(ValueError):
                c_port.download("https://api.postscanmail.com/signed/asset", jpg)
            with mock.patch("httpx.stream", return_value=contextlib.nullcontext(httpx.Response(200, content=b"\xff\xd8\xffBODY\xff\xd9"))):
                self.assertEqual(c_port.download("https://api.postscanmail.com:8443/signed/asset", jpg), 9)
            c_port.close()


if __name__ == "__main__":
    unittest.main()
