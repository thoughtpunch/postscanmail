"""Daily download + ingest job via launchd (macOS's cron)."""

from __future__ import annotations

import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from .config import PROJECT_ROOT

LABEL = "co.thoughtpunch.postscanmail.sync"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG_DIR = Path.home() / "Library" / "Logs" / "postscanmail"


def plist(hour: int = 7, minute: int = 30, workers: int = 4) -> dict:
    if (PROJECT_ROOT / "pyproject.toml").is_file():
        uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
        program_args = [uv, "run", "--directory", str(PROJECT_ROOT), "psm", "sync", "-j", str(workers)]
        workdir = str(PROJECT_ROOT)
    else:
        psm_bin = shutil.which("psm") or str(Path(sys.executable).with_name("psm"))
        program_args = [psm_bin, "sync", "-j", str(workers)]
        workdir = str(Path.home())
    return {
        "Label": LABEL,
        "ProgramArguments": program_args,
        "WorkingDirectory": workdir,
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "RunAtLoad": True,  # also catch up right after login / install
        "StandardOutPath": str(LOG_DIR / "sync.log"),
        "StandardErrorPath": str(LOG_DIR / "sync.err.log"),
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + str(Path.home() / ".local" / "bin")},
        "ProcessType": "Background",
        "LowPriorityIO": True,
    }


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def _domain() -> str:
    import os

    return f"gui/{os.getuid()}"


def install(hour: int = 7, minute: int = 30, workers: int = 4) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    if PLIST.exists():
        _launchctl("bootout", _domain(), str(PLIST))
    PLIST.write_bytes(plistlib.dumps(plist(hour, minute, workers)))
    r = _launchctl("bootstrap", _domain(), str(PLIST))
    if r.returncode != 0:
        raise RuntimeError(f"launchctl bootstrap failed: {r.stderr.strip() or r.stdout.strip()}")
    return PLIST


def uninstall() -> bool:
    if not PLIST.exists():
        return False
    _launchctl("bootout", _domain(), str(PLIST))
    PLIST.unlink()
    return True


def status() -> dict:
    r = _launchctl("print", f"{_domain()}/{LABEL}")
    loaded = r.returncode == 0
    info: dict = {"label": LABEL, "plist": str(PLIST), "installed": PLIST.exists(), "loaded": loaded, "log": str(LOG_DIR / "sync.log")}
    if loaded:
        for line in r.stdout.splitlines():
            line = line.strip()
            for key in ("state", "last exit code", "run interval", "runs"):
                if line.startswith(key):
                    info[key.replace(" ", "_")] = line.split("=", 1)[-1].strip()
    if PLIST.exists():
        cal = plistlib.loads(PLIST.read_bytes()).get("StartCalendarInterval", {})
        info["schedule"] = f"daily at {cal.get('Hour', 0):02d}:{cal.get('Minute', 0):02d}"
    return info


def run_now() -> None:
    r = _launchctl("kickstart", "-k", f"{_domain()}/{LABEL}")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
