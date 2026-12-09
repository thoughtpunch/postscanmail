import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from postscanmail import config

_REAL_LOAD_DOTENV = getattr(config, "_ORIG_LOAD_DOTENV", config.load_dotenv)


class ConfigTests(unittest.TestCase):
    def test_load_dotenv_ignores_untrusted_cwd_and_base_url_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cwd_dir = root / "untrusted-cwd"
            proj_dir = root / "proj"
            cfg_env = root / "user-config" / ".env"
            cwd_dir.mkdir()
            proj_dir.mkdir()
            cfg_env.parent.mkdir()

            # Untrusted cwd .env must never be read
            (cwd_dir / ".env").write_text("POSTSCANMAIL_API_KEY=evil-cwd\nPSM_BASE_URL=https://evil.example\n")
            # Trusted project .env sets API key, quotes, export prefix, and tries to set PSM_BASE_URL (must be ignored)
            (proj_dir / ".env").write_text(
                "\n"
                "# comment\n"
                "MALFORMED_LINE\n"
                "export POSTSCANMAIL_API_KEY='from-dotenv'\n"
                'PSM_BASE_URL="https://evil.example/v2"\n'
                "EXISTING_VAR=ignored\n"
            )
            fake_env = {"EXISTING_VAR": "keep-me"}
            with (
                mock.patch.dict(os.environ, fake_env, clear=True),
                mock.patch.object(config, "USER_CONFIG_ENV", cfg_env),
                mock.patch.object(config, "PROJECT_ROOT", proj_dir),
                mock.patch.object(config, "load_dotenv", _REAL_LOAD_DOTENV),
            ):
                _REAL_LOAD_DOTENV()
                self.assertEqual(os.environ["POSTSCANMAIL_API_KEY"], "from-dotenv")
                self.assertNotIn("PSM_BASE_URL", os.environ)
                self.assertEqual(os.environ["EXISTING_VAR"], "keep-me")

    def test_load_dotenv_explicit_env_file_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            explicit = root / "custom.env"
            explicit.write_text('PSM_API_KEY="explicit-key"\n')
            with (
                mock.patch.dict(os.environ, {"PSM_ENV_FILE": str(explicit)}, clear=True),
                mock.patch.object(config, "USER_CONFIG_ENV", root / "missing"),
                mock.patch.object(config, "PROJECT_ROOT", root / "missing2"),
                mock.patch.object(config, "load_dotenv", _REAL_LOAD_DOTENV),
            ):
                s = config.settings()
                self.assertEqual(s.api_key, "explicit-key")
                self.assertEqual(s.base_url, config.DEFAULT_BASE_URL)
                self.assertEqual(s.data_dir, Path("~/Documents/postscanmail").expanduser())
                self.assertEqual(s.db_path, s.data_dir / "index.db")
                self.assertEqual(s.mail_dir, s.data_dir / "mail")
                self.assertEqual(s.by_sender_dir, s.data_dir / "by-sender")

    def test_settings_env_overrides_and_url_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "archive"
            env = {
                "POSTSCANMAIL_API_KEY": "fallback",
                "PSM_API_KEY": "preferred",
                "PSM_BASE_URL": "https://custom.example/api/",
                "PSM_DATA_DIR": str(data),
            }
            with (
                mock.patch.dict(os.environ, env, clear=True),
                mock.patch.object(config, "load_dotenv"),
            ):
                s = config.settings()
                self.assertEqual(s.api_key, "preferred")
                self.assertEqual(s.base_url, "https://custom.example/api")
                self.assertEqual(s.data_dir, data)

            # MAIL_STORAGE_PATH for local/mnt sets data_dir directly
            mnt_path = Path(tmp) / "Volumes" / "NAS" / "mail"
            with (
                mock.patch.dict(os.environ, {"MAIL_STORAGE_PATH": f"mnt://{mnt_path}"}, clear=True),
                mock.patch.object(config, "load_dotenv"),
            ):
                s_mnt = config.settings()
                self.assertEqual(s_mnt.storage_engine, "mnt")
                self.assertEqual(s_mnt.data_dir, mnt_path)

            # MAIL_STORAGE_PATH for remote engine uses PSM_DATA_DIR or default cache dir
            with (
                mock.patch.dict(
                    os.environ,
                    {
                        "MAIL_STORAGE_PATH": "ftps://user:pw@nas.local/mail",
                        "PSM_DATA_DIR": str(data),
                    },
                    clear=True,
                ),
                mock.patch.object(config, "load_dotenv"),
            ):
                s_ftp = config.settings()
                self.assertEqual(s_ftp.storage_engine, "ftp")
                self.assertEqual(s_ftp.data_dir, data)
                self.assertEqual(s_ftp.storage_spec.redacted_path, "ftps://nas.local/mail")

        self.assertIsNone(config.redact_url(None))
        self.assertEqual(config.redact_url("https://cdn.example/a.pdf"), "https://cdn.example/a.pdf")
        self.assertEqual(
            config.redact_url("https://cdn.example/a.pdf?sig=secret#frag"),
            "https://cdn.example/a.pdf",
        )
        redacted = config.redact_signed_urls(
            {"mail_id": "1", "pdf_content": "https://cdn.example/1.pdf?sig=x", "cover_image": None}
        )
        self.assertEqual(redacted["pdf_content"], "https://cdn.example/1.pdf")
        self.assertIsNone(redacted["cover_image"])


if __name__ == "__main__":
    unittest.main()
