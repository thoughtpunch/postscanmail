# Design

## Context

See `proposal.md` for motivation, Phase 2 rollout ordering (after `qualify-package-and-branding`), and prior-art/license evaluation. Today `postscanmail` stores per-item files in `mail/<YYYY>/<YYYY-MM>/<mail_id> <sender>/` (`scan.pdf`, `cover.jpg`, `text.txt`, `meta.json`), tracks remote sync via `.remote-synced` (`sync.py:144`), writes temp files with default non-hidden `tmp*` names (`sync.py:71`), and loads `.env` via an unallowlisted loop with `_DOTENV_DISALLOWED_KEYS = {"PSM_BASE_URL"}` (`config.py:18,51`).

## Goals / Non-Goals

**Goals:**
- Define strict Draft 2020-12 schemas grounded in RFC 9553/9982 JSContact 2.0, USPS Pub 28, and USPS DMM orthogonal enums with unified top-level + per-field provenance.
- Deliver 100% model-free deterministic normalization (zero ML/CRF/LLM weights; 100% MIT/BSD deps) plus two opt-in BYOM paths (MCP-native and hardened OpenAI-compatible `httpx`).
- Guarantee durable `mail_id`-keyed persistence (`extractions/<mail_id>.json`) that survives folder moves, syncs, reindexes, and remote mirroring without blocking daily sync during inference.
- Maintain 100% Python statement coverage across both core-only and `--extra extract` CI legs with `-W error`.

**Non-Goals:**
- Packaging any ML, CRF, ONNX, embedding, `libpostal`, or LLM weights in core or optional extras.
- Implementing UPU EDI / XSD / USPS Mail.dat / Mail.XML bulk-mailer formats or 4-state IMb decoding.
- Adding vendor LLM SDKs (`openai`, `anthropic`, `google-genai`, `litellm`).
- Auto-calling any LLM during `psm sync` or bare `psm extract`.

## Decisions

### 1. Schema Structure, Strict JSContact 2.0 Conformance & Unified Provenance
- **Decision**:
  - `schemas/postal-address.schema.json` (`PostalAddress`): Wraps strict RFC 9553/9982 `Address` under `jscontact` (no unprefixed vendor keys inside `jscontact`; US `PMB` represented in `jscontact.components` via standard `kind: "apartment"` / `full` without misusing `postOfficeBox`) plus optional sibling `usps_pub28` object (`recipient`, `firm`, `attention`, `primary_number`, `predirectional`, `street_name`, `street_suffix`, `postdirectional`, `secondary_unit_designator`, `secondary_unit_number`, `pmb`, `po_box`, `city`, `state`, `zip5`, `zip4`, `urbanization`).
  - `schemas/mail-extraction.schema.json` (`MailExtraction`):
    - `schema_version`: `"1.0"`
    - `mail_id`: validated ID pattern
    - `observed`: verbatim raw text snippets (`sender_raw`, `recipient_raw`, `envelope_text`, `letter_date_raw`) with `maxLength` bounds
    - `normalized`: `{parties: {sender, recipient}, postal: {processing_category, service_class, packaging, postage_payment, extra_services[], endorsements[], postmark_date, tracking_numbers[]}}` using versioned USPS DMM enums
    - `resolved`: `{sender_id, sender_name, match_score, alias_source}` (all nullable when unresolved)
    - `document`: `{document_type, printed_date, due_dates[], amounts[{label, amount, currency}], summary}` (decimal string + ISO 4217 currency)
    - `provenance`: `{ingested_at, method ("deterministic"|"llm"|"mcp_agent"|"user"), source_revision, normalizer_version, reported_model}`
    - `field_provenance`: object mapping stable field paths (e.g. `"normalized.parties.sender.address"`) to `{source, evidence_ref, confidence}` (`confidence` in `[0.0, 1.0]`).
  - `PhysicalMailItem` (`schemas/physical-mail.schema.json`): Adds optional `extraction` (`anyOf: [{"$ref": "#/$defs/MailExtraction"}, {"type": "null"}]`). `mail_item_document(row, extraction=None)` **omits** the `extraction` key when `None` (preserving legacy closed-schema compatibility) and embeds the validated `MailExtraction` dict when present.
  - Validation uses `jsonschema.Draft202012Validator` backed by an offline `referencing.Registry` populated strictly from in-repo `SCHEMAS` (registering both canonical `thoughtpunch/postscanmail-mcp` and legacy `thoughtpunch/postscanmail` `$id`s; zero network fetching).
- **Rationale**: Resolves JSContact RFC 9553 vendor-extension rules, eliminates provenance ambiguity, prevents prompt-injection bloat via `maxLength`, and guarantees 100% offline validation.

### 2. Zero-Model Deterministic Normalizer & Reproducible Oracle
- **Decision**: Implement `src/postscanmail/normalize.py` using pure rule-based USPS Publication 28 street-suffix, directional, state, ZIP+4, `PMB` vs `PO BOX`, and secondary-unit lookup tables (zero CRF/ML models). Add optional `[extract]` extras (`rapidfuzz>=3.9`, `dateparser>=1.2`) with stdlib fallbacks (`difflib.SequenceMatcher`, ISO/month-name regex):
  - `dateparser` always runs with explicit `settings={"STRICT_PARSING": True, "RELATIVE_BASE": anchor_dt, "PREFER_DATES_FROM": "past"}` so ambiguous numeric or unanchored relative dates remain `null` instead of guessing.
  - Canonical sender resolution reads an optional user-owned `<data_dir>/senders.json` (`{"canonical_name": {"id": "...", "aliases": [...]}}`), matches at threshold `0.90` (configurable via `PSM_SENDER_MATCH_THRESHOLD`), and abstains (`null`) on ties or scores below threshold.
  - Normalize DMM synonym inputs (e.g. `"First Class"` → `"first_class_mail"`) before schema validation, and re-validate the final normalized output before writing to disk.
- **Rationale**: Completely honors the zero-bundled-ML-model invariant, eliminates `DoubleMetaphone` Artistic License taint, and makes normalization deterministic across platforms.

### 3. Unified Dotenv Allowlist & Hardened BYOM HTTP Client
- **Decision**:
  - Replace `_DOTENV_DISALLOWED_KEYS` in `src/postscanmail/config.py` (and mirror in `ts/src/client.ts`) with an explicit `_DOTENV_ALLOWED_KEYS` allowlist (`PSM_API_KEY`, `POSTSCANMAIL_API_KEY`, `PSM_DATA_DIR`, `MAIL_STORAGE_PATH`, `MAIL_STORAGE_ENGINE`, `MAIL_STORAGE_ENDPOINT`, `MAIL_STORAGE_USER`, `MAIL_STORAGE_PASSWORD`, `MAIL_STORAGE_REGION`, `PSM_OCR_ENGINE`, `PSM_LLM_MODEL`, `PSM_LLM_API_KEY`).
  - URL and transport-override vars (`PSM_BASE_URL`, `PSM_LLM_BASE_URL`, `PSM_LLM_INSECURE_HOSTS`) are read **only from process environment**—never from any `.env` file. Proxy/CA vars (`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, `NO_PROXY`, `SSL_CERT_FILE`, `SSL_CERT_DIR`) are never imported by `load_dotenv()`.
  - Refuse any dotenv candidate whose resolved path lies inside `data_dir` (checked after `resolve()`, before reading).
  - Dedicated BYOM `httpx.Client(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(10.0, read=60.0))` with pre-flight URL validator:
    - Reject userinfo, query strings, fragments, and schemes outside `http`/`https`.
    - Require `https://` unless host is exact literal loopback (`host.lower() == "localhost"` or `ipaddress.ip_address(host).is_loopback`—covering `127.0.0.1`, `::1`, `::ffff:127.0.0.1`, while rejecting `0.0.0.0`, `127.1`, `localhost.evil.com`, `127.0.0.1.nip.io`) OR exact hostname in process env `PSM_LLM_INSECURE_HOSTS` (comma-separated).
    - Stream response body up to 2 MiB max before JSON parsing; cap OCR input (e.g. 64 KiB) and vision image bytes (e.g. 8 MiB); translate all `httpx`/JSON/schema errors into sanitized error messages with zero credentials, URLs, or response body excerpts.
- **Rationale**: Eliminates proxy/CA/URL hijacking from dotenv files, prevents SSRF/plaintext exfiltration, and cleanly handles Docker `host.docker.internal` without a blanket insecure flag.

### 4. Durable `mail_id`-Keyed Persistence, Locking, Containment & Remote Mirroring
- **Decision**:
  - Persist extractions at `<data_dir>/extractions/<mail_id>.json` (authoritative on disk; never inside the sender/month-named `mail/` folder, eliminating folder-move orphaning completely).
  - Write atomically via hidden temp file (`prefix=".tmp-"` + `fsync` + `replace`) and update `sync.py`'s `_write_text` to also use `prefix=".tmp-"` so leftover temp files after SIGKILL are never uploaded remotely; clean up stale `.tmp-*` files on lock acquisition.
  - Validate `mail_id` and payload **before** creating directories or opening `Store`. Run LLM HTTP calls **outside** `.sync.lock`. Acquire `.sync.lock` with a bounded wait (e.g. 5s for interactive/MCP writes) only around: (1) item-bound `O_NOFOLLOW` `meta.json` & `source_revision` verification, (2) `overwrite` check (backing up prior version to `.prev` or rejecting when `overwrite=False`), (3) atomic `extractions/<mail_id>.json` write, and (4) SQLite `extractions` + `items_fts` commit. Acquire `.sync.lock` in `psm reindex` as well.
  - SQLite schema: add `CREATE TABLE IF NOT EXISTS extractions (mail_id TEXT PRIMARY KEY, canonical_sender TEXT, recipient_name TEXT, printed_date TEXT, document_type TEXT, due_date TEXT, source_revision TEXT, method TEXT, extracted_at TEXT, data_json TEXT)` and feed `canonical_sender` + `document_type` into `items_fts` (updating `reindex_fts` so `process_item` preserves them on every sync!). Expose optional filters (`canonical_sender`, `document_type`, `printed_after`, `printed_before`) on `list_mail` / `search_mail`.
  - `psm reindex` scans ALL items (not just missing rows), validates every `<data_dir>/extractions/<mail_id>.json` (`lstat` non-symlink, size cap <= 2 MiB, schema validation, `mail_id` equality), and reconciles SQLite from disk.
  - Remote mirroring: use an explicit artifact allowlist (`meta.json`, `cover.jpg`, `scan.pdf`, `text.txt` under item dirs plus `extractions/<mail_id>.json`), record an extraction SHA-256 digest in durable mirror state (`.remote-extractions-synced.json` or per-extraction marker), include dirty extractions in `psm sync`, `psm sync --changed-only`, and `psm storage push` (including historical items outside current census), and clear dirty state only after upload succeeds.
- **Rationale**: Solves every concurrency, orphaning, reindex, remote-mirror, and symlink/TOCTOU race cleanly.

### 5. MCP-Native BYOM Authority Boundary & CLI Explicit Opt-In
- **Decision**:
  - CLI `psm extract [mail_id] [--all-missing] [--mode deterministic|llm] [--vision] [--force] [--max-items N]` defaults strictly to `--mode deterministic`. Network inference requires explicit `--mode llm`; sending `cover.jpg` requires explicit `--vision`.
  - MCP `save_mail_extraction(mail_id, extraction, overwrite=False)` uses `ToolAnnotations(readOnlyHint=False, idempotentHint=False, destructiveHint=False)` (rejecting overwrite unless `overwrite=True`), stamps `provenance.method="mcp_agent"`, `ingested_at`, and `source_revision` on the server, derives item paths strictly from `items.dir` under `<data_dir>/mail/` with `O_NOFOLLOW`, and accepts NO URL or model override params.
  - `mail_extract(mail_id)` prompt scopes strictly to the chosen `mail_id` and extraction tools, treats OCR/images as untrusted evidence only, and flags truncated `read_mail` text or missing `cover.jpg`. Docs explicitly clarify that MCP-native mode sends returned content to the user's connected MCP client model (which may be a cloud model).

## Risks / Trade-offs

- **[Risk] Rule-based US address parsing handles fewer messy edge cases than a trained CRF (`usaddress`) or `libpostal`** → Mitigation: Rule-based mode covers standard USPS Pub 28 patterns cleanly and abstains on ambiguity; users who want fuzzy layout understanding on messy envelopes use BYOM (`--mode llm --vision` or MCP-native `mail_extract`), after which the deterministic normalizer canonicalizes and validates the output.
- **[Risk] CI runs without `[extract]` by default, which could leave `[extract]` branches uncovered** → Mitigation: Add a CI matrix leg installing `--extra extract`, combine coverage across core-only and extras runs, and enforce `--fail-under=100` + `-W error`.
- **[Risk] Untrusted letter text could attempt prompt injection against an MCP agent or BYOM LLM** → Mitigation: Prompt framing isolates untrusted evidence, `save_mail_extraction` enforces strict Draft 2020-12 `maxLength`/enum schemas, never accepts URL/destination params, and never triggers billable/destructive mailbox tools.

## Migration Plan

1. Rebase onto `main` after `qualify-package-and-branding` (Phase 1) merges so `$id`s use `thoughtpunch/postscanmail-mcp`.
2. Ship additive schemas, `normalize.py`, `extractions` table, `extract.py`, CLI/MCP tools, slash command/skill updates, and CI extras coverage leg.
3. Existing archives upgrade transparently on first open (`CREATE TABLE IF NOT EXISTS extractions`); unextracted items omit `extraction` and remain 100% compatible with existing tools and consumers.
4. **Rollback**: Removing `<data_dir>/extractions/` and ignoring the `extractions` table leaves `meta.json`, `scan.pdf`, `cover.jpg`, `text.txt`, and provider sync completely intact.
