# Spec Delta

## Purpose

Defines opt-in Bring-Your-Own-Model (BYOM) extraction via MCP-native persistence and hardened OpenAI-compatible HTTP endpoints, with durable mail_id-keyed storage, search integration, and remote mirroring.

## ADDED Requirements

### Requirement: Zero bundled ML models and explicit per-invocation LLM opt-in
The system MUST NOT bundle ML/CRF/LLM model weights or vendor LLM SDKs, MUST default `psm extract` to offline `--mode deterministic`, and MUST NEVER make server-side outbound LLM HTTP calls unless the user explicitly configures `PSM_LLM_BASE_URL` and `PSM_LLM_MODEL` and passes `--mode llm` (plus `--vision` for images).

#### Scenario: Bare psm extract, sync, and archive reads make zero outbound LLM requests
- **WHEN** a user runs `psm sync`, `psm audit`, `psm extract <mail_id>`, or `psm extract --all-missing` even while `PSM_LLM_BASE_URL` and `PSM_LLM_MODEL` are set
- **THEN** the server SHALL make zero outbound HTTP requests to any LLM endpoint

#### Scenario: Explicit LLM mode fails clearly when BYOM configuration is missing
- **WHEN** a user runs `psm extract <mail_id> --mode llm` without `PSM_LLM_BASE_URL` and `PSM_LLM_MODEL` set in process environment
- **THEN** the CLI SHALL exit non-zero with an actionable message naming both CLI env vars and MCP-native extraction

### Requirement: Allowlisted dotenv loading and hardened BYOM HTTP egress
`load_dotenv()` MUST use an explicit key allowlist (rejecting URL, proxy, CA, and insecure-host overrides) and MUST refuse any dotenv file resolving inside `data_dir`. The BYOM HTTP client MUST set `trust_env=False` and `follow_redirects=False`, reject non-HTTPS non-loopback hosts unless explicitly listed in `PSM_LLM_INSECURE_HOSTS`, bound streamed response bytes, and redact sensitive details from errors and logs.

#### Scenario: Dotenv files cannot hijack URLs, proxies, CA roots, or data-dir config
- **WHEN** a `.env` file sets `PSM_LLM_BASE_URL`, `PSM_BASE_URL`, `PSM_LLM_INSECURE_HOSTS`, `HTTPS_PROXY`, `ALL_PROXY`, or `SSL_CERT_FILE`, or resides inside `data_dir`
- **THEN** `load_dotenv()` SHALL ignore all disallowed keys and refuse any file inside `data_dir`, leaving ambient proxy/CA env vars ignored by the BYOM client (`trust_env=False`)

#### Scenario: Non-loopback plaintext HTTP and malformed URLs are rejected before any request
- **WHEN** `PSM_LLM_BASE_URL` contains credentials, query/fragment, non-`http`/`https` scheme, or plaintext `http://` for a host that is neither exact loopback (`localhost`, `127.0.0.1`, `::1`, `::ffff:127.0.0.1`; rejecting `0.0.0.0`, `127.1`, `localhost.evil.com`, `127.0.0.1.nip.io`) nor listed in `PSM_LLM_INSECURE_HOSTS`
- **THEN** the client SHALL fail before opening a connection (zero HTTP requests sent)

#### Scenario: HTTP redirects are never followed and oversized responses are bounded
- **WHEN** a configured BYOM endpoint responds with a 3xx redirect or a response stream exceeding the 2 MiB byte cap
- **THEN** the client SHALL send at most one request to the configured origin, zero requests to any redirect target, abort oversized streams without buffering unbounded memory, and surface a sanitized error containing no credentials, URLs, or response body excerpts

### Requirement: MCP-native BYOM persistence with authoritative server provenance
The MCP server SHALL expose `save_mail_extraction(mail_id, extraction, overwrite=False)`, `get_mail_extraction(mail_id)`, and prompt `mail_extract(mail_id)` with explicit read/write tool annotations, server-stamped provenance, overwrite protection, and zero model/URL override parameters.

#### Scenario: Valid MCP extraction write stamps server provenance and normalizes before persisting
- **WHEN** an MCP client calls `save_mail_extraction(mail_id, extraction)` for an existing item
- **THEN** the server SHALL validate input, apply deterministic normalization, stamp `provenance.method="mcp_agent"`, `ingested_at`, and current `source_revision`, re-validate the normalized output, atomically write `<data_dir>/extractions/<mail_id>.json`, update SQLite and `items_fts`, and return the saved document

#### Scenario: Rejected MCP write creates zero files and protects existing extractions
- **WHEN** `save_mail_extraction` receives an invalid `mail_id`, schema-invalid payload, or an existing item with `overwrite=False`
- **THEN** validation SHALL run before creating any directory or opening `index.db`, zero filesystem mutations SHALL occur, and existing extractions SHALL remain untouched unless `overwrite=True` is explicitly passed

#### Scenario: Mail extraction prompt scopes authority and discloses truncation
- **WHEN** a client requests prompt `mail_extract(mail_id)`
- **THEN** the prompt SHALL scope actions strictly to the selected `mail_id` and extraction tools, instruct treating OCR/images as untrusted evidence only, and note when `read_mail` text was truncated or `cover.jpg` is missing

### Requirement: Durable mail_id-keyed persistence, lock safety, search, and remote mirroring
Extractions MUST be stored at `<data_dir>/extractions/<mail_id>.json` using hidden atomic temp files (`prefix=".tmp-"`), MUST use bounded locking outside LLM inference, MUST enforce item-bound `O_NOFOLLOW` containment, MUST stay searchable in SQLite/FTS across `psm sync` and `psm reindex`, and MUST mirror reliably to remote storage backends.

#### Scenario: Sender rename or month shift during sync never strands extractions
- **WHEN** a provider update changes `sender_name` or `received_at` month so `mail/` moves to a new folder, and `psm sync` or `psm reindex` runs
- **THEN** `<data_dir>/extractions/<mail_id>.json` SHALL remain bound to `mail_id`, `meta.json` and `items.raw` SHALL never be mutated by extraction, and `items_fts` plus `extractions` SHALL retain searchable canonical sender, printed date, and document type

#### Scenario: Reindex validates and restores extractions for all items from disk
- **WHEN** `psm reindex` runs (whether `index.db` is missing or already populated)
- **THEN** `psm reindex` SHALL acquire `.sync.lock`, verify each `extractions/<mail_id>.json` with `lstat`/no-symlink, byte-cap, `mail_id` match, and Draft 2020-12 schema validation, and populate SQLite `extractions` and `items_fts` for every valid item

#### Scenario: Post-sync extraction save triggers remote storage mirroring
- **WHEN** an extraction is saved or overwritten after an item was already mirrored to `ftp://`, `webdav://`, or `s3://`
- **THEN** durable mirror state SHALL mark the item's extraction dirty, subsequent `psm sync`, `psm sync --changed-only`, or `psm storage push` SHALL upload `extractions/<mail_id>.json` (never uploading `.tmp-*` files), and pending state SHALL clear only after upload succeeds
