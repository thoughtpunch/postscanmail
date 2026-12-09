# Tasks

## 1. Standards-Based Draft 2020-12 Schemas & Offline Validation

- [ ] 1.1 Declare `jsonschema>=4.23` directly in `pyproject.toml`, add `POSTAL_ADDRESS_SCHEMA` (strict RFC 9553/9982 `jscontact` + sibling `usps_pub28` distinguishing `pmb` and `po_box`) and `MAIL_EXTRACTION_SCHEMA` (versioned USPS DMM enums, 4-layer `observed`/`normalized`/`resolved`/`document`, unified `provenance` + per-field `field_provenance`, string `maxLength`, `{amount, currency}`) to `src/postscanmail/schemas.py`, wire optional `extraction` into `PHYSICAL_MAIL_SCHEMA` (omitted when absent), and build an offline `referencing.Registry` resolving both canonical and legacy `$id`s; regenerate `schemas/*.schema.json` and verify `tests/test_schemas.py` tests standalone/bundled offline validation, US PMB/international fixtures, and closed-schema backward compatibility.
- [ ] 1.2 Document standards mappings, deviations, and privacy boundaries (server egress vs. MCP client model) in `docs/SCHEMAS.md` and `docs/EXTRACTION.md`; verify `uv run psm schema list` and `uv run psm schema show mail-extraction` pass.

## 2. Zero-Model Deterministic Normalizer

- [ ] 2.1 Implement `src/postscanmail/normalize.py` with rule-based USPS Pub 28 address standardization, DMM synonym mapping, strict RFC 3339 date normalization (pinned `RELATIVE_BASE` + `STRICT_PARSING=True`), exact decimal+currency formatting, and `<data_dir>/senders.json` canonical sender matching (with tie/threshold abstention); add optional `[extract]` extra (`rapidfuzz>=3.9`, `dateparser>=1.2`, zero ML/CRF models) in `pyproject.toml` and verify `tests/test_normalize.py` achieves 100% coverage in both core-only and `--extra extract` environments.

## 3. Durable Persistence, Locking, Search & Remote Mirroring

- [ ] 3.1 Add SQLite `extractions` table, `canonical_sender`/`document_type` indexing inside `items_fts` (preserved by `reindex_fts`), structured query filters (`canonical_sender`, `document_type`, `printed_after`, `printed_before`), and embedded `extraction` projection in `mail_item_document()`; verify `tests/test_store.py` and `tests/test_schemas.py` test positive extracted-item lookups and legacy unextracted items.
- [ ] 3.2 Implement `<data_dir>/extractions/<mail_id>.json` atomic storage (`prefix=".tmp-"` + `fsync` + `replace`, stale `.tmp-*` cleanup, bounded-wait `.sync.lock`, `O_NOFOLLOW` item-bound containment), fix `sync.py`'s `_write_text` to use `prefix=".tmp-"`, update `psm reindex` to acquire `.sync.lock` and validate/ingest extractions for ALL items, and track dirty extraction digests for remote mirroring (`ftp`/`webdav`/`s3`) across `psm sync`, `psm sync --changed-only`, and `psm storage push`; verify `tests/test_archive_sync.py` and `tests/test_storage.py` test folder moves across sender/month updates, post-mirror saves, symlink rejection, concurrent locks, and DB rebuild from disk.

## 4. Hardened BYOM Config, HTTP Client, CLI & MCP

- [ ] 4.1 Switch `load_dotenv()` in `src/postscanmail/config.py` (and mirror in `ts/src/client.ts`) to an explicit key allowlist rejecting URL/proxy/CA/insecure-host overrides and refusing any dotenv inside `data_dir`, add process-env-only `PSM_LLM_BASE_URL` and `PSM_LLM_INSECURE_HOSTS` resolution, and update `.env.example`; verify `tests/test_config.py` and `ts/test.mjs` test allowlist enforcement, proxy/CA blocking, and data-dir dotenv refusal.
- [ ] 4.2 Implement `src/postscanmail/extract.py` with default offline `--mode deterministic` and explicit `--mode llm` (plus `--vision`) OpenAI-compatible `httpx.Client(trust_env=False, follow_redirects=False)` client enforcing exact loopback/allowlist host checks, streamed 2 MiB response cap, input byte caps, pre- and post-normalization validation, and sanitized error reporting; verify mocked `httpx.MockTransport` tests in `tests/test_extract.py` prove zero requests on rejected URLs/deterministic mode, zero redirect-target requests on 3xx, and zero leaked secrets/excerpts in errors.
- [ ] 4.3 Add `psm extract` in `src/postscanmail/cli.py`, add MCP `save_mail_extraction`, `get_mail_extraction`, and prompt `mail_extract` in `src/postscanmail/mcp_server.py` (server-stamped provenance, pre-Store validation, overwrite protection, truncation notice), add `.claude/commands/mail-extract.md`, update `.agents/skills/postscanmail/SKILL.md`, `docs/MCP.md`, `README.md`, `CLAUDE.md`, and `tests/test_mcp_server.py` (25 → 27 tools, 4 → 5 prompts, annotations, save/get E2E round-trip, rejected write touching zero files).

## 5. CI Extras Coverage & Integration Verification

- [ ] 5.1 Add a `--extra extract` test leg with `coverage combine` to `.github/workflows/ci.yml`, run full offline Python tests (`--fail-under=100` and `python -W error`) plus `cd ts && npm test`, and update `CHANGELOG.md` under `## [Unreleased]`; verify 100% statement coverage across both core-only and extras installations with zero warnings.

## Workflow follow-up

- Archive the change (`openspec archive standards-based-byom-extraction`) once merged to `main`.
