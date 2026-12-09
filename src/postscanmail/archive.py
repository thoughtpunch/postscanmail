"""Filing scans into folders and extracting searchable text (pdftotext, then tesseract OCR).

Layout under the data dir:
    mail/<YYYY>/<YYYY-MM>/<mail_id> <sender>/   scan.pdf, cover.jpg, text.txt, meta.json
    by-sender/<sender>/<YYYY-MM-DD> <mail_id>  -> symlink into mail/
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .config import _candidate_data_roots, _inside_any_root, redact_signed_urls

UNKNOWN_SENDER = "Unknown sender"


def slug(name: str | None, max_len: int = 60) -> str:
    s = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", (name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    return (s or UNKNOWN_SENDER)[:max_len].rstrip(" .")


def item_dir(mail_dir: Path, rec: dict[str, Any]) -> Path:
    received = ((rec.get("pdf_metadata") or {}).get("received_at") or "0000-00-00")[:10]
    year, month = received[:4], received[:7]
    return mail_dir / year / month / f"{rec['mail_id']} {slug(rec.get('sender_name'))}"


def link_by_sender(by_sender_dir: Path, rec: dict[str, Any], target: Path) -> Path:
    received = ((rec.get("pdf_metadata") or {}).get("received_at") or "0000-00-00")[:10]
    link_dir = by_sender_dir / slug(rec.get("sender_name"))
    link_dir.mkdir(parents=True, exist_ok=True)
    link = link_dir / f"{received} {rec['mail_id']}"
    rel = os.path.relpath(target, link_dir)
    if link.is_symlink() or link.exists():
        if link.is_symlink() and os.readlink(link) == rel:
            return link
        link.unlink()
    link.symlink_to(rel, target_is_directory=True)
    return link


def write_meta(dest: Path, rec: dict[str, Any]) -> Path:
    p = dest / "meta.json"
    p.write_text(json.dumps(redact_signed_urls(rec), indent=2, ensure_ascii=False))
    return p


# ---- text extraction --------------------------------------------------------


def _have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def pdf_pages(pdf: Path) -> int | None:
    if not _have("pdfinfo"):
        return None
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True)
    m = re.search(r"^Pages:\s+(\d+)", out.stdout, re.M)
    return int(m.group(1)) if m else None


def pdf_text_layer(pdf: Path) -> str:
    if not _have("pdftotext"):
        return ""
    out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, errors="replace")
    return out.stdout if out.returncode == 0 else ""


def ocr_pdf(pdf: Path, dpi: int = 200, lang: str = "eng") -> str:
    """Rasterise with pdftoppm and OCR each page with tesseract. Returns text with form-feeds between pages."""
    if not (_have("pdftoppm") and _have("tesseract")):
        raise RuntimeError("OCR needs poppler (pdftoppm) and tesseract: brew install poppler tesseract")
    with tempfile.TemporaryDirectory(prefix="psm-ocr-") as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), f"{tmp}/p"], check=True, capture_output=True)
        pages = sorted(Path(tmp).glob("p-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        texts = []
        env = {**os.environ, "OMP_THREAD_LIMIT": "2"}
        for png in pages:
            out = subprocess.run(
                ["tesseract", str(png), "-", "-l", lang, "--psm", "3"], capture_output=True, text=True, errors="replace", env=env
            )
            if out.returncode != 0:
                raise RuntimeError(f"tesseract failed on {png.name} (exit {out.returncode}): {out.stderr.strip()}")
            texts.append(out.stdout.strip())
        return "\f".join(texts)


TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"
PACKAGE_VISION_SRC = Path(__file__).resolve().with_name("vision_ocr.swift")
VISION_SRC = TOOLS_DIR / "vision_ocr.swift"
VISION_BIN = Path.home() / ".cache" / "postscanmail" / "vision_ocr"
_vision_checked = False


def _vision_source() -> Path | None:
    for candidate in (VISION_SRC, PACKAGE_VISION_SRC):
        if candidate.is_file():
            return candidate
    return None


def vision_available() -> bool:
    """Apple Vision OCR via a tiny Swift helper (macOS only, never inside the archive data dir)."""
    global _vision_checked
    if sys.platform != "darwin":
        return False
    if _inside_any_root(VISION_BIN, _candidate_data_roots()):
        return False
    if VISION_BIN.is_file():
        return True
    src = _vision_source()
    if _vision_checked or not (src and _have("swiftc")):
        _vision_checked = True
        return False
    _vision_checked = True
    VISION_BIN.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["swiftc", "-O", "-o", str(VISION_BIN), str(src)], capture_output=True, text=True)
    return r.returncode == 0 and VISION_BIN.is_file()


def ocr_vision(pdf: Path, dpi: int = 250) -> str:
    out = subprocess.run([str(VISION_BIN), str(pdf), str(dpi)], capture_output=True, text=True, errors="replace")
    if out.returncode != 0:
        raise RuntimeError(f"vision_ocr failed: {out.stderr.strip()}")
    return out.stdout


def extract_text(pdf: Path, min_chars_per_page: int = 40, engine: str | None = None) -> tuple[str, str]:
    """Return (text, engine).

    Order: existing PDF text layer (pdftotext) if it looks real; else Apple Vision OCR on macOS;
    else tesseract. `engine` forces 'vision' or 'tesseract'. Set PSM_OCR_ENGINE to change the default.
    """
    engine = engine or os.environ.get("PSM_OCR_ENGINE")
    if engine is None:
        pages = pdf_pages(pdf) or 1
        text = pdf_text_layer(pdf)
        if len(re.sub(r"\s", "", text)) >= min_chars_per_page * pages:
            return text, "pdftotext"
    if engine in (None, "vision") and vision_available():
        text = ocr_vision(pdf)
        if text.strip() or engine == "vision":
            return text, "vision"
    return ocr_pdf(pdf), "tesseract"


def clean_text(text: str) -> str:
    """Normalize whitespace per page while preserving form-feed (\\f) page boundaries."""
    pages = []
    for page in text.replace("\r", "").split("\f"):
        page = re.sub(r"[ \t]+\n", "\n", page)
        page = re.sub(r"\n{3,}", "\n\n", page)
        pages.append(page.strip())
    return "\f".join(pages) + "\n"
