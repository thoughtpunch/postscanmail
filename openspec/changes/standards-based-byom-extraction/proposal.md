# Proposal

## Why

The PostScan Mail Account Docs v2 API returns minimal, unstandardized metadata: `sender_name` is a flat, inconsistent string (missing or `"Unknown"` on ~13% of real archived items) with no return address, `assigned_user` is a flat account-holder string, and `uploaded_from_address` contains only `{city, state, postal_code}` with no street line, PMB/suite, or country. Downstream extraction and standards-based schemas are required so humans and AI agents can retrieve clean, standardized sender, recipient, postal, and document data without bundling ML models or mutating raw provider evidence.

**Rollout order:** This change is **Phase 2 of 3**. It consumes the canonical `SCHEMA_BASE_ID` (`https://raw.githubusercontent.com/thoughtpunch/postscanmail-mcp/main/schemas`) established by `qualify-package-and-branding` (Phase 1) and supplies the `psm extract` CLI and `PSM_LLM_*` settings referenced by `optional-docker-containerization` (Phase 3).

## Prior Art, Reuse & License Comparison

- **Address & postal standards**: Adopts **RFC 9553 / RFC 9982 (JSContact 2.0)** (no 500+★ OSS library exists; modeled directly in Draft 2020-12 JSON Schema), **USPS Publication 28** (explicit `PMB` vs `PO BOX`), and **USPS DMM** orthogonal enums.
- **Deterministic normalization libraries evaluated**:
  - `openvenues/libpostal` (4.9k★, MIT): Best international normalizer, rejected as a repo dep due to C compilation and ~2 GB statistical model.
  - `datamade/usaddress` (1.6k★, MIT) & `datamade/probablepeople` (624★, MIT): Rejected because both package trained `.crfsuite` ML models (violating the zero-bundled-ML-model invariant) and `probablepeople` pulls `DoubleMetaphone` (Artistic License).
  - **Chosen**: Rule-based USPS Publication 28 / regex / table normalizer in stdlib Python (zero ML/CRF models, 100% MIT) plus optional `[extract]` pure-MIT/BSD helpers: `rapidfuzz` (4.2k★, MIT, active) for canonical sender fuzzy matching and `dateparser` (2.8k★, BSD-3, active) pinned to deterministic `RELATIVE_BASE` + `STRICT_PARSING=True`.
- **Schema validation**: Promote `jsonschema` (5.0k★, MIT, active; already a transitive dependency via `mcp`, backed by `rpds-py` wheels) to a direct runtime dependency with offline `referencing.Registry` resolution.
- **BYOM inference**: Plain `httpx` OpenAI-compatible `/chat/completions` client (zero vendor SDKs like `openai`/`anthropic`/`litellm`) plus MCP-native `save_mail_extraction` for the user's already-connected agent.

## What Changes

- **Standards-based Draft 2020-12 schemas (`schemas/`, `src/postscanmail/schemas.py`)**:
  - Add `PostalAddress` wrapping strict RFC 9553/9982 JSContact 2.0 `Address` alongside a sibling `usps_pub28` object (distinguishing `pmb` from `po_box`), and `MailExtraction` with orthogonal USPS DMM enums, 4-layer separation (`observed`, `normalized`, `resolved`, `document`), top-level `provenance` + per-field `field_provenance`, and string `maxLength` bounds.
  - Add optional `extraction` property to `PhysicalMailItem` (omitted when absent so legacy closed-schema validators remain 100% valid) and offline `referencing.Registry` validation supporting both canonical and legacy `$id`s.
- **Zero-ML deterministic normalizer (`src/postscanmail/normalize.py`)**:
  - 100% rule-based USPS Pub 28 standardization, explicit `<data_dir>/senders.json` alias resolution with tie-abstention, deterministic RFC 3339 date parsing, and exact decimal-string + ISO 4217 currency normalization. Zero bundled ML/CRF/LLM weights in core or `[extract]`.
- **Bring-Your-Own-Model (BYOM) extraction (`src/postscanmail/extract.py`, CLI, MCP)**:
  - **MCP-native BYOM**: Add `save_mail_extraction`, `get_mail_extraction`, prompt `mail_extract`, `/mail-extract` slash command, and narrow skill guidance. Server authoritatively stamps `provenance.method="mcp_agent"`, `ingested_at`, and `source_revision`; never accepts base URLs or model overrides from MCP tools.
  - **Opt-in OpenAI-compatible HTTP BYOM**: Add `psm extract` defaulting to offline `--mode deterministic`; require explicit `--mode llm` for every network call and `--vision` for `cover.jpg`. Switch `load_dotenv()` to an explicit key allowlist rejecting URL/proxy/CA/insecure-host overrides and any dotenv inside `data_dir`; enforce `trust_env=False`, `follow_redirects=False`, HTTPS-only except exact loopback or `PSM_LLM_INSECURE_HOSTS`, streamed byte caps, and error redaction.
- **Durable `mail_id`-keyed persistence, locking, searchability & remote mirroring**:
  - Persist extractions at `<data_dir>/extractions/<mail_id>.json` (immune to `mail/` folder moves when `sender_name` or `received_at` changes) via hidden atomic temp files (`prefix=".tmp-"`), bounded-wait `.sync.lock` held only around final writes (never during LLM calls), `O_NOFOLLOW` item-bound containment, SQLite `extractions` table + `items_fts` indexing, full `psm reindex` ingestion, and dirty-extraction remote mirror tracking across `ftp`/`webdav`/`s3`.

## Capabilities

### New Capabilities
- `postal-address-schemas`: Standards-based Draft 2020-12 JSON Schemas (JSContact 2.0, USPS Pub 28, USPS DMM enums, 4-layer separation, top-level and per-field provenance) and zero-model deterministic normalization.
- `byom-mail-extraction`: Opt-in Bring-Your-Own-Model extraction via MCP-native tools and hardened OpenAI-compatible HTTP endpoints, with `mail_id`-keyed atomic persistence, SQLite/FTS search integration, and remote storage mirroring.

### Modified Capabilities
<!-- No existing specs in openspec/specs/ yet -->

## Impact

- **New modules**: `src/postscanmail/normalize.py`, `src/postscanmail/extract.py`.
- **Modified modules**: `src/postscanmail/schemas.py`, `src/postscanmail/store.py`, `src/postscanmail/sync.py`, `src/postscanmail/storage.py`, `src/postscanmail/config.py`, `src/postscanmail/cli.py`, `src/postscanmail/mcp_server.py`, `ts/src/client.ts` (mirroring dotenv URL/proxy allowlist rule).
- **Schemas, skills, CI & docs**: `schemas/*.schema.json`, `.claude/commands/mail-extract.md`, `.agents/skills/postscanmail/SKILL.md`, `.github/workflows/ci.yml` (adding `--extra extract` coverage leg), `docs/SCHEMAS.md`, `docs/EXTRACTION.md`, `docs/MCP.md`, `README.md`, `CLAUDE.md`, `.env.example`, `CHANGELOG.md`.
- **Dependencies**: Direct `jsonschema>=4.23` (already transitive via `mcp`) and optional `[extract]` (`rapidfuzz>=3.9`, `dateparser>=1.2`); zero ML/CRF/LLM weights and zero vendor LLM SDKs.
