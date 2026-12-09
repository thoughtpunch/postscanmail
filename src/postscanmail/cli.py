"""`psm` command line interface."""

from __future__ import annotations

import ftplib
import json
import subprocess
import sys
from pathlib import Path

import click
import httpx
from rich.console import Console
from rich.table import Table

from . import __version__
from . import audit as auditmod
from . import extract as extractmod
from . import schedule as sched
from . import schemas as schemamod
from . import sync as syncmod
from .api import AutomationName, PostScanMailClient, PostScanMailError
from .config import Settings, redact_signed_urls, settings
from .storage import MountStorageBackend
from .store import Store, row_to_dict

con = Console()
err = Console(stderr=True)


class Ctx:
    def __init__(self, json_out: bool):
        self.json = json_out
        self.s: Settings = settings()
        self._client: PostScanMailClient | None = None
        self._store: Store | None = None

    @property
    def client(self) -> PostScanMailClient:
        if self._client is None:
            self._client = PostScanMailClient(self.s.api_key, self.s.base_url)
        return self._client

    @property
    def store(self) -> Store:
        if self._store is None:
            self.s.ensure_storage_ready()
            self._store = Store(self.s.db_path, data_dir=self.s.data_dir)
        return self._store

    def close(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None
        if self._client is not None:
            self._client.close()
            self._client = None

    def out(self, data) -> None:
        con.print_json(json.dumps(data, default=str))


pass_ctx = click.make_pass_decorator(Ctx)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option("--json", "json_out", is_flag=True, help="Machine-readable JSON output.")
@click.version_option(version=__version__, prog_name="psm")
@click.pass_context
def main(ctx: click.Context, json_out: bool) -> None:
    """PostScan Mail: sync, search and manage your virtual mailbox.

    Storage destination is configured via MAIL_STORAGE_PATH (local/file, mnt, ftp/ftps, webdav/webdavs, s3)
    or PSM_DATA_DIR (default ~/Documents/postscanmail). API key from POSTSCANMAIL_API_KEY in .env.
    """
    obj = Ctx(json_out)
    ctx.obj = obj
    ctx.call_on_close(obj.close)


def _table(title: str, cols: list[str], rows) -> None:
    t = Table(title=title, show_lines=False)
    for c in cols:
        t.add_column(c, overflow="fold")
    for r in rows:
        t.add_row(*[("" if v is None else str(v)) for v in r])
    con.print(t)


# ---- local archive ----------------------------------------------------------


@main.command()
@pass_ctx
@click.option("--no-ocr", is_flag=True, help="Download only; skip text extraction.")
@click.option("--force", is_flag=True, help="Re-download and re-OCR everything.")
@click.option("-j", "--workers", default=4, show_default=True)
@click.option("--limit", type=int, help="Only process the N most recent items (metadata still syncs fully).")
@click.option("--changed-only", is_flag=True, help="Reconcile every metadata page and process changed or missing content.")
@click.option("--metadata-only", is_flag=True, help="Reconcile metadata without downloading or extracting files.")
def sync(ctx: Ctx, no_ocr: bool, force: bool, workers: int, limit: int | None, changed_only: bool, metadata_only: bool) -> None:
    """Download every scan, OCR it, file it into folders and index it. Safe to re-run."""
    rep = syncmod.sync(ctx.client, ctx.store, ctx.s, ocr=not no_ocr, force=force, workers=workers, limit=limit, progress=err.print, changed_only=changed_only, metadata_only=metadata_only)
    if ctx.json:
        ctx.out(rep.__dict__)
    else:
        con.print(f"[bold]seen {rep.seen}[/] (new {rep.new})  downloaded {rep.downloaded}  ocr {rep.ocr}  errors {len(rep.errors)}")
        for e in rep.errors:
            err.print(f"  [red]{e}")
        con.print(f"archive: {ctx.s.data_dir}")
    sys.exit(1 if rep.errors else 0)


@main.command()
@pass_ctx
@click.argument("query", nargs=-1, required=True)
@click.option("-n", "--limit", default=20, show_default=True)
def search(ctx: Ctx, query: tuple[str, ...], limit: int) -> None:
    """Full-text search over sender, AI summary and OCR text (FTS5 syntax: AND, OR, NOT, "phrases", prefix*)."""
    q = " ".join(query)
    hits = ctx.store.search(q, limit)
    if ctx.json:
        return ctx.out([h.__dict__ for h in hits])
    _table(f'search: {q}  ({len(hits)} hits)', ["mail_id", "received", "sender", "status", "snippet"],
           [(h.mail_id, (h.received_at or "")[:10], h.sender, h.status, h.snippet.replace("\n", " ")) for h in hits])


@main.command("list")
@pass_ctx
@click.option("-n", "--limit", default=50, show_default=True)
@click.option("--offset", default=0)
@click.option("--sender", help="Substring match on sender.")
@click.option("--status", help="Substring match on status (e.g. 'Scan Complete').")
@click.option("--since", help="YYYY-MM-DD")
@click.option("--until", help="YYYY-MM-DD")
@click.option("--missing-text", is_flag=True, help="Only items without OCR text.")
def list_cmd(ctx: Ctx, **kw) -> None:
    """List indexed items, newest first."""
    rows = ctx.store.list(**kw)
    if ctx.json:
        return ctx.out([row_to_dict(r) for r in rows])
    _table("items", ["mail_id", "received", "sender", "status", "pages", "chars", "ai"],
           [(r["mail_id"], (r["received_at"] or "")[:10], r["sender"], r["status"], r["pages"], r["text_chars"],
             "yes" if json.loads(r["ai_summary"] or "[]") else "") for r in rows])


@main.command()
@pass_ctx
@click.argument("mail_id")
@click.option("--text", "show_text", is_flag=True, help="Also print the OCR text.")
def show(ctx: Ctx, mail_id: str, show_text: bool) -> None:
    """Show one item's metadata, AI summary and file paths."""
    row = ctx.store.get(mail_id)
    if row is None:
        raise click.ClickException(f"{mail_id} not in local index; run `psm sync`")
    d = row_to_dict(row)
    if show_text and d.get("text_path"):
        text_file = ctx.store.media_path(row, "text_path")
        if text_file is not None:
            d["text"] = text_file.read_text(errors="replace")
    if ctx.json:
        return ctx.out(d)
    for k in ("mail_id", "sender", "received_at", "status", "folder", "address_id", "pages", "text_chars", "ocr_engine", "pdf_path", "cover_path", "text_path"):
        con.print(f"[bold]{k:12}[/] {d.get(k) or ''}")
    if d["ai_summary"]:
        con.print("\n[bold]AI summary[/]\n" + "\n".join(d["ai_summary"]))
    if show_text:
        con.print("\n[bold]Text[/]\n" + d.get("text", ""))


@main.command()
@pass_ctx
@click.argument("mail_id")
def text(ctx: Ctx, mail_id: str) -> None:
    """Print the OCR text of an item (for piping)."""
    row = ctx.store.get(mail_id)
    text_file = ctx.store.media_path(row, "text_path") if row is not None else None
    if text_file is None:
        raise click.ClickException(f"no text for {mail_id}")
    click.echo(text_file.read_text(errors="replace"), nl=False)


@main.command("open")
@pass_ctx
@click.argument("mail_id")
def open_cmd(ctx: Ctx, mail_id: str) -> None:
    """Open the scanned PDF in the default viewer (macOS `open`)."""
    row = ctx.store.get(mail_id)
    pdf_file = ctx.store.media_path(row, "pdf_path") if row is not None else None
    if pdf_file is None:
        raise click.ClickException(f"no PDF for {mail_id}")
    subprocess.run(["open", str(pdf_file)], check=False)


@main.command()
@pass_ctx
def stats(ctx: Ctx) -> None:
    """Archive statistics."""
    st = ctx.store.stats()
    st["data_dir"] = str(ctx.s.data_dir)
    ctx.out(st) if ctx.json else con.print_json(json.dumps(st))


@main.command()
@pass_ctx
@click.option("-n", "--limit", default=50, show_default=True)
def senders(ctx: Ctx, limit: int) -> None:
    """Senders ranked by item count."""
    rows = ctx.store.senders(limit)
    if ctx.json:
        return ctx.out([dict(r) for r in rows])
    _table("senders", ["sender", "items", "last received"], [(r["sender"], r["n"], (r["last"] or "")[:10]) for r in rows])


@main.command()
@pass_ctx
@click.option("--low-ppi", default=100, show_default=True, help="Flag scans below this resolution.")
def audit(ctx: Ctx, low_ppi: int) -> None:
    """Audit the archive: missing files, thin OCR, envelope-only scans, low resolution, items still held."""
    rows = auditmod.audit(ctx.store)
    rep = auditmod.summary(rows, low_ppi=low_ppi)
    if ctx.json:
        return ctx.out(rep)
    con.print(f"[bold]{rep['items']} items[/]  status: {rep['status_counts']}")
    for k in ("missing_pdf", "missing_cover", "missing_text", "thin_text", "envelope_only"):
        con.print(f"{k:14} {len(rep[k])}  {rep[k][:10]}")
    con.print(f"resolution     {rep['resolution_bands']}")
    _table(f"low resolution (<{low_ppi} ppi)", ["mail_id", "received", "status", "sender", "pages", "ppi"],
           [(r["mail_id"], r["received"], r["status"], r["sender"], r["pages"], r["min_ppi"]) for r in rep["low_res"]])
    _table("still at the facility", ["mail_id", "received", "status", "sender", "pages", "ppi", "chars"],
           [(r["mail_id"], r["received"], r["status"], r["sender"], r["pages"], r["min_ppi"], r["text_chars"]) for r in rep["held_at_facility"]])


@main.command()
@pass_ctx
def reindex(ctx: Ctx) -> None:
    """Rebuild the full-text index from text files on disk."""
    con.print(f"reindexed {syncmod.reindex_all(ctx.store, ctx.s)} items")


@main.command()
@pass_ctx
@click.argument("query", nargs=-1, required=True)
@click.option("-n", "--limit", default=10, show_default=True)
def passages(ctx: Ctx, query: tuple[str, ...], limit: int) -> None:
    """Best-matching scanned pages with surrounding text (what the MCP search_passages tool returns)."""
    q = " ".join(query)
    hits = ctx.store.search_passages(q, limit)
    if ctx.json:
        return ctx.out([h.__dict__ for h in hits])
    for h in hits:
        con.rule(f"[bold]{h.mail_id}[/] p{h.page}  {h.sender or ''}  {(h.received_at or '')[:10]}")
        con.print(h.text.strip())


# ---- storage & JSON schemas -------------------------------------------------


@main.group()
def storage() -> None:
    """Inspect, verify, or sync with the configured MAIL_STORAGE_PATH backend."""


@storage.command("info")
@pass_ctx
def storage_info_cmd(ctx: Ctx) -> None:
    """Show the active storage engine, redacted destination path, and local cache directory."""
    ctx.out(ctx.s.storage_backend().info())


@storage.command("check")
@pass_ctx
def storage_check_cmd(ctx: Ctx) -> None:
    """Verify destination reachability, mount point, or credentials."""
    ctx.out(ctx.s.storage_backend().check())


@storage.command("init-mount")
@pass_ctx
def storage_init_mount_cmd(ctx: Ctx) -> None:
    """Write the .psm-volume-id sentinel onto a live mounted mnt:// share (idempotent)."""
    backend = ctx.s.storage_backend()
    if not isinstance(backend, MountStorageBackend):
        raise click.ClickException("init-mount is only used with mnt:// or MAIL_STORAGE_ENGINE=mnt")
    ctx.out(backend.init_mount())


@storage.command("push")
@pass_ctx
def storage_push_cmd(ctx: Ctx) -> None:
    """Push all locally archived items to the configured storage backend."""
    ctx.out(syncmod.push_to_storage(ctx.store, ctx.s))


@main.group()
def schema() -> None:
    """Inspect or export Draft 2020-12 JSON Schemas for physical mail, addresses, and archive entities."""


@schema.command("list")
@pass_ctx
def schema_list_cmd(ctx: Ctx) -> None:
    """List available JSON Schema definitions."""
    items = schemamod.list_schemas()
    if ctx.json:
        return ctx.out(items)
    _table("schemas", ["name", "title", "description"], [(s["name"], s["title"], s["description"]) for s in items])


@schema.command("show")
@pass_ctx
@click.argument("name", default="bundle")
def schema_show_cmd(ctx: Ctx, name: str) -> None:
    """Print the Draft 2020-12 JSON Schema for NAME (default: bundle)."""
    ctx.out(schemamod.get_schema(name))


@schema.command("export")
@pass_ctx
@click.argument("dest_dir", default="schemas", type=click.Path(path_type=Path))
def schema_export_cmd(ctx: Ctx, dest_dir: Path) -> None:
    """Write all .schema.json files into DEST_DIR."""
    written = schemamod.export_schemas(dest_dir)
    if ctx.json:
        return ctx.out([str(p) for p in written])
    con.print(f"exported {len(written)} schema files to {dest_dir}")


@schema.command("item")
@pass_ctx
@click.argument("mail_id")
def schema_item_cmd(ctx: Ctx, mail_id: str) -> None:
    """Output one mail item as a PhysicalMailItem JSON Schema-conformant document."""
    row = ctx.store.get(mail_id)
    if row is None:
        raise click.ClickException(f"{mail_id} not in local index; run `psm sync`")
    ext = extractmod.get_extraction(ctx.s, mail_id, store=ctx.store)
    ctx.out(schemamod.mail_item_document(row, ctx.s.storage_backend().info(), extraction=ext, data_dir=ctx.s.data_dir))


@main.command("extract")
@pass_ctx
@click.argument("mail_id", required=False)
@click.option("--all-missing", is_flag=True, help="Extract all archived items lacking a stored extraction.")
@click.option(
    "--mode",
    type=click.Choice(["deterministic", "llm"]),
    default="deterministic",
    show_default=True,
    help="Extraction mode: offline rule-based (default) or opt-in BYOM OpenAI-compatible HTTP endpoint.",
)
@click.option("--vision", is_flag=True, help="Include cover.jpg image when running with --mode llm.")
@click.option("--force", "--overwrite", "overwrite", is_flag=True, help="Overwrite an existing extraction.")
@click.option("--max-items", default=50, show_default=True, help="Maximum items to process under --all-missing.")
def extract_cmd(
    ctx: Ctx,
    mail_id: str | None,
    all_missing: bool,
    mode: str,
    vision: bool,
    overwrite: bool,
    max_items: int,
) -> None:
    """Extract standardized JSContact 2.0 / USPS Pub 28 address, postal, and document metadata."""
    if not mail_id and not all_missing:
        raise click.ClickException("Specify MAIL_ID or pass --all-missing")
    if mail_id:
        targets = [mail_id]
    else:
        rows = ctx.store.db.execute(
            "SELECT i.mail_id FROM items i LEFT JOIN extractions e ON e.mail_id = i.mail_id "
            "WHERE e.mail_id IS NULL ORDER BY i.received_at DESC LIMIT ?",
            (max(1, max_items),),
        ).fetchall()
        targets = [r["mail_id"] for r in rows]

    saved: list[dict] = []
    for mid in targets:
        if mode == "llm":
            raw = extractmod.extract_with_llm(ctx.store, ctx.s, mid, vision=vision)
            doc = extractmod.save_extraction(
                ctx.s, mid, raw, method="llm", overwrite=overwrite, reported_model=ctx.s.llm_model
            )
        else:
            raw = extractmod.extract_deterministic(ctx.store, ctx.s, mid)
            doc = extractmod.save_extraction(ctx.s, mid, raw, method="deterministic", overwrite=overwrite)
        saved.append(doc)
    ctx.out(saved[0] if (mail_id and saved) else {"extracted": len(saved), "mail_ids": [d["mail_id"] for d in saved]})


# ---- scheduled sync ---------------------------------------------------------


@main.group()
def schedule() -> None:
    """Daily download + ingest job (launchd)."""


@schedule.command("install")
@pass_ctx
@click.option("--hour", default=7, show_default=True)
@click.option("--minute", default=30, show_default=True)
@click.option("-j", "--workers", default=4, show_default=True)
def schedule_install(ctx: Ctx, hour: int, minute: int, workers: int) -> None:
    """Install (or reinstall) the launchd agent. Runs daily and once right after install/login."""
    p = sched.install(hour, minute, workers)
    con.print(f"installed {p}\nruns daily at {hour:02d}:{minute:02d}; logs in {sched.LOG_DIR}")


@schedule.command("uninstall")
def schedule_uninstall() -> None:
    """Remove the launchd agent."""
    con.print("removed" if sched.uninstall() else "not installed")


@schedule.command("status")
@pass_ctx
def schedule_status(ctx: Ctx) -> None:
    """Show whether the daily job is installed/loaded and its last exit code."""
    ctx.out(sched.status())


@schedule.command("run")
def schedule_run() -> None:
    """Trigger the job now through launchd (output goes to the log files)."""
    sched.run_now()
    con.print(f"started; tail -f {sched.LOG_DIR}/sync.log")


# ---- remote API actions -----------------------------------------------------


@main.group()
def api() -> None:
    """Direct PostScan Mail API calls (open/shred/discard/rescan, automation rules)."""


def _ids(v: str) -> list[str]:
    ids = [x.strip() for x in v.split(",") if x.strip()]
    if not ids:
        raise click.BadParameter("at least one mail_id is required")
    return ids


def _addr(ctx: Ctx, mail_id: str, address_id: str | None) -> str:
    if address_id:
        return address_id
    row = ctx.store.get(mail_id)
    if row is None or not row["address_id"]:
        raise click.ClickException("unknown address_id; pass --address or run `psm sync` first")
    return row["address_id"]


@api.command()
@pass_ctx
@click.option("-p", "--page", default=1)
def items(ctx: Ctx, page: int) -> None:
    """Raw GET /items page (signed media query strings redacted)."""
    res = dict(ctx.client.list_items(page=page))
    res["data"] = [redact_signed_urls(r) for r in res.get("data", [])]
    ctx.out(res)


@api.command()
@pass_ctx
def rules(ctx: Ctx) -> None:
    """List automation rules (auto_scan / auto_shred / auto_discard / auto_ai_summary)."""
    res = ctx.client.list_system_rules()
    ctx.out(res) if ctx.json else _table("automation rules", ["user", "auto_scan", "auto_shred", "auto_discard", "auto_ai_summary", "changed"],
                                        [(r["user_full_name"], r["auto_scan"], r["auto_shred"], r["auto_discard"], r["auto_ai_summary"], r["last_changed_at"]) for r in res["data"]])


@api.command()
@pass_ctx
@click.argument("name", type=click.Choice(["auto_scan", "auto_shred", "auto_discard", "auto_ai_summary"]))
@click.argument("state", type=click.Choice(["on", "off"]))
def rule(ctx: Ctx, name: AutomationName, state: str) -> None:
    """Enable/disable an automation rule for all users."""
    if state=="on" and name in {"auto_shred","auto_discard"}:
        click.confirm("Enable automatic physical destruction of mail for every account user?",abort=True)
    ctx.out(ctx.client.set_system_rule(name, state == "on"))


def _multi(name: str, help_: str, fn):
    @api.command(name, help=help_ + " MAIL_IDS is comma-separated.")
    @pass_ctx
    @click.argument("mail_ids")
    @click.option("--address", help="address_id (defaults to each item's stored address_id)")
    def cmd(ctx: Ctx, mail_ids: str, address: str | None) -> None:
        ids = _ids(mail_ids)
        grouped: dict[str, list[str]] = {}
        for mid in ids:
            addr = _addr(ctx, mid, address)
            grouped.setdefault(addr, []).append(mid)
        results = [fn(ctx.client, addr, batch) for addr, batch in grouped.items()]
        ctx.out(results[0] if len(results) == 1 else results)
    return cmd


_multi("open", "Request open-and-scan.", lambda c, a, ids: c.open_items(a, ids))
_multi("cancel-open", "Cancel a pending open request.", lambda c, a, ids: c.cancel_open_items(a, ids))
_multi("cancel-shred", "Cancel a pending shred request.", lambda c, a, ids: c.cancel_shred_items(a, ids))
_multi("cancel-discard", "Cancel a pending discard request.", lambda c, a, ids: c.cancel_discard_items(a, ids))


def _single(name: str, help_: str, fn):
    @api.command(name, help=help_)
    @pass_ctx
    @click.argument("mail_id")
    @click.option("--address")
    @click.option("--delete-digital-copy", is_flag=True)
    @click.confirmation_option(prompt=f"Really {name} this physical item?")
    def cmd(ctx: Ctx, mail_id: str, address: str | None, delete_digital_copy: bool) -> None:
        ctx.out(fn(ctx.client, _addr(ctx, mail_id, address), mail_id, delete_digital_copy))
    return cmd


_single("shred", "Request secure shredding of an item.", lambda c, a, i, d: c.shred_item(a, i, d))
_single("discard", "Request discard (recycling) of an item.", lambda c, a, i, d: c.discard_item(a, i, d))


@api.command()
@pass_ctx
@click.argument("mail_id")
@click.option("--address")
@click.option("-t", "--type", "rescan_type", type=int, default=2, show_default=True, help="rescan_type per PostScan Mail")
@click.option("-c", "--comment")
def rescan(ctx: Ctx, mail_id: str, address: str | None, rescan_type: int, comment: str | None) -> None:
    """Request a rescan."""
    ctx.out(ctx.client.rescan_item(_addr(ctx, mail_id, address), mail_id, rescan_type, comment))


@api.command("cancel-rescan")
@pass_ctx
@click.argument("mail_id")
@click.option("--address")
def cancel_rescan(ctx: Ctx, mail_id: str, address: str | None) -> None:
    """Cancel a pending rescan."""
    ctx.out(ctx.client.cancel_rescan_item(_addr(ctx, mail_id, address), mail_id))


def entry() -> None:
    try:
        main()
    except (PostScanMailError, RuntimeError, ValueError, BlockingIOError, OSError, httpx.HTTPError, *ftplib.all_errors) as e:
        err.print(f"[red]{e}")
        sys.exit(1)


if __name__ == "__main__":
    entry()
