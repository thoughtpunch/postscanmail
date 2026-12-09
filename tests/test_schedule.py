import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from postscanmail import schedule


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.plist_path = self.root / "LaunchAgents" / f"{schedule.LABEL}.plist"
        self.log_dir = self.root / "Logs"
        self.patches = [
            mock.patch.object(schedule, "PLIST", self.plist_path),
            mock.patch.object(schedule, "LOG_DIR", self.log_dir),
            mock.patch.object(schedule, "PROJECT_ROOT", self.root / "repo"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_plist_uses_discovered_uv_and_schedule(self):
        repo = self.root / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "pyproject.toml").write_text("[project]\nname='postscanmail'\n")
        with mock.patch("shutil.which", return_value="/usr/local/bin/uv"):
            data = schedule.plist(hour=6, minute=15, workers=2)
        self.assertEqual(data["Label"], schedule.LABEL)
        self.assertEqual(data["ProgramArguments"][0], "/usr/local/bin/uv")
        self.assertEqual(data["ProgramArguments"][-2:], ["-j", "2"])
        self.assertEqual(data["WorkingDirectory"], str(repo))
        self.assertEqual(data["StartCalendarInterval"], {"Hour": 6, "Minute": 15})
        self.assertTrue(data["RunAtLoad"])

    def test_plist_uses_installed_psm_binary_without_checkout(self):
        with mock.patch("shutil.which", return_value="/opt/homebrew/bin/psm"):
            data = schedule.plist(hour=7, minute=30, workers=4)
        self.assertEqual(data["ProgramArguments"], ["/opt/homebrew/bin/psm", "sync", "-j", "4"])
        self.assertEqual(data["WorkingDirectory"], str(Path.home()))

    def test_install_new_and_reinstall_and_failure(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with mock.patch("subprocess.run", side_effect=fake_run):
            out = schedule.install(8, 45, 3)
            self.assertEqual(out, self.plist_path)
            self.assertTrue(self.plist_path.is_file())
            loaded = plistlib.loads(self.plist_path.read_bytes())
            self.assertEqual(loaded["StartCalendarInterval"], {"Hour": 8, "Minute": 45})
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][:2], ["launchctl", "bootstrap"])

            # Reinstall calls bootout then bootstrap
            schedule.install(9, 0, 4)
            self.assertEqual(calls[1][:2], ["launchctl", "bootout"])
            self.assertEqual(calls[2][:2], ["launchctl", "bootstrap"])

        with (
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "bootstrap err")),
            self.assertRaises(RuntimeError),
        ):
            schedule.install()

    def test_uninstall_missing_and_existing(self):
        self.assertFalse(schedule.uninstall())
        self.plist_path.parent.mkdir(parents=True, exist_ok=True)
        self.plist_path.write_bytes(plistlib.dumps(schedule.plist()))
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            self.assertTrue(schedule.uninstall())
            self.assertFalse(self.plist_path.exists())
            self.assertEqual(run.call_args[0][0][:2], ["launchctl", "bootout"])

    def test_status_uninstalled_and_loaded(self):
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 113, "", "not found")):
            st = schedule.status()
            self.assertFalse(st["installed"])
            self.assertFalse(st["loaded"])
            self.assertNotIn("schedule", st)

        self.plist_path.parent.mkdir(parents=True, exist_ok=True)
        self.plist_path.write_bytes(plistlib.dumps(schedule.plist(7, 30, 4)))
        stdout = "\n".join([
            "  state = waiting",
            "  last exit code = 0",
            "  runs = 12",
            "  run interval = 86400",
        ])
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout, "")):
            st = schedule.status()
            self.assertTrue(st["installed"])
            self.assertTrue(st["loaded"])
            self.assertEqual(st["state"], "waiting")
            self.assertEqual(st["last_exit_code"], "0")
            self.assertEqual(st["runs"], "12")
            self.assertEqual(st["schedule"], "daily at 07:30")

    def test_run_now_success_and_error(self):
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            schedule.run_now()
            self.assertEqual(run.call_args[0][0][:3], ["launchctl", "kickstart", "-k"])

        with (
            mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "", "failed")),
            self.assertRaises(RuntimeError),
        ):
            schedule.run_now()


if __name__ == "__main__":
    unittest.main()
