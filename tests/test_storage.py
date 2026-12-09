import ftplib
import ssl
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import httpx

from postscanmail import archive, storage, sync
from postscanmail.config import Settings
from postscanmail.store import Store

from .helpers import FakeApi, item


class StorageDetectionAndRedactionTests(unittest.TestCase):
    def test_detect_engine_from_uri_and_explicit_aliases(self):
        self.assertEqual(storage.detect_engine("/tmp/mail"), "local")
        self.assertEqual(storage.detect_engine("file:///tmp/mail"), "local")
        self.assertEqual(storage.detect_engine("mnt:///Volumes/NAS/mail"), "mnt")
        self.assertEqual(storage.detect_engine("mount:///mnt/mail"), "mnt")
        self.assertEqual(storage.detect_engine("ftp://nas.local/mail"), "ftp")
        self.assertEqual(storage.detect_engine("ftps://nas.local/mail"), "ftp")
        self.assertEqual(storage.detect_engine("webdav://cloud.example/dav"), "webdav")
        self.assertEqual(storage.detect_engine("webdavs://cloud.example/dav"), "webdav")
        self.assertEqual(storage.detect_engine("s3://bucket/prefix"), "s3")

        self.assertEqual(storage.detect_engine("/mnt/mail", "mnt"), "mnt")
        self.assertEqual(storage.detect_engine("/mnt/mail", "mount"), "mnt")
        self.assertEqual(storage.detect_engine("/tmp/mail", "files"), "local")
        self.assertEqual(storage.detect_engine("ftp://nas.local", "ftps"), "ftp")
        self.assertEqual(storage.detect_engine("webdav://nas.local", "webdavs"), "webdav")
        with self.assertRaises(ValueError):
            storage.detect_engine("/tmp/mail", "gcs")

    def test_redact_storage_uri_and_local_path_parsing(self):
        self.assertEqual(storage.redact_storage_uri("/plain/path"), "/plain/path")
        self.assertEqual(storage.redact_storage_uri("ftps://user:secret@nas.local:2121/mail?k=1"), "ftps://nas.local:2121/mail")
        self.assertEqual(storage.redact_storage_uri("ftp://user:pass@[::1]:21/mail"), "ftp://[::1]:21/mail")
        self.assertEqual(storage._local_path_from_uri("file:///tmp/archive"), Path("/tmp/archive"))
        self.assertEqual(storage._local_path_from_uri("mnt://Volumes/NAS/mail"), Path("/Volumes/NAS/mail"))
        self.assertEqual(storage._local_path_from_uri("/tmp/plain"), Path("/tmp/plain"))


class LocalAndMountBackendTests(unittest.TestCase):
    def test_local_backend_check_is_read_only_and_does_not_mkdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "new-archive"
            spec = storage.StorageSpec(engine="local", raw_path=str(root), local_cache_dir=root)
            backend = storage.build_storage(spec)
            res = backend.check()
            self.assertTrue(res["verified"])
            self.assertFalse(root.exists())
            self.assertTrue(res["supports_symlinks"])
            self.assertEqual(backend.sync_item_dir(root, "mail/2026"), [])
            self.assertEqual(backend.upload_file(root / "x.json", "extractions/1.json"), "extractions/1.json")
            self.assertEqual(backend.info()["engine"], "local")

    def test_mount_backend_verifies_mounted_volume_sentinel_and_writability(self):
        with tempfile.TemporaryDirectory() as tmp:
            vol = Path(tmp) / "Volumes" / "NAS"
            target = vol / "postscanmail"
            vol.mkdir(parents=True)
            spec = storage.StorageSpec(engine="mnt", raw_path=f"mnt://{target}", local_cache_dir=target)
            backend = storage.build_storage(spec)

            # Unmounted root or missing mountpoint fails without mkdir
            with (
                mock.patch.object(Path, "is_mount", lambda p: str(p) == "/"),
                self.assertRaises(RuntimeError),
            ):
                backend.check()
            self.assertFalse(target.exists())

            with (
                mock.patch.object(Path, "is_mount", lambda p: False),
                self.assertRaises(RuntimeError),
            ):
                backend.check()

            resolved_vol = vol.resolve()
            with mock.patch.object(Path, "is_mount", lambda p: p == resolved_vol):
                # Mounted but missing .psm-volume-id sentinel fails without mkdir
                with self.assertRaises(RuntimeError) as cm:
                    backend.check()
                self.assertIn("init-mount", str(cm.exception))
                self.assertFalse(target.exists())

                # init_mount writes sentinel and is idempotent
                init_res = backend.init_mount()
                self.assertTrue(init_res["verified"])
                self.assertEqual(init_res["mount_point"], str(resolved_vol))
                self.assertFalse(init_res["supports_symlinks"])
                vol_id = init_res["volume_id"]
                self.assertTrue(vol_id)
                self.assertEqual(backend.init_mount()["volume_id"], vol_id)

                # Empty sentinel fails
                sentinel = target / storage.MOUNT_SENTINEL
                sentinel.write_text("   \n")
                with self.assertRaises(RuntimeError):
                    backend.check()

                # Symlinked sentinel fails in both init_mount and check
                sentinel.unlink()
                decoy = Path(tmp) / "decoy"
                decoy.write_text("fake-id\n")
                sentinel.symlink_to(decoy)
                with self.assertRaises(RuntimeError):
                    backend.init_mount()
                with self.assertRaises(RuntimeError):
                    backend.check()
                sentinel.unlink()
                sentinel.write_text(f"{vol_id}\n")

                # Unwritable mount destination raises RuntimeError
                with (
                    mock.patch("os.access", return_value=False),
                    self.assertRaises(RuntimeError),
                ):
                    backend.check()

                # Settings.ensure_storage_ready raises if check returns verified=False
                s_mnt = Settings(
                    api_key="k1",
                    base_url="https://api.postscanmail.com/api/account-docs/v2",
                    data_dir=target,
                    storage_engine="mnt",
                    storage_path=f"mnt://{target}",
                )
                with (
                    mock.patch.object(storage.MountStorageBackend, "check", return_value={"verified": False}),
                    self.assertRaises(RuntimeError),
                ):
                    s_mnt.ensure_storage_ready()


class FtpWebDavS3BackendTests(unittest.TestCase):
    def test_ftp_and_ftps_verify_tls_unquote_skip_symlinks_and_close_safely(self):
        with self.assertRaises(ValueError):
            storage.FtpStorageBackend(storage.StorageSpec("ftp", "ftp:///no-host", Path("/tmp")))

        class FakeFTP:
            def __init__(self, fail_quit: bool = False):
                self.dirs: list[str] = []
                self.uploads: list[tuple[str, bytes]] = []
                self.prot_called = False
                self.closed = False
                self.fail_quit = fail_quit

            def connect(self, host, port, timeout=30):
                self.addr = (host, port)

            def login(self, user, passwd):
                self.auth = (user, passwd)

            def prot_p(self):
                self.prot_called = True

            def mkd(self, d):
                if d in self.dirs:
                    raise ftplib.error_perm("550 exists")
                self.dirs.append(d)

            def cwd(self, d):
                self.cwd_dir = d

            def storbinary(self, cmd, fh):
                self.uploads.append((cmd, fh.read()))

            def quit(self):
                if self.fail_quit:
                    raise OSError("broken pipe")

            def close(self):
                self.closed = True

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item_dir = root / "mail" / "2026" / "1"
            item_dir.mkdir(parents=True)
            (item_dir / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
            (item_dir / ".ocr-sha256").write_text("hidden")
            secret = root / "secret.txt"
            secret.write_text("do-not-upload")
            (item_dir / "leak.txt").symlink_to(secret)

            fake_tls = FakeFTP(fail_quit=True)
            spec = storage.StorageSpec(
                engine="ftp",
                raw_path="ftps://alice:pw@nas.local:2121/My%20Archive",
                local_cache_dir=root,
            )
            backend = storage.FtpStorageBackend(spec)
            self.assertEqual(backend.base_dir, "/My Archive")

            captured_ctx = {}

            def make_tls(*, context):
                captured_ctx["ctx"] = context
                return fake_tls

            with mock.patch("ftplib.FTP_TLS", side_effect=make_tls):
                chk = backend.check()
                self.assertTrue(chk["verified"])
                self.assertTrue(chk["tls"])
                self.assertTrue(fake_tls.prot_called)
                self.assertTrue(fake_tls.closed)
                ctx = captured_ctx["ctx"]
                self.assertIsInstance(ctx, ssl.SSLContext)
                self.assertTrue(ctx.check_hostname)
                self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

                # First upload creates dirs; second hits error_perm on existing dir
                uploaded = backend.sync_item_dir(item_dir, "mail/2026/1")
                backend.sync_item_dir(item_dir, "mail/2026/1")
                single = backend.upload_file(item_dir / "scan.pdf", "extractions/1.json")
            # Symlink leak.txt and hidden .ocr-sha256 must NOT be uploaded
            self.assertEqual(uploaded, ["mail/2026/1/scan.pdf"])
            self.assertEqual(single, "extractions/1.json")

            plain_ftp = FakeFTP()
            plain_spec = storage.StorageSpec("ftp", "ftp://nas.local/mail", root)
            plain_backend = storage.build_storage(plain_spec)
            with mock.patch("ftplib.FTP", return_value=plain_ftp):
                self.assertFalse(plain_backend.check()["tls"])

    def test_webdav_preserves_https_encodes_segments_rejects_redirects_and_skips_symlinks(self):
        with self.assertRaises(ValueError):
            storage.WebDavStorageBackend(storage.StorageSpec("webdav", "webdavs:///no-host", Path("/tmp")))

        # Explicit MAIL_STORAGE_ENGINE=webdav with https:// must stay https://
        https_backend = storage.WebDavStorageBackend(
            storage.StorageSpec("webdav", "https://cloud.example/dav/mail", Path("/tmp"))
        )
        self.assertTrue(https_backend.base_url.startswith("https://"))

        seen: list[tuple[str, str]] = []

        def ok_handler(req: httpx.Request) -> httpx.Response:
            seen.append((req.method, str(req.url)))
            if req.method == "OPTIONS":
                return httpx.Response(200)
            if req.method == "MKCOL":
                return httpx.Response(201)
            if req.method == "PUT":
                return httpx.Response(201)
            return httpx.Response(404)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item_dir = root / "mail" / "1 ACME #42"
            item_dir.mkdir(parents=True)
            (item_dir / "meta.json").write_text("{}")
            (item_dir / ".hidden").write_text("skip")
            outside = root / "outside.txt"
            outside.write_text("no")
            (item_dir / "link.txt").symlink_to(outside)

            spec = storage.StorageSpec(
                engine="webdav",
                raw_path="webdavs://alice:secret@cloud.example:8443/dav/mail",
                local_cache_dir=root,
            )
            backend = storage.WebDavStorageBackend(spec)
            with backend._client() as real_c:
                self.assertIsNotNone(real_c.auth)

            with mock.patch.object(backend, "_client", lambda: httpx.Client(transport=httpx.MockTransport(ok_handler))):
                chk = backend.check()
                self.assertTrue(chk["verified"])
                uploaded = backend.sync_item_dir(item_dir, "mail/1 ACME #42")
                single = backend.upload_file(item_dir / "meta.json", "extractions/1.json")
            self.assertEqual(uploaded, ["mail/1 ACME #42/meta.json"])
            self.assertEqual(single, "extractions/1.json")
            self.assertIn(("PUT", "https://cloud.example:8443/dav/mail/mail/1%20ACME%20%2342/meta.json"), seen)

            # Error & redirect branches: OPTIONS 307/401, MKCOL 500, PUT 307/507 (including upload_file)
            for method_fail, code in (("OPTIONS", 307), ("OPTIONS", 401), ("MKCOL", 500), ("PUT", 307), ("PUT", 507)):
                def err_handler(req: httpx.Request, m=method_fail, c=code) -> httpx.Response:
                    return httpx.Response(c if req.method == m else 201)

                with (
                    mock.patch.object(backend, "_client", lambda h=err_handler: httpx.Client(transport=httpx.MockTransport(h))),
                    self.assertRaises(RuntimeError),
                ):
                    if method_fail == "OPTIONS":
                        backend.check()
                    else:
                        backend.sync_item_dir(item_dir, "mail/1")
            with (
                mock.patch.object(
                    backend,
                    "_client",
                    lambda: httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(500 if req.method == "PUT" else 201))),
                ),
                self.assertRaises(RuntimeError),
            ):
                backend.upload_file(item_dir / "meta.json", "extractions/1.json")

    def test_s3_backend_passes_credentials_caches_session_client_and_skips_symlinks(self):
        with self.assertRaises(ValueError):
            storage.S3StorageBackend(storage.StorageSpec("s3", "s3:///no-bucket", Path("/tmp")))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item_dir = root / "mail" / "1"
            item_dir.mkdir(parents=True)
            (item_dir / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
            (item_dir / ".hidden").write_text("skip")
            outside = root / "outside.txt"
            outside.write_text("no")
            (item_dir / "link.txt").symlink_to(outside)

            spec = storage.StorageSpec(
                engine="s3",
                raw_path="s3://my-mail-bucket/archive",
                local_cache_dir=root,
                endpoint_url="https://r2.example",
                username="AKIAEXAMPLE",
                password="secret-key",
                region="auto",
            )
            backend = storage.S3StorageBackend(spec)
            self.assertEqual(backend.info()["endpoint_url"], "https://r2.example")

            with (
                mock.patch.dict(sys.modules, {"boto3": None}),
                self.assertRaises(RuntimeError),
            ):
                backend.check()

            uploads = []
            session_calls = []

            class FakeS3:
                def head_bucket(self, Bucket):
                    self.checked = Bucket

                def upload_file(self, filename, bucket, key):
                    uploads.append((bucket, key, Path(filename).name))

            fake_s3 = FakeS3()

            class FakeSession:
                def __init__(self, **kw):
                    session_calls.append(kw)

                def client(self, svc, **kw):
                    self.client_kw = kw
                    return fake_s3

            fake_boto3 = types.SimpleNamespace(session=types.SimpleNamespace(Session=FakeSession))
            with mock.patch.dict(sys.modules, {"boto3": fake_boto3}):
                chk = backend.check()
                self.assertTrue(chk["verified"])
                self.assertEqual(chk["bucket"], "my-mail-bucket")
                keys = backend.sync_item_dir(item_dir, "mail/1")
                single_key = backend.upload_file(item_dir / "scan.pdf", "extractions/1.json")
            self.assertEqual(len(session_calls), 1)
            self.assertEqual(session_calls[0]["aws_access_key_id"], "AKIAEXAMPLE")
            self.assertEqual(session_calls[0]["aws_secret_access_key"], "secret-key")
            self.assertEqual(session_calls[0]["region_name"], "auto")
            self.assertEqual(keys, ["archive/mail/1/scan.pdf"])
            self.assertEqual(single_key, "archive/extractions/1.json")
            self.assertEqual(
                uploads,
                [
                    ("my-mail-bucket", "archive/mail/1/scan.pdf", "scan.pdf"),
                    ("my-mail-bucket", "archive/extractions/1.json", "scan.pdf"),
                ],
            )

            spec_no_prefix = storage.StorageSpec("s3", "s3://my-mail-bucket", root)
            self.assertEqual(storage.S3StorageBackend(spec_no_prefix)._key("mail/1", "a.pdf"), "mail/1/a.pdf")


class SyncStorageIntegrationTests(unittest.TestCase):
    def test_sync_remote_skips_redundant_reupload_checks_mount_before_mkdir_and_blocks_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            s_remote = Settings(
                api_key="k1",
                base_url="https://api.postscanmail.com/api/account-docs/v2",
                data_dir=cache,
                storage_engine="webdav",
                storage_path="webdavs://cloud.example/dav/mail",
            )
            api = FakeApi(items=[item("1", sender="Acme Bank")], per_page=2)
            client = api.client()

            def fake_dl(url, dest):
                Path(dest).write_bytes(b"%PDF-1.4\n%%EOF" if str(dest).endswith(".pdf") else b"\xff\xd8\xff\xd9")
                return 14

            client.download = fake_dl  # type: ignore[method-assign]
            uploaded_dirs: list[str] = []

            class FakeRemote(storage.StorageBackend):
                supports_symlinks = False

                def check(self):
                    return self.spec.to_dict(verified=True, supports_symlinks=False)

                def sync_item_dir(self, local_dir, rel_dir):
                    uploaded_dirs.append(rel_dir)
                    return [f"{rel_dir}/scan.pdf"]

            fake_backend = FakeRemote(s_remote.storage_spec)
            with (
                mock.patch.object(Settings, "storage_backend", return_value=fake_backend),
                mock.patch.object(archive, "extract_text", lambda pdf, **kw: ("hello", "fake")),
                mock.patch.object(archive, "pdf_pages", lambda pdf: 1),
            ):
                store = Store(s_remote.db_path)
                self.addCleanup(store.close)
                rep = sync.sync(client, store, s_remote, workers=1)
                self.assertEqual(rep.uploaded, 1)

                # Unchanged second sync must NOT re-upload
                rep2 = sync.sync(client, store, s_remote, workers=1)
                self.assertEqual(rep2.uploaded, 0)

                pushed = sync.push_to_storage(store, s_remote, storage=fake_backend)
                self.assertEqual(pushed, {"items": 1, "files_uploaded": 1})

                # Path traversal in DB dir column must be rejected by push_to_storage
                store.set_files("1", dir="../outside")
                with self.assertRaises(ValueError):
                    sync.push_to_storage(store, s_remote, storage=fake_backend)

            # Mount check runs BEFORE creating data_dir or .sync.lock
            unmounted_target = Path(tmp) / "Volumes" / "Detached" / "archive"
            s_mnt = Settings(
                api_key="k1",
                base_url="https://api.postscanmail.com/api/account-docs/v2",
                data_dir=unmounted_target,
                storage_engine="mnt",
                storage_path=f"mnt://{unmounted_target}",
            )
            with (
                mock.patch.object(storage.MountStorageBackend, "check", side_effect=RuntimeError("not mounted")),
                self.assertRaises(RuntimeError),
            ):
                sync.sync(client, None, s_mnt, workers=1)
            self.assertFalse(unmounted_target.exists())


if __name__ == "__main__":
    unittest.main()
