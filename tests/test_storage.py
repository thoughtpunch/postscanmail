import ftplib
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

        # Explicit overrides and aliases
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
    def test_local_backend_check_and_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "archive"
            spec = storage.StorageSpec(engine="local", raw_path=str(root), local_cache_dir=root)
            backend = storage.build_storage(spec)
            res = backend.check()
            self.assertTrue(res["verified"])
            self.assertTrue(res["supports_symlinks"])
            self.assertEqual(backend.sync_item_dir(root, "mail/2026"), [])
            self.assertEqual(backend.info()["engine"], "local")

    def test_mount_backend_verifies_mounted_volume_and_rejects_unmounted(self):
        with tempfile.TemporaryDirectory() as tmp:
            vol = Path(tmp) / "Volumes" / "NAS"
            target = vol / "postscanmail"
            vol.mkdir(parents=True)
            spec = storage.StorageSpec(engine="mnt", raw_path=f"mnt://{target}", local_cache_dir=target)
            backend = storage.build_storage(spec)

            # Unmounted (only root '/' is a mount) -> raises RuntimeError
            with (
                mock.patch.object(Path, "is_mount", lambda p: str(p) == "/"),
                self.assertRaises(RuntimeError),
            ):
                backend.check()

            # When nothing reports is_mount() -> _find_mount_root returns None -> raises RuntimeError
            with (
                mock.patch.object(Path, "is_mount", lambda p: False),
                self.assertRaises(RuntimeError),
            ):
                backend.check()

            # Mounted on non-root volume -> succeeds
            resolved_vol = vol.resolve()
            with mock.patch.object(Path, "is_mount", lambda p: p == resolved_vol):
                res = backend.check()
            self.assertTrue(res["verified"])
            self.assertEqual(res["mount_point"], str(resolved_vol))
            self.assertFalse(res["supports_symlinks"])


class FtpWebDavS3BackendTests(unittest.TestCase):
    def test_ftp_and_ftps_backend_check_and_upload(self):
        with self.assertRaises(ValueError):
            storage.FtpStorageBackend(storage.StorageSpec("ftp", "ftp:///no-host", Path("/tmp")))

        class FakeFTP:
            def __init__(self):
                self.dirs = []
                self.uploads = []
                self.prot_called = False
                self.quit_called = False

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
                self.quit_called = True

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item_dir = root / "mail" / "2026" / "1"
            item_dir.mkdir(parents=True)
            (item_dir / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
            (item_dir / ".ocr-sha256").write_text("hidden")

            fake_tls = FakeFTP()
            spec = storage.StorageSpec(
                engine="ftp",
                raw_path="ftps://alice:pw@nas.local:2121/archive",
                local_cache_dir=root,
            )
            backend = storage.build_storage(spec)
            with mock.patch("ftplib.FTP_TLS", return_value=fake_tls):
                chk = backend.check()
                self.assertTrue(chk["verified"])
                self.assertTrue(chk["tls"])
                self.assertTrue(fake_tls.prot_called)
                uploaded = backend.sync_item_dir(item_dir, "mail/2026/1")
            self.assertEqual(uploaded, ["mail/2026/1/scan.pdf"])
            self.assertEqual(fake_tls.uploads[0][0], "STOR scan.pdf")

            # Plain ftp:// branch
            plain_ftp = FakeFTP()
            plain_spec = storage.StorageSpec("ftp", "ftp://nas.local/mail", root)
            plain_backend = storage.build_storage(plain_spec)
            with mock.patch("ftplib.FTP", return_value=plain_ftp):
                self.assertFalse(plain_backend.check()["tls"])

    def test_webdav_backend_check_upload_and_errors(self):
        with self.assertRaises(ValueError):
            storage.WebDavStorageBackend(storage.StorageSpec("webdav", "webdavs:///no-host", Path("/tmp")))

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
            item_dir = root / "mail" / "1"
            item_dir.mkdir(parents=True)
            (item_dir / "meta.json").write_text("{}")
            (item_dir / ".hidden").write_text("skip")

            spec = storage.StorageSpec(
                engine="webdav",
                raw_path="webdavs://alice:secret@cloud.example:8443/dav/mail",
                local_cache_dir=root,
            )
            backend = storage.WebDavStorageBackend(spec)
            # Exercise real _client() creation once
            with backend._client() as real_c:
                self.assertIsNotNone(real_c.auth)

            with mock.patch.object(backend, "_client", lambda: httpx.Client(transport=httpx.MockTransport(ok_handler))):
                chk = backend.check()
                self.assertTrue(chk["verified"])
                uploaded = backend.sync_item_dir(item_dir, "mail/1")
            self.assertEqual(uploaded, ["mail/1/meta.json"])
            self.assertIn(("OPTIONS", "https://cloud.example:8443/dav/mail"), seen)
            self.assertIn(("PUT", "https://cloud.example:8443/dav/mail/mail/1/meta.json"), seen)

            # Error branches: OPTIONS >= 400, MKCOL error, PUT error
            for method_fail, code in (("OPTIONS", 401), ("MKCOL", 500), ("PUT", 507)):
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

    def test_s3_backend_check_upload_and_missing_boto3(self):
        with self.assertRaises(ValueError):
            storage.S3StorageBackend(storage.StorageSpec("s3", "s3:///no-bucket", Path("/tmp")))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item_dir = root / "mail" / "1"
            item_dir.mkdir(parents=True)
            (item_dir / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
            (item_dir / ".hidden").write_text("skip")

            spec = storage.StorageSpec(
                engine="s3",
                raw_path="s3://my-mail-bucket/archive",
                local_cache_dir=root,
                endpoint_url="https://r2.example",
                region="auto",
            )
            backend = storage.S3StorageBackend(spec)
            self.assertEqual(backend.info()["endpoint_url"], "https://r2.example")

            # Missing boto3 -> clean RuntimeError
            with (
                mock.patch.dict(sys.modules, {"boto3": None}),
                self.assertRaises(RuntimeError),
            ):
                backend.check()

            # Mocked boto3 module
            uploads = []

            class FakeS3:
                def head_bucket(self, Bucket):
                    self.checked = Bucket

                def upload_file(self, filename, bucket, key):
                    uploads.append((bucket, key, Path(filename).name))

            fake_s3 = FakeS3()
            fake_boto3 = types.SimpleNamespace(client=lambda svc, **kw: fake_s3)
            with mock.patch.dict(sys.modules, {"boto3": fake_boto3}):
                chk = backend.check()
                self.assertTrue(chk["verified"])
                self.assertEqual(chk["bucket"], "my-mail-bucket")
                keys = backend.sync_item_dir(item_dir, "mail/1")
            self.assertEqual(keys, ["archive/mail/1/scan.pdf"])
            self.assertEqual(uploads, [("my-mail-bucket", "archive/mail/1/scan.pdf", "scan.pdf")])

            # Prefix-less bucket key
            spec_no_prefix = storage.StorageSpec("s3", "s3://my-mail-bucket", root)
            self.assertEqual(storage.S3StorageBackend(spec_no_prefix)._key("mail/1", "a.pdf"), "mail/1/a.pdf")


class SyncStorageIntegrationTests(unittest.TestCase):
    def test_sync_mirrors_to_remote_storage_and_verifies_mount(self):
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
                self.assertEqual(len(uploaded_dirs), 1)

                pushed = sync.push_to_storage(store, s_remote, storage=fake_backend)
                self.assertEqual(pushed, {"items": 1, "files_uploaded": 1})

            # Mount engine calls backend.check() before syncing
            s_mnt = Settings(
                api_key="k1",
                base_url="https://api.postscanmail.com/api/account-docs/v2",
                data_dir=Path(tmp) / "mnt-archive",
                storage_engine="mnt",
                storage_path=f"mnt://{Path(tmp) / 'mnt-archive'}",
            )
            with (
                mock.patch.object(storage.MountStorageBackend, "check", side_effect=RuntimeError("not mounted")),
                self.assertRaises(RuntimeError),
            ):
                st2 = Store(s_mnt.db_path)
                self.addCleanup(st2.close)
                sync.sync(client, st2, s_mnt, workers=1)


if __name__ == "__main__":
    unittest.main()
