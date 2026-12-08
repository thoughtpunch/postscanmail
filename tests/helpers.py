"""Shared fixtures: a fake PostScan Mail API served through httpx.MockTransport."""

from __future__ import annotations

import json
from typing import Any

import httpx

from postscanmail.api import PostScanMailClient

BASE = "https://api.postscanmail.com/api/account-docs/v2"


def item(
    mail_id: str,
    sender: str | None = "Acme Bank",
    received: str = "2026-11-04 10:00:00",
    address_id: int = 9001,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "mail_id": mail_id,
        "sender_name": sender,
        "address_id": address_id,  # live API returns an int
        "cover_image": f"https://cdn.example/{mail_id}/cover.jpg?sig=signed-token",
        "pdf_content": f"https://cdn.example/{mail_id}/scan.pdf?sig=signed-token",
        "ai_summary": [],
        "ai_summary_version": None,
        "pdf_metadata": {
            "received_at": received,
            "current_status": "Scan Complete",
            "assigned_user": "Alex",
            "current_folder_name": "Inbox",
            "uploaded_from_address": {"city": "Springfield", "state": "Illinois", "postal_code": "62701"},
        },
        **extra,
    }


def paginator(data: list[dict[str, Any]], page: int, per_page: int, total: int) -> dict[str, Any]:
    """Shape of the live API: {status, data: {laravel paginator}}."""
    last = max(1, -(-total // per_page))
    return {"status": 1, "data": {"current_page": page, "data": data, "per_page": per_page, "total": total, "last_page": last}}


class FakeApi:
    """Records requests and serves canned responses."""

    def __init__(self, items: list[dict[str, Any]] | None = None, per_page: int = 2, api_key: str = "k1"):
        self.items = items if items is not None else [item("1"), item("2"), item("3")]
        self.per_page = per_page
        self.api_key = api_key
        self.requests: list[httpx.Request] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.headers.get("x-api-key") != self.api_key:
            return httpx.Response(401, json={"status": 0, "errors": [{"code": 429, "msg": "Key is not correct", "uuid": "u"}]})
        path = req.url.path.removeprefix("/api/account-docs/v2")
        if path == "/items":
            page = int(req.url.params.get("page", 1))
            chunk = self.items[(page - 1) * self.per_page : page * self.per_page]
            if not chunk:
                return httpx.Response(200, json=paginator(["No items are received yet."], page, self.per_page, len(self.items)))  # type: ignore[list-item]
            return httpx.Response(200, json=paginator(chunk, page, self.per_page, len(self.items)))
        if path == "/user-defined-rules/system-user-defined-rules":
            rules = [{"user_full_name": "Alex", "auto_scan": True, "auto_shred": False, "auto_discard": False, "auto_ai_summary": False, "last_changed_at": "2026-01-01 00:00:00"}]
            return httpx.Response(200, json=paginator(rules, 1, 20, 1))
        if path == "/user-defined-rules/update-system-user-defined-rule":
            return httpx.Response(200, json={"status": 1, "message": "ok", "echo": json.loads(req.content)})
        if "/items/actions/" in path:
            return httpx.Response(200, json={"status": 1, "message": "ok", "path": path, "echo": json.loads(req.content)})
        return httpx.Response(404, json={"status": 0, "errors": [{"code": 14, "msg": "Item not found"}]})

    def client(self, api_key: str = "k1") -> PostScanMailClient:
        c = PostScanMailClient(api_key, BASE)
        c._http = httpx.Client(base_url=BASE, headers=c._http.headers, transport=httpx.MockTransport(self.handler))
        return c
