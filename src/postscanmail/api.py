"""Client for the PostScan Mail Virtual Mailbox API (account-docs v2).

Spec: https://github.com/PostScanMail/api-docs
Live behaviour (observed 2026-11) differs from the docs in two ways, both handled here:
  * list responses are wrapped as {"status": 1, "data": {<laravel paginator>}}
  * errors are {"status": 0, "errors": [{"code", "msg", "uuid"}]}
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from collections.abc import Iterator
from typing import Any, Literal

import httpx

from .config import DEFAULT_BASE_URL

# Prevent httpx/httpcore from logging pre-signed download URLs at INFO level.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

SortOrder = Literal["asc", "desc"]
AutomationName = Literal["auto_scan", "auto_shred", "auto_discard", "auto_ai_summary"]
_ADDRESS_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class PostScanMailError(Exception):
    def __init__(self, http_status: int, code: int | None, message: str, body: Any):
        super().__init__(message)
        self.http_status = http_status
        self.code = code
        self.body = body

    def __str__(self) -> str:
        code = f", code {self.code}" if self.code is not None else ""
        return f"PostScan Mail API error (HTTP {self.http_status}{code}): {super().__str__()}"


class PostScanMailClient:
    def __init__(self, api_key: str | None, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0):
        if not api_key:
            raise RuntimeError("Missing API key: set POSTSCANMAIL_API_KEY (or PSM_API_KEY) in .env or the environment.")
        parts = urlsplit(base_url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
            raise ValueError("base_url must be a valid https URL without embedded credentials")
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"x-api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"},
            timeout=timeout,
        )

    def close(self):
        self._http.close()

    def __enter__(self) -> PostScanMailClient:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    # ---- plumbing -----------------------------------------------------------

    def _request(self, method: str, path: str, *, params: dict[str, Any] | None = None, json: Any = None) -> Any:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        for attempt in range(4):
            res = self._http.request(method, path, params=params, json=json)
            if res.status_code == 429 and attempt < 3:  # rate limited: back off
                time.sleep(2 ** attempt)
                continue
            break
        try:
            body = res.json()
        except ValueError:
            body = res.text
        if res.is_error or (isinstance(body, dict) and body.get("status") == 0):
            code, message = None, f"HTTP {res.status_code}"
            if isinstance(body, dict):
                first = (body.get("errors") or [{}])[0] if isinstance(body.get("errors"), list) else {}
                code = first.get("code", body.get("code"))
                message = first.get("msg") or first.get("message") or body.get("message") or message
            raise PostScanMailError(res.status_code, code, message, body)
        return body

    @staticmethod
    def _page(raw: Any) -> dict[str, Any]:
        """Unwrap {status, data: {paginator}} or a bare paginator; drop the 'no items' string sentinel."""
        page = raw
        if isinstance(page, dict) and isinstance(page.get("data"), dict) and "data" in page["data"]:
            page = page["data"]
        if not isinstance(page, dict):
            raise PostScanMailError(200, None, f"Unexpected response shape: {type(raw).__name__}", raw)
        data = page.get("data")
        if not isinstance(data, list) or any(not isinstance(d, dict) and d != "No items are received yet." for d in data):
            raise PostScanMailError(200, None, "Invalid paginator records", None)
        page = dict(page)
        page["data"] = [d for d in data if isinstance(d, dict)]
        return page

    # ---- mail items ---------------------------------------------------------

    def list_items(self, page: int = 1, sort_order: SortOrder = "desc") -> dict[str, Any]:
        return self._page(self._request("GET", "/items", params={"page": page, "sort_order": sort_order}))

    def iter_items(self, sort_order: SortOrder = "desc") -> Iterator[dict[str, Any]]:
        seen = set()
        expected = None
        page = 1
        while True:
            res = self.list_items(page=page, sort_order=sort_order)
            total = res.get("total")
            if type(total) is not int or total < 0 or (expected is not None and total != expected):
                raise RuntimeError("Incomplete mailbox census: inconsistent total")
            expected = total
            if int(res.get("current_page", page)) != page:
                raise RuntimeError("Incomplete mailbox census: unexpected page")
            for item in res["data"]:
                key = str(item.get("mail_id") or "")
                if not key or key in seen:
                    raise RuntimeError("Incomplete mailbox census: duplicate or missing ID")
                seen.add(key)
                yield item
            if len(seen) == total:
                return
            last = res.get("last_page") or -(-total // int(res.get("per_page") or 20))
            if not res["data"] or page >= last or len(seen) > total:
                raise RuntimeError("Incomplete mailbox census: missing items")
            page += 1

    # ---- automation rules ---------------------------------------------------

    def list_system_rules(self, page: int = 1, sort_order: SortOrder = "desc") -> dict[str, Any]:
        return self._page(
            self._request("GET", "/user-defined-rules/system-user-defined-rules", params={"page": page, "sort_order": sort_order})
        )

    def set_system_rule(self, automation_name: AutomationName, is_active: bool) -> Any:
        return self._request(
            "PUT",
            "/user-defined-rules/update-system-user-defined-rule",
            json={"automation_name": automation_name, "is_active": 1 if is_active else 0},
        )

    # ---- item actions (address-scoped) --------------------------------------

    def _action(self, address_id: int | str, action: str, body: dict[str, Any]) -> Any:
        addr = str(address_id)
        if not _ADDRESS_ID_RE.fullmatch(addr):
            raise ValueError("Invalid address_id")
        return self._request("POST", f"/addresses/{addr}/items/actions/{action}", json=body)

    def open_items(self, address_id: int | str, mail_ids: list[str]) -> Any:
        return self._action(address_id, "open", {"mail_ids": mail_ids})

    def cancel_open_items(self, address_id: int | str, mail_ids: list[str]) -> Any:
        return self._action(address_id, "open/cancel", {"mail_ids": mail_ids})

    def discard_item(self, address_id: int | str, mail_id: str, delete_digital_copy: bool = False) -> Any:
        return self._action(address_id, "discard", {"mail_id": mail_id, "delete_digital_copy": delete_digital_copy})

    def cancel_discard_items(self, address_id: int | str, mail_ids: list[str]) -> Any:
        return self._action(address_id, "discard/cancel", {"mail_ids": mail_ids})

    def shred_item(self, address_id: int | str, mail_id: str, delete_digital_copy: bool = False) -> Any:
        return self._action(address_id, "shred", {"mail_id": mail_id, "delete_digital_copy": delete_digital_copy})

    def cancel_shred_items(self, address_id: int | str, mail_ids: list[str]) -> Any:
        return self._action(address_id, "shred/cancel", {"mail_ids": mail_ids})

    def rescan_item(self, address_id: int | str, mail_id: str, rescan_type: int, comment: str | None = None) -> Any:
        body: dict[str, Any] = {"mail_id": mail_id, "rescan_type": rescan_type}
        if comment:
            body["comment"] = comment
        return self._action(address_id, "rescan", body)

    def cancel_rescan_item(self, address_id: int | str, mail_id: str) -> Any:
        return self._action(address_id, "rescan/cancel", {"mail_id": mail_id})

    # ---- files --------------------------------------------------------------

    def download(self, url: str, dest) -> int:
        """Fetch a signed asset without credentials, validating it before replacement."""
        dest = Path(dest)
        origin = self._http.base_url.host
        expected_port = self._http.base_url.port or 443
        tmp = None
        try:
            for _ in range(4):
                parts = urlsplit(url)
                if (parts.scheme != "https" or parts.hostname != origin or (parts.port or 443) != expected_port
                        or parts.username is not None or parts.password is not None):
                    raise ValueError("Unapproved asset origin")
                with httpx.stream("GET", url, timeout=120, follow_redirects=False) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        continue
                    if response.status_code != 200:
                        raise RuntimeError(f"Asset download returned HTTP {response.status_code}")
                    with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".tmp-", delete=False) as output:
                        tmp = Path(output.name)
                        for chunk in response.iter_bytes():
                            if output.tell() + len(chunk) > 128 * 1024**2:
                                raise ValueError("Asset exceeds size limit")
                            output.write(chunk)
                        output.flush()
                        os.fsync(output.fileno())
                    n = tmp.stat().st_size
                    with tmp.open("rb") as handle:
                        header = handle.read(8)
                        if dest.suffix == ".pdf":
                            handle.seek(max(0, n - 2048))
                            valid = header.startswith(b"%PDF-") and b"%%EOF" in handle.read()
                        else:
                            handle.seek(max(0, n - 12))
                            tail = handle.read()
                            valid = (header.startswith(b"\xff\xd8\xff") and tail.endswith(b"\xff\xd9")) or (
                                header == b"\x89PNG\r\n\x1a\n" and tail == b"\x00\x00\x00\x00IEND\xaeB`\x82"
                            )
                    if not valid:
                        raise ValueError("Incomplete or unrecognized asset")
                    os.replace(tmp, dest)
                    return n
            raise ValueError("Too many asset redirects")
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Asset transfer failed ({type(exc).__name__})") from None
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
