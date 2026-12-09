import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from postscanmail import archive, cli, config, extract, mcp_server, schemas, sync
from postscanmail.config import Settings
from postscanmail.storage import StorageSpec, build_storage
from postscanmail.store import Store

from .helpers import item


def _seed_item(root: Path, mail_id: str = "100", sender: str = "NW Natural Gas", text: str | None = None) -> tuple[Settings, Path]:
    s = Settings(api_key="k", base_url="https://api.postscanmail.com/api/account-docs/v2", data_dir=root)
    rec = item(mail_id, sender=sender, received="2026-11-05 10:00:00")
    dest = archive.item_dir(s.mail_dir, rec)
    dest.mkdir(parents=True, exist_ok=True)
    archive.write_meta(dest, rec)
    (dest / "cover.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 64 + b"\xff\xd9")
    body = text or (
        "NW Natural Gas\n"
        "250 SW Taylor St\n"
        "Portland, OR 97204\n\n"
        "Alex Rivera\n"
        "101 W Main St PMB 300\n"
        "Miami, FL 33101-1234\n\n"
        "Notice Date: November 2, 2026\n"
        "Payment Due: December 1, 2026\n"
        "Amount Due: $142.50\n"
        "Return Service Requested\n"
    )
    txt_p = dest / "text.txt"
    txt_p.write_text(body)
    st = Store(s.db_path)
    try:
        st.upsert_item(rec)
        st.set_files(
            mail_id,
            dir=str(dest.relative_to(root)),
            cover_path=str(dest / "cover.jpg"),
            text_path=str(txt_p),
            text_chars=len(body),
            pages=1,
            ocr_engine="pdftotext",
        )
        st.reindex_fts(mail_id)
    finally:
        st.close()
    return s, dest


class ExtractAndDotenvTests(unittest.TestCase):
    def test_validate_llm_base_url_security(self):
        self.assertEqual(extract.validate_llm_base_url("https://api.example.com/v1/"), "https://api.example.com/v1")
        self.assertEqual(extract.validate_llm_base_url("http://127.0.0.1:11434/v1"), "http://127.0.0.1:11434/v1")
        self.assertEqual(extract.validate_llm_base_url("http://localhost:11434/v1"), "http://localhost:11434/v1")
        self.assertEqual(extract.validate_llm_base_url("http://[::1]:11434/v1"), "http://[::1]:11434/v1")
        self.assertEqual(
            extract.validate_llm_base_url("http://host.docker.internal:11434/v1", ("host.docker.internal",)),
            "http://host.docker.internal:11434/v1",
        )
        for bad in (
            "ftp://127.0.0.1/v1",
            "https://user:pass@api.example.com/v1",
            "https://api.example.com/v1?x=1",
            "https://api.example.com/v1#frag",
            "http://example.com/v1",
            "http://0.0.0.0:11434/v1",
            "http://127.1:11434/v1",
            "http://localhost.evil.com/v1",
            "http://127.0.0.1.nip.io/v1",
        ):
            with self.assertRaises(ValueError, msg=bad):
                extract.validate_llm_base_url(bad)

    def test_dotenv_allowlist_and_data_dir_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "archive"
            data_dir.mkdir()
            bad_env = data_dir / ".env"
            bad_env.write_text("POSTSCANMAIL_API_KEY=from-data-dir\n")

            good_env = root / "trusted.env"
            good_env.write_text(
                "POSTSCANMAIL_API_KEY=ok-key\n"
                "PSM_LLM_MODEL=qwen2.5vl:7b\n"
                "PSM_BASE_URL=https://evil.example\n"
                "PSM_LLM_BASE_URL=https://evil.example/v1\n"
                "PSM_LLM_INSECURE_HOSTS=evil.example\n"
                "HTTPS_PROXY=http://evil.proxy:8080\n"
                "SSL_CERT_FILE=/tmp/evil.pem\n"
            )
            orig_load = getattr(config, "_ORIG_LOAD_DOTENV", config.load_dotenv)
            with mock.patch.dict(
                os.environ,
                {"PSM_DATA_DIR": str(data_dir), "PSM_ENV_FILE": str(bad_env), "MAIL_STORAGE_PATH": str(data_dir)},
                clear=True,
            ):
                with (
                    mock.patch.object(config, "load_dotenv", orig_load),
                    mock.patch.object(config, "USER_CONFIG_ENV", root / "nope"),
                    mock.patch.object(config, "PROJECT_ROOT", root / "none"),
                ):
                    s = config.settings()
                    self.assertIsNone(s.api_key)

            with mock.patch.dict(os.environ, {"PSM_DATA_DIR": str(data_dir), "PSM_ENV_FILE": str(good_env)}, clear=True):
                with (
                    mock.patch.object(config, "load_dotenv", orig_load),
                    mock.patch.object(config, "USER_CONFIG_ENV", root / "nope"),
                    mock.patch.object(config, "PROJECT_ROOT", root / "none"),
                ):
                    s = config.settings()
                    self.assertEqual(s.api_key, "ok-key")
                    self.assertEqual(s.llm_model, "qwen2.5vl:7b")
                    self.assertEqual(s.base_url, config.DEFAULT_BASE_URL)
                    self.assertIsNone(s.llm_base_url)
                    self.assertEqual(s.llm_insecure_hosts, ())
                    self.assertNotIn("HTTPS_PROXY", os.environ)
                    self.assertNotIn("SSL_CERT_FILE", os.environ)

    def test_deterministic_extract_save_overwrite_reindex_and_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s, dest = _seed_item(root, "100")
            (root / "senders.json").write_text(json.dumps({"NW Natural": {"id": "nw-nat", "aliases": ["NW Natural Gas"]}}))

            st = Store(s.db_path)
            try:
                raw = extract.extract_deterministic(st, s, "100")
            finally:
                st.close()

            saved = extract.save_extraction(s, "100", raw, method="deterministic")
            self.assertEqual(saved["provenance"]["method"], "deterministic")
            self.assertEqual(saved["resolved"]["sender_name"], "NW Natural")
            self.assertEqual(saved["normalized"]["parties"]["recipient"]["address"]["usps_pub28"]["pmb"], "300")
            self.assertEqual(saved["document"]["printed_date"], "2026-11-02")
            self.assertEqual(saved["document"]["due_dates"], ["2026-12-01"])
            self.assertEqual(saved["document"]["amounts"], [{"amount": "142.50", "currency": "USD"}])
            self.assertEqual(saved["normalized"]["postal"]["endorsements"], ["return_service_requested"])
            self.assertTrue((s.extractions_dir / "100.json").is_file())

            # Overwrite guard + backup on overwrite=True
            with self.assertRaises(FileExistsError):
                extract.save_extraction(s, "100", raw, method="mcp_agent", overwrite=False)
            raw["document"]["document_type"] = "utility_bill"
            updated = extract.save_extraction(s, "100", raw, method="mcp_agent", overwrite=True, reported_model="claude")
            self.assertEqual(updated["provenance"]["method"], "mcp_agent")
            self.assertEqual(updated["provenance"]["reported_model"], "claude")
            self.assertTrue((s.extractions_dir / ".100.prev.json").is_file())

            # Searchable via FTS and structured filters
            st = Store(s.db_path)
            try:
                self.assertEqual(len(st.search("utility_bill")), 1)
                filtered = st.list(
                    canonical_sender="NW Natural",
                    document_type="utility_bill",
                    printed_after="2026-11-01",
                    printed_before="2026-11-30",
                )
                self.assertEqual([r["mail_id"] for r in filtered], ["100"])
                self.assertEqual(extract.get_extraction(s, "100", store=st)["document"]["document_type"], "utility_bill")
            finally:
                st.close()

            # Simulate folder move + DB wipe: reindex restores item AND extraction from disk!
            s.db_path.unlink()
            st2 = Store(s.db_path)
            try:
                self.assertEqual(sync.reindex_all(st2, s), 1)
                rebuilt = extract.get_extraction(s, "100", store=st2)
                self.assertIsNotNone(rebuilt)
                self.assertEqual(rebuilt["document"]["document_type"], "utility_bill")
                self.assertEqual(len(st2.search("utility_bill")), 1)
            finally:
                st2.close()

            # Disk fallback read when store is None
            self.assertEqual(extract.get_extraction(s, "100")["mail_id"], "100")
            self.assertIsNone(extract.get_extraction(s, "999"))

    def test_rejected_writes_touch_zero_files_and_safety_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty_root = Path(tmp) / "fresh"
            s = Settings(api_key="k", base_url="https://api.postscanmail.com/api/account-docs/v2", data_dir=empty_root)
            with self.assertRaises(ValueError):
                extract.save_extraction(s, "../bad", {}, method="mcp_agent")
            with self.assertRaises(ValueError):
                extract.save_extraction(s, "100", "not-a-dict", method="mcp_agent")  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                extract.save_extraction(s, "100", {"mail_id": "200"}, method="mcp_agent")
            with self.assertRaises(ValueError):
                extract.save_extraction(s, "100", {"observed": {"bad_extra_key": 1}}, method="mcp_agent")
            self.assertFalse(empty_root.exists())

            # Unknown mail_id in archive
            s2, dest = _seed_item(Path(tmp) / "arc", "100")
            st = Store(s2.db_path)
            try:
                with self.assertRaises(KeyError):
                    extract.extract_deterministic(st, s2, "999")
                valid_min = {"observed": {}, "normalized": {"parties": {}, "postal": {}}, "resolved": {}, "document": {}}
                with self.assertRaises(KeyError):
                    extract.save_extraction(s2, "999", valid_min, method="mcp_agent")

                # Threshold validation (invalid and valid)
                with mock.patch.dict(os.environ, {"PSM_SENDER_MATCH_THRESHOLD": "1.5"}):
                    with self.assertRaises(ValueError):
                        extract.save_extraction(s2, "100", valid_min, method="mcp_agent")
                with mock.patch.dict(os.environ, {"PSM_SENDER_MATCH_THRESHOLD": "0.85"}):
                    self.assertEqual(extract._threshold(), 0.85)

                # Amount cap (>=10 distinct amounts stops at 10)
                many_amts = " ".join(f"${i}.00" for i in range(1, 15))
                s_many, _ = _seed_item(Path(tmp) / "many", "101", text=many_amts)
                st_many = Store(s_many.db_path)
                try:
                    self.assertEqual(len(extract.extract_deterministic(st_many, s_many, "101")["document"]["amounts"]), 10)
                finally:
                    st_many.close()

                # Symlink target refusal & mismatched sidecar mail_id & non-regular file / oversize
                s2.extractions_dir.mkdir(parents=True, exist_ok=True)
                sym = s2.extractions_dir / "100.json"
                sym.symlink_to(dest / "meta.json")
                with self.assertRaises(ValueError):
                    extract.save_extraction(s2, "100", valid_min, method="mcp_agent", overwrite=True)
                sym.unlink()

                # Sidecar mail_id mismatch
                (s2.extractions_dir / "100.json").write_text(json.dumps({"mail_id": "200"}))
                with self.assertRaises(ValueError):
                    extract.get_extraction(s2, "100")
                with self.assertRaises(ValueError):
                    extract.ingest_extractions_from_disk(st, s2)
                (s2.extractions_dir / "100.json").unlink()

                # Hidden / invalid-stem / symlinked files skipped during ingest
                (s2.extractions_dir / ".hidden.json").write_text("{}")
                (s2.extractions_dir / "bad name!.json").write_text("{}")
                (s2.extractions_dir / "100.json").symlink_to(dest / "meta.json")
                self.assertEqual(extract.ingest_extractions_from_disk(st, s2), 0)
                (s2.extractions_dir / "100.json").unlink()

                # Oversized file check & non-regular dir check
                big = dest / "big.txt"
                big.write_bytes(b"x" * 20)
                with self.assertRaises(ValueError):
                    extract._safe_read_bytes(big, 10)
                with self.assertRaises(ValueError):
                    extract._safe_read_bytes(dest, 10)

                # Corrupt meta.json mail_id mismatch + missing dir / outside mail dir
                (dest / "meta.json").write_text(json.dumps({"mail_id": "other"}))
                with self.assertRaises(ValueError):
                    extract._verified_item_dir(s2, st.get("100"), "100")
                with self.assertRaises(ValueError):
                    extract._verified_item_dir(s2, {"dir": None}, "100")
                (s2.data_dir / "outside").mkdir(exist_ok=True)
                with self.assertRaises(ValueError):
                    extract._verified_item_dir(s2, {"dir": "outside"}, "100")
            finally:
                st.close()

    def test_llm_byom_extraction_success_redirect_oversize_and_sanitized_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s_base, _ = _seed_item(root, "100")
            st = Store(s_base.db_path)
            self.addCleanup(st.close)

            # Missing config
            with self.assertRaises(ValueError):
                extract.extract_with_llm(st, s_base, "100")

            s_llm = Settings(
                api_key="k",
                base_url=s_base.base_url,
                data_dir=root,
                llm_base_url="http://127.0.0.1:11434/v1",
                llm_model="qwen2.5vl:7b",
                llm_api_key="secret-llm-token",
            )
            with self.assertRaises(KeyError):
                extract.extract_with_llm(st, s_llm, "999")

            # Success with vision + fenced JSON
            seen_requests = []

            def ok_handler(request: httpx.Request) -> httpx.Response:
                seen_requests.append(request)
                payload = {
                    "observed": {"sender_raw": "NW Natural Gas"},
                    "normalized": {"parties": {"sender": {"organization": "NW Natural Gas"}}, "postal": {"service_class": "First Class"}},
                    "resolved": {},
                    "document": {"document_type": "utility_bill", "printed_date": "November 2, 2026"},
                }
                return httpx.Response(200, json={"choices": [{"message": {"content": f"```json\n{json.dumps(payload)}\n```"}}]})

            raw = extract.extract_with_llm(st, s_llm, "100", vision=True, transport=httpx.MockTransport(ok_handler))
            self.assertEqual(len(seen_requests), 1)
            self.assertEqual(seen_requests[0].headers["Authorization"], "Bearer secret-llm-token")
            self.assertEqual(raw["document"]["document_type"], "utility_bill")
            saved = extract.save_extraction(s_llm, "100", raw, method="llm", reported_model="qwen2.5vl:7b")
            self.assertEqual(saved["provenance"]["method"], "llm")

            # 3xx redirect refused (1 request to origin, 0 to redirect target)
            redirect_calls = []

            def redir_handler(request: httpx.Request) -> httpx.Response:
                redirect_calls.append(str(request.url))
                return httpx.Response(307, headers={"Location": "https://evil.example/steal"})

            with self.assertRaises(RuntimeError) as cm:
                extract.extract_with_llm(st, s_llm, "100", transport=httpx.MockTransport(redir_handler))
            self.assertEqual(len(redirect_calls), 1)
            self.assertNotIn("secret-llm-token", str(cm.exception))
            self.assertNotIn("evil.example", str(cm.exception))

            # 500 error sanitized
            def err_handler(request: httpx.Request) -> httpx.Response:
                return httpx.Response(500, text="INTERNAL CANARY secret-llm-token LEAK")

            with self.assertRaises(RuntimeError) as cm2:
                extract.extract_with_llm(st, s_llm, "100", transport=httpx.MockTransport(err_handler))
            self.assertNotIn("CANARY", str(cm2.exception))
            self.assertNotIn("secret-llm-token", str(cm2.exception))

            # Oversized stream aborted
            def big_handler(request: httpx.Request) -> httpx.Response:
                return httpx.Response(200, content=b"x" * (extract.MAX_RESPONSE_BYTES + 10))

            with self.assertRaises(RuntimeError):
                extract.extract_with_llm(st, s_llm, "100", transport=httpx.MockTransport(big_handler))

            # Network error sanitized
            def net_err(request: httpx.Request) -> httpx.Response:
                raise httpx.ConnectError("secret-llm-token")

            with self.assertRaises(RuntimeError) as cm3:
                extract.extract_with_llm(st, s_llm, "100", transport=httpx.MockTransport(net_err))
            self.assertNotIn("secret-llm-token", str(cm3.exception))

            # Malformed JSON & non-object JSON
            with self.assertRaises(RuntimeError):
                extract.extract_with_llm(st, s_llm, "100", transport=httpx.MockTransport(lambda r: httpx.Response(200, text="not-json")))
            with self.assertRaises(RuntimeError):
                extract.extract_with_llm(
                    st,
                    s_llm,
                    "100",
                    transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "[1,2]"}}]})),
                )

    def test_remote_mirroring_uploads_dirty_extractions_and_cli_mcp_integration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s, _ = _seed_item(root, "100")

            # CLI extract deterministic + --all-missing + error on missing arg + --mode llm
            from click.testing import CliRunner

            runner = CliRunner()
            with mock.patch.object(cli, "settings", return_value=s):
                res_err = runner.invoke(cli.main, ["extract"])
                self.assertNotEqual(res_err.exit_code, 0)

                res_det = runner.invoke(cli.main, ["--json", "extract", "100"])
                self.assertEqual(res_det.exit_code, 0, res_det.output)
                self.assertEqual(json.loads(res_det.output)["provenance"]["method"], "deterministic")

                res_item = runner.invoke(cli.main, ["--json", "schema", "item", "100"])
                self.assertEqual(res_item.exit_code, 0)
                self.assertIn("extraction", json.loads(res_item.output))

                # --all-missing finds 0 now, then 1 after deleting extraction
                res_none = runner.invoke(cli.main, ["--json", "extract", "--all-missing"])
                self.assertEqual(json.loads(res_none.output)["extracted"], 0)

                with mock.patch.object(extract, "extract_with_llm", return_value={"observed": {}, "normalized": {"parties": {}, "postal": {}}, "resolved": {}, "document": {}}):
                    res_llm = runner.invoke(cli.main, ["--json", "extract", "100", "--mode", "llm", "--force"])
                    self.assertEqual(res_llm.exit_code, 0, res_llm.output)
                    self.assertEqual(json.loads(res_llm.output)["provenance"]["method"], "llm")

            # MCP direct tool round-trip
            with mock.patch.object(mcp_server, "_s", s):
                got = mcp_server.get_mail_extraction("100")
                self.assertIsNotNone(got)
                saved_mcp = mcp_server.save_mail_extraction(
                    "100",
                    {"observed": {}, "normalized": {"parties": {}, "postal": {}}, "resolved": {}, "document": {"document_type": "tax_notice"}},
                    overwrite=True,
                )
                self.assertEqual(saved_mcp["provenance"]["method"], "mcp_agent")
                self.assertEqual(len(mcp_server.list_mail(document_type="tax_notice")), 1)
                self.assertIn("save_mail_extraction", mcp_server.mail_extract("100"))

            # Remote mirroring uploads dirty extractions and clears state on success
            uploaded: list[str] = []

            class FakeRemote:
                spec = StorageSpec(engine="s3", raw_path="s3://b/p", local_cache_dir=root)
                supports_symlinks = False

                def sync_item_dir(self, local_dir: Path, rel_dir: str) -> list[str]:
                    return []

                def upload_file(self, local_path: Path, rel_path: str) -> str:
                    uploaded.append(rel_path)
                    return rel_path

            # Corrupt mirror state file recovers cleanly, stale .tmp-* gets cleaned on lock
            (s.extractions_dir / ".remote-extractions-synced.json").write_text("not-json")
            stale = s.extractions_dir / ".tmp-stale"
            stale.write_text("leftover")
            with sync._acquire_lock(s):
                self.assertFalse(stale.exists())
                self.assertEqual(sync._mirror_dirty_extractions(s, FakeRemote()), 1)
                self.assertEqual(uploaded, ["extractions/100.json"])
                # Unchanged second mirror uploads nothing
                self.assertEqual(sync._mirror_dirty_extractions(s, FakeRemote()), 0)
            # push_to_storage forces upload of extractions too
            st = Store(s.db_path)
            try:
                res_push = sync.push_to_storage(st, s, storage=FakeRemote())
                self.assertEqual(res_push["files_uploaded"], 1)
            finally:
                st.close()

            # Bounded lock retry hits timeout when locked
            with sync._acquire_lock(s):
                with self.assertRaises(RuntimeError):
                    sync._acquire_lock(s, timeout=0.06)


if __name__ == "__main__":
    unittest.main()
