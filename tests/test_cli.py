import tempfile
import unittest
from pathlib import Path
from unittest import mock

from click.testing import CliRunner

from postscanmail import archive, audit, cli, schedule
from postscanmail.api import PostScanMailError
from postscanmail.config import Settings
from postscanmail.store import Store

from .helpers import FakeApi, item


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.settings = Settings(
            api_key="k1",
            base_url="https://api.postscanmail.com/api/account-docs/v2",
            data_dir=self.data,
        )
        self.api = FakeApi(
            items=[
                item("7", sender="Example Loans", address_id=9001, ai_summary=["Payment due soon"]),
                item("8", sender="Acme Bank", address_id=9002),
            ],
            per_page=2,
        )
        self.client = self.api.client()

        store = Store(self.settings.db_path)
        store.upsert_item(self.api.items[0])
        store.upsert_item(self.api.items[1])
        t = self.data / "7.txt"
        t.write_text("student loan statement\fpage two summary")
        pdf = self.data / "7.pdf"
        pdf.write_bytes(b"%PDF-1.4\n%%EOF")
        store.set_files("7", text_path=str(t), pdf_path=str(pdf), text_chars=39, pages=2)
        store.reindex_fts("7")
        store.close()

        self.download_fn = None

        def make_client(*a, **kw):
            c = self.api.client()
            if self.download_fn is not None:
                c.download = self.download_fn  # type: ignore[method-assign]
            return c

        self.patches = [
            mock.patch.object(cli, "settings", lambda: self.settings),
            mock.patch.object(cli, "PostScanMailClient", make_client),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def run_cli(self, *args, input=None):
        return CliRunner().invoke(cli.main, args, input=input, catch_exceptions=False)

    def test_search_list_show_text_open_stats_senders_passages_reindex(self):
        r = self.run_cli("search", "loan")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("Example Loans", r.output)
        r = self.run_cli("--json", "search", "loan")
        self.assertIn('"mail_id": "7"', r.output)

        r = self.run_cli("list", "-n", "5")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("Example Loans", r.output)
        r = self.run_cli("--json", "list", "-n", "5")
        self.assertIn('"mail_id": "7"', r.output)

        r = self.run_cli("show", "7", "--text")
        self.assertIn("student loan statement", r.output)
        self.assertIn("Payment due soon", r.output)
        r = self.run_cli("--json", "show", "7")
        self.assertIn('"mail_id": "7"', r.output)

        r = self.run_cli("text", "7")
        self.assertIn("student loan statement", r.output)
        r = self.run_cli("text", "999")
        self.assertNotEqual(r.exit_code, 0)

        with mock.patch("subprocess.run") as sp:
            r = self.run_cli("open", "7")
            self.assertEqual(r.exit_code, 0, r.output)
            sp.assert_called_once()
        r = self.run_cli("open", "999")
        self.assertNotEqual(r.exit_code, 0)

        r = self.run_cli("stats")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn('"items": 2', r.output)
        r = self.run_cli("--json", "stats")
        self.assertIn('"items": 2', r.output)

        r = self.run_cli("senders")
        self.assertIn("Example Loans", r.output)
        r = self.run_cli("--json", "senders")
        self.assertIn('"sender": "Example Loans"', r.output)

        r = self.run_cli("passages", "summary")
        self.assertIn("p2", r.output)
        r = self.run_cli("--json", "passages", "summary")
        self.assertIn('"page": 2', r.output)

        r = self.run_cli("reindex")
        self.assertIn("reindexed 2 items", r.output)

    def test_audit_command(self):
        with mock.patch.object(audit, "_images", return_value=[(1050, 1390, 90)]):
            r = self.run_cli("audit")
            self.assertEqual(r.exit_code, 0, r.output)
            self.assertIn("2 items", r.output)
            r = self.run_cli("--json", "audit")
            self.assertIn('"items": 2', r.output)

    def test_sync_command_ok_json_and_errors(self):
        def fake_dl(url, dest):
            Path(dest).write_bytes(b"%PDF-1.4\n%%EOF" if str(dest).endswith(".pdf") else b"\xff\xd8\xff\xd9")
            return 14

        self.download_fn = fake_dl
        with (
            mock.patch.object(archive, "extract_text", lambda pdf, **kw: ("synced text", "fake")),
            mock.patch.object(archive, "pdf_pages", lambda pdf: 1),
        ):
            r = self.run_cli("sync", "-j", "1")
            self.assertEqual(r.exit_code, 0, r.output)
            self.assertIn("seen 2", r.output)
            r = self.run_cli("--json", "sync", "-j", "1", "--metadata-only")
            self.assertEqual(r.exit_code, 0, r.output)
            self.assertIn('"seen": 2', r.output)

        def boom(url, dest):
            raise RuntimeError("down")

        self.download_fn = boom
        r = self.run_cli("sync", "--force", "-j", "1")
        self.assertEqual(r.exit_code, 1)

    def test_schedule_commands(self):
        with (
            mock.patch.object(schedule, "install", return_value=Path("/tmp/test.plist")),
            mock.patch.object(schedule, "uninstall", side_effect=[True, False]),
            mock.patch.object(schedule, "status", return_value={"installed": True, "loaded": True}),
            mock.patch.object(schedule, "run_now"),
        ):
            self.assertIn("installed", self.run_cli("schedule", "install").output)
            self.assertIn("removed", self.run_cli("schedule", "uninstall").output)
            self.assertIn("not installed", self.run_cli("schedule", "uninstall").output)
            self.assertIn('"installed": true', self.run_cli("schedule", "status").output)
            self.assertIn("started", self.run_cli("schedule", "run").output)

    def test_storage_and_schema_commands(self):
        ver = CliRunner().invoke(cli.main, ["--version"])
        self.assertEqual(ver.exit_code, 0)
        self.assertIn("psm, version", ver.output)

        self.assertIn('"engine": "local"', self.run_cli("storage", "info").output)
        self.assertIn('"verified": true', self.run_cli("storage", "check").output)
        self.assertIn('"items": 0', self.run_cli("storage", "push").output)
        self.assertNotEqual(self.run_cli("storage", "init-mount").exit_code, 0)

        vol = self.data / "nas"
        vol.mkdir()
        mnt_target = vol / "archive"
        s_mnt = Settings(
            api_key="k1",
            base_url="https://api.postscanmail.com/api/account-docs/v2",
            data_dir=mnt_target,
            storage_engine="mnt",
            storage_path=f"mnt://{mnt_target}",
        )
        with (
            mock.patch.object(cli, "settings", return_value=s_mnt),
            mock.patch.object(Path, "is_mount", lambda p: p == vol.resolve()),
        ):
            r_init = CliRunner().invoke(cli.main, ["storage", "init-mount"])
        self.assertEqual(r_init.exit_code, 0, r_init.output)
        self.assertIn('"verified": true', r_init.output)
        self.assertIn('"volume_id"', r_init.output)

        self.assertIn("PhysicalMailItem", self.run_cli("schema", "list").output)
        self.assertIn('"name": "physical-mail"', self.run_cli("--json", "schema", "list").output)
        self.assertIn('"title": "PhysicalMailItem"', self.run_cli("schema", "show", "physical-mail").output)
        self.assertIn('"title": "PostScanMailSchemaBundle"', self.run_cli("schema", "show").output)

        export_dir = self.data / "exported-schemas"
        self.assertIn("exported 9 schema files", self.run_cli("schema", "export", str(export_dir)).output)
        self.assertIn("physical-mail.schema.json", self.run_cli("--json", "schema", "export", str(export_dir)).output)

        self.assertIn('"mail_id": "7"', self.run_cli("schema", "item", "7").output)
        self.assertNotEqual(self.run_cli("schema", "item", "999").exit_code, 0)

    def test_api_commands_redact_urls_group_addresses_and_confirm(self):
        items_out = self.run_cli("api", "items")
        self.assertEqual(items_out.exit_code, 0)
        self.assertNotIn("signed-token", items_out.output)

        self.assertIn("Alex", self.run_cli("api", "rules").output)
        self.assertIn("Alex", self.run_cli("--json", "api", "rules").output)
        self.assertEqual(self.run_cli("api", "rule", "auto_ai_summary", "on").exit_code, 0)
        self.assertNotEqual(self.run_cli("api", "rule", "auto_shred", "on", input="n\n").exit_code, 0)
        self.assertEqual(self.run_cli("api", "rule", "auto_shred", "on", input="y\n").exit_code, 0)

        # Multi-address batch splits into per-address calls
        multi_out = self.run_cli("api", "open", "7,8")
        self.assertEqual(multi_out.exit_code, 0)
        self.assertIn("/addresses/9001/items/actions/open", multi_out.output)
        self.assertIn("/addresses/9002/items/actions/open", multi_out.output)

        self.assertEqual(self.run_cli("api", "cancel-open", "7", "--address", "9001").exit_code, 0)
        self.assertEqual(self.run_cli("api", "cancel-shred", "7").exit_code, 0)
        self.assertEqual(self.run_cli("api", "cancel-discard", "7").exit_code, 0)
        self.assertEqual(self.run_cli("api", "rescan", "7", "-c", "blurry").exit_code, 0)
        self.assertEqual(self.run_cli("api", "cancel-rescan", "7").exit_code, 0)
        self.assertEqual(self.run_cli("api", "shred", "7", input="y\n").exit_code, 0)
        self.assertEqual(self.run_cli("api", "discard", "7", "--delete-digital-copy", input="y\n").exit_code, 0)

        self.assertNotEqual(self.run_cli("api", "open", " , ").exit_code, 0)
        self.assertNotEqual(self.run_cli("api", "open", "999").exit_code, 0)

    def test_missing_item_is_a_clean_error(self):
        r = self.run_cli("show", "999")
        self.assertNotEqual(r.exit_code, 0)
        self.assertIn("not in local index", r.output)

    def test_destructive_api_commands_require_confirmation(self):
        r = CliRunner().invoke(cli.main, ["api", "shred", "7"], input="n\n")
        self.assertIn("Really shred", r.output)
        self.assertNotEqual(r.exit_code, 0)

    def test_entry_handles_errors_cleanly(self):
        for exc in (
            PostScanMailError(401, 429, "bad key", {}),
            RuntimeError("missing key"),
            BlockingIOError("sync already running"),
        ):
            with (
                mock.patch.object(cli, "main", side_effect=exc),
                self.assertRaises(SystemExit) as cm,
            ):
                cli.entry()
            self.assertEqual(cm.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
