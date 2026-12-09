import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from postscanmail import archive, audit, mcp_server
from postscanmail.config import Settings
from postscanmail.store import Store

from .helpers import FakeApi, item


class McpServerUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.s = Settings(
            api_key="k1",
            base_url="https://api.postscanmail.com/api/account-docs/v2",
            data_dir=self.data,
        )
        self.api = FakeApi(
            items=[
                item("10", sender="Tax Agency", received=f"{date.today().isoformat()} 09:00:00", address_id=9001),
                item("11", sender="Acme Bank", received="2025-05-01 09:00:00", address_id=9002),
            ],
            per_page=2,
        )
        self.client = self.api.client()

        store = Store(self.s.db_path)
        pdf = self.data / "10.pdf"
        cov = self.data / "10.jpg"
        txt = self.data / "10.txt"
        pdf.write_bytes(b"%PDF-1.4\n%%EOF")
        cov.write_bytes(b"\xff\xd8\xff\xd9")
        txt.write_text("Notice 1001 balance due\fpage two payment voucher")
        store.upsert_item(self.api.items[0])
        store.set_files("10", pdf_path=str(pdf), cover_path=str(cov), text_path=str(txt), text_chars=48, pages=2)
        store.reindex_fts("10")

        store.upsert_item(self.api.items[1])
        store.close()

        self.download_fn = None

        def make_client():
            c = self.api.client()
            if self.download_fn is not None:
                c.download = self.download_fn  # type: ignore[method-assign]
            return c

        self.patches = [
            mock.patch.object(mcp_server, "_s", self.s),
            mock.patch.object(mcp_server, "_client", make_client),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_retrieval_tools(self):
        hits = mcp_server.search_mail("Notice 1001")
        self.assertEqual([h["mail_id"] for h in hits], ["10"])

        passages = mcp_server.search_passages("voucher")
        self.assertEqual((passages[0]["mail_id"], passages[0]["page"]), ("10", 2))

        listed = mcp_server.list_mail(sender="Tax")
        self.assertEqual([r["mail_id"] for r in listed], ["10"])

        meta = mcp_server.get_mail("10")
        self.assertEqual(meta["sender"], "Tax Agency")
        with self.assertRaises(ValueError):
            mcp_server.get_mail("999")

        self.assertIn("Notice 1001", mcp_server.read_mail_text("10"))
        self.assertEqual(mcp_server.read_mail_text("10", max_chars=-5), "")
        with self.assertRaises(ValueError):
            mcp_server.read_mail_text("11")

        # Tampered text_path outside data_dir must be rejected
        with tempfile.NamedTemporaryFile(mode="w") as outside:
            outside.write("host-secret")
            outside.flush()
            st = Store(self.s.db_path)
            st.set_files("11", text_path=outside.name)
            st.close()
            with self.assertRaises(ValueError):
                mcp_server.read_mail_text("11")

        full = mcp_server.read_mail("10", max_chars=10)
        self.assertTrue(full["truncated"])
        self.assertEqual(len(full["text"]), 10)
        self.assertEqual(mcp_server.read_mail("10", max_chars=-1)["text"], "")
        with self.assertRaises(ValueError):
            mcp_server.read_mail("999")

        recent = mcp_server.recent_mail(days=7)
        self.assertEqual([r["mail_id"] for r in recent], ["10"])

        stats = mcp_server.mail_stats()
        self.assertEqual(stats["items"], 2)
        self.assertEqual(stats["data_dir"], str(self.data))

        senders = mcp_server.list_senders()
        self.assertEqual(len(senders), 2)

        with mock.patch.object(audit, "_images", return_value=[(1050, 1390, 127)]):
            rep = mcp_server.audit_mail()
        self.assertEqual(rep["items"], 2)
        self.assertEqual(rep["missing_pdf"], ["11"])

        self.assertEqual(mcp_server.storage_info()["engine"], "local")
        self.assertTrue(mcp_server.storage_info(verify=True)["verified"])
        self.assertEqual(mcp_server.get_schema("mailing-address")["title"], "MailingAddress")

    def test_view_page_and_cover_tools(self):
        def fake_pdftoppm(cmd, **kw):
            out_prefix = Path(cmd[-1])
            Path(f"{out_prefix}.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch("subprocess.run", side_effect=fake_pdftoppm) as run:
            img = mcp_server.view_mail_page("10", page=2, dpi=999)
            self.assertEqual(img.data, b"\x89PNG\r\n\x1a\nfake")
            self.assertEqual(run.call_args[0][0][2], "200")

        with (
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "bad pdf")),
            self.assertRaises(RuntimeError),
        ):
            mcp_server.view_mail_page("10", page=1)

        with self.assertRaises(ValueError):
            mcp_server.view_mail_page("10", page=9)
        with self.assertRaises(ValueError):
            mcp_server.view_mail_page("11", page=1)

        cover = mcp_server.view_mail_cover("10")
        self.assertEqual(cover._format, "jpeg")

        # PNG bytes saved in cover.jpg must report PNG format
        (self.data / "10.jpg").write_bytes(b"\x89PNG\r\n\x1a\nfake")
        png_cover = mcp_server.view_mail_cover("10")
        self.assertEqual(png_cover._format, "png")

        with self.assertRaises(ValueError):
            mcp_server.view_mail_cover("11")

    def test_sync_and_remote_action_tools_and_confirmation_guard(self):
        def fake_dl(url, dest):
            Path(dest).write_bytes(b"%PDF-1.4\n%%EOF" if str(dest).endswith(".pdf") else b"\xff\xd8\xff\xd9")
            return 14

        self.download_fn = fake_dl
        with (
            mock.patch.object(archive, "extract_text", lambda pdf, **kw: ("ocr text", "fake")),
            mock.patch.object(archive, "pdf_pages", lambda pdf: 1),
        ):
            rep = mcp_server.sync_mail(limit=1)
        self.assertEqual(rep["seen"], 2)

        rules = mcp_server.list_automation_rules()
        self.assertEqual(rules[0]["user_full_name"], "Alex")

        with self.assertRaises(ValueError):
            mcp_server.set_automation_rule("auto_shred", True)
        with self.assertRaises(ValueError):
            mcp_server.set_automation_rule("auto_discard", True)
        res = mcp_server.set_automation_rule("auto_ai_summary", True)
        self.assertEqual(res["echo"], {"automation_name": "auto_ai_summary", "is_active": 1})

        # Multi-address batch grouping
        multi = mcp_server.open_items(["10", "11"])
        self.assertEqual(len(multi), 2)
        self.assertEqual({r["path"] for r in multi}, {"/addresses/9001/items/actions/open", "/addresses/9002/items/actions/open"})

        self.assertEqual(mcp_server.cancel_open_items(["10"], address_id="99")["path"], "/addresses/99/items/actions/open/cancel")

        # Destructive tools default to non-executing preview
        preview_shred = mcp_server.shred_item("10", delete_digital_copy=True)
        self.assertFalse(preview_shred["executed"])
        self.assertTrue(preview_shred["requires_confirmation"])
        preview_discard = mcp_server.discard_item("10")
        self.assertFalse(preview_discard["executed"])
        self.assertTrue(preview_discard["requires_confirmation"])

        # Execute only when confirmed_by_user=True
        self.assertEqual(
            mcp_server.shred_item("10", delete_digital_copy=True, confirmed_by_user=True)["path"],
            "/addresses/9001/items/actions/shred",
        )
        self.assertEqual(mcp_server.cancel_shred_items(["10"])["path"], "/addresses/9001/items/actions/shred/cancel")
        self.assertEqual(
            mcp_server.discard_item("10", confirmed_by_user=True)["path"],
            "/addresses/9001/items/actions/discard",
        )
        self.assertEqual(mcp_server.cancel_discard_items(["10"])["path"], "/addresses/9001/items/actions/discard/cancel")
        self.assertEqual(mcp_server.rescan_item("10", rescan_type=2, comment="blurry")["path"], "/addresses/9001/items/actions/rescan")
        self.assertEqual(mcp_server.cancel_rescan_item("10", address_id="99")["path"], "/addresses/99/items/actions/rescan/cancel")

        with self.assertRaises(ValueError):
            mcp_server.open_items([])
        with self.assertRaises(ValueError):
            mcp_server.shred_item("unknown_id", confirmed_by_user=True)

    def test_resources_prompts_and_main(self):
        self.assertIn("Notice 1001", mcp_server.mail_text_resource("10"))
        meta = json.loads(mcp_server.mail_meta_resource("10"))
        self.assertEqual(meta["mail_id"], "10")
        stats = json.loads(mcp_server.mail_stats_resource())
        self.assertEqual(stats["items"], 2)
        self.assertEqual(json.loads(mcp_server.storage_resource())["engine"], "local")
        self.assertGreaterEqual(len(json.loads(mcp_server.schemas_catalog_resource())), 7)
        self.assertEqual(json.loads(mcp_server.schema_resource("physical-mail"))["title"], "PhysicalMailItem")
        self.assertEqual(json.loads(mcp_server.mail_schema_doc_resource("10"))["mail_id"], "10")
        with self.assertRaises(ValueError):
            mcp_server.mail_schema_doc_resource("999")

        self.assertIn("recent_mail(days=30)", mcp_server.mail_digest(days=30))
        self.assertIn("shred_item", mcp_server.mail_triage())
        self.assertIn("tax notice", mcp_server.mail_search_qa("tax notice"))
        self.assertIn("audit_mail(low_ppi=120)", mcp_server.mail_audit(low_ppi=120))

        with mock.patch.object(mcp_server.server, "run") as run:
            mcp_server.main()
            run.assert_called_once_with("stdio")

    def test_real_client_factory(self):
        self.patches[1].stop()
        try:
            c = mcp_server._client()
            c.close()
        finally:
            self.patches[1].start()


class McpStdioProtocolTests(unittest.TestCase):
    """End-to-end stdio MCP protocol test spawning postscanmail-mcp against an isolated archive."""

    def test_stdio_handshake_tools_resources_and_prompts(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            store = Store(data / "index.db")
            store.upsert_item(item("42", sender="Acme Treasury", received="2026-11-10 12:00:00"))
            txt = data / "42.txt"
            txt.write_text("Refund check enclosed for $123.45\fpage two details")
            store.set_files("42", text_path=str(txt), text_chars=50, pages=2)
            store.reindex_fts("42")
            store.close()

            env = {**os.environ, "PSM_DATA_DIR": str(data), "POSTSCANMAIL_API_KEY": "test-key"}
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "postscanmail.mcp_server"],
                env=env,
            )

            async def run_session():
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as session:
                        init = await session.initialize()
                        self.assertEqual(init.server_info.name, "postscanmail")
                        self.assertEqual(init.server_info.title, "Unofficial MCP Server for PostScan Mail")

                        tools = await session.list_tools()
                        tool_names = {t.name for t in tools.tools}
                        self.assertEqual(len(tool_names), 27)
                        self.assertIn("audit_mail", tool_names)
                        self.assertIn("storage_info", tool_names)
                        self.assertIn("get_schema", tool_names)
                        self.assertIn("get_mail_extraction", tool_names)
                        self.assertIn("save_mail_extraction", tool_names)
                        self.assertIn("search_passages", tool_names)
                        by_name = {t.name: t for t in tools.tools}
                        self.assertTrue(by_name["shred_item"].annotations.destructive_hint)
                        self.assertTrue(by_name["search_mail"].annotations.read_only_hint)
                        self.assertTrue(by_name["get_mail_extraction"].annotations.read_only_hint)
                        self.assertFalse(by_name["save_mail_extraction"].annotations.read_only_hint)
                        self.assertTrue(by_name["open_items"].annotations.open_world_hint)

                        prompts = await session.list_prompts()
                        self.assertEqual(
                            {p.name for p in prompts.prompts},
                            {"mail_digest", "mail_triage", "mail_search_qa", "mail_audit", "mail_extract"},
                        )
                        p_res = await session.get_prompt("mail_digest", {"days": "7"})
                        self.assertIn("recent_mail(days=7)", p_res.messages[0].content.text)
                        ext_prompt = await session.get_prompt("mail_extract", {"mail_id": "42"})
                        self.assertIn("save_mail_extraction", ext_prompt.messages[0].content.text)

                        res_list = await session.list_resources()
                        uris = {str(r.uri) for r in res_list.resources}
                        self.assertIn("psm://stats", uris)
                        self.assertIn("psm://storage", uris)
                        self.assertIn("psm://schemas", uris)

                        schema_res = await session.read_resource("psm://schemas/physical-mail")
                        self.assertEqual(json.loads(schema_res.contents[0].text)["title"], "PhysicalMailItem")

                        sdoc_res = await session.read_resource("psm://mail/42/schema-doc")
                        self.assertEqual(json.loads(sdoc_res.contents[0].text)["address"]["address_id"], "9001")

                        stats_res = await session.read_resource("psm://stats")
                        self.assertEqual(json.loads(stats_res.contents[0].text)["items"], 1)

                        meta_res = await session.read_resource("psm://mail/42/meta")
                        self.assertEqual(json.loads(meta_res.contents[0].text)["sender"], "Acme Treasury")

                        text_res = await session.read_resource("psm://mail/42/text")
                        self.assertIn("Refund check", text_res.contents[0].text)

                        call = await session.call_tool("search_passages", {"query": "Refund?"})
                        self.assertFalse(call.is_error)
                        self.assertIn("Acme Treasury", call.content[0].text)

            asyncio.run(run_session())


if __name__ == "__main__":
    unittest.main()
