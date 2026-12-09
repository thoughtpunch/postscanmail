# Standards-Based Address & Document Extraction (BYOM)

PostScan Mail's live API returns only minimal, unstandardized metadata (`sender_name` is missing or `"Unknown"` on ~13% of items, and `uploaded_from_address` includes only `city`, `state`, and `postal_code`). `postscanmail` solves this with **zero bundled ML/CRF/LLM model weights** and two opt-in Bring-Your-Own-Model (BYOM) extraction paths plus an offline deterministic rule-based baseline.

## 1. Standards & 4-Layer Schema (`MailExtraction` & `PostalAddress`)

- **RFC 9553 / RFC 9982 (JSContact 2.0)** + **USPS Publication 28** (`schemas/postal-address.schema.json`): Strict JSContact `Address` under `jscontact` (no unprefixed vendor keys inside `jscontact`) alongside a sibling `usps_pub28` object that explicitly distinguishes Private Mailboxes (`pmb`) from `po_box`.
- **USPS DMM orthogonal enums** (`schemas/mail-extraction.schema.json`): Separate nullable fields for `processing_category`, `service_class`, `packaging`, `postage_payment`, `extra_services`, `endorsements`, `postmark_date`, and `tracking_numbers`.
- **Four-layer separation + provenance**:
  1. `observed`: verbatim raw text from the envelope or scan (never overwritten).
  2. `normalized`: JSContact 2.0 / USPS Pub 28 addresses and DMM postal markings.
  3. `resolved`: canonical sender entity matched from optional `<data_dir>/senders.json` (abstains on ties or scores below threshold).
  4. `document`: printed date, due dates, `{amount, currency}` obligations, and document type.
  - Top-level `provenance` (`ingested_at`, `method`, `source_revision`, `normalizer_version`, `reported_model`) plus per-field `field_provenance` (`source`, `evidence_ref`, `confidence`).

## 2. Two Universal BYOM Extraction Paths

### Path A: MCP-Native BYOM (Claude, Codex, Antigravity, Hermes, Cursor — Zero Extra API Keys)

Your already-connected multimodal agent inspects the item and saves structured JSON back:

1. Run `/mail-extract <mail_id>` (or invoke MCP prompt `mail_extract(mail_id)`).
2. The agent calls `read_mail` + `view_mail_cover` + `get_schema("mail-extraction")`.
3. The agent calls `save_mail_extraction(mail_id, extraction)`. The server validates Draft 2020-12 compliance offline, applies deterministic USPS Pub 28 / canonical-sender normalization, stamps authoritative `provenance`, writes `<data_dir>/extractions/<mail_id>.json` atomically, and updates SQLite + `items_fts`.

> **Privacy note:** The MCP server makes zero outbound LLM calls itself; MCP-native mode returns mail text/images to your connected MCP client's model (which may be local or cloud depending on your client).

### Path B: Headless CLI (`psm extract`)

- **Offline deterministic baseline (default — zero network calls)**:
  ```sh
  psm extract 108053
  psm extract --all-missing --max-items 50
  ```
- **Opt-in OpenAI-compatible HTTP BYOM** (works with Ollama, LM Studio, llama.cpp, vLLM, OpenRouter, LiteLLM, OpenAI):
  ```sh
  export PSM_LLM_BASE_URL=http://127.0.0.1:11434/v1
  export PSM_LLM_MODEL=qwen2.5vl:7b
  # Optional for remote HTTPS APIs: export PSM_LLM_API_KEY=...
  psm extract 108053 --mode llm --vision
  ```

### Security & Storage Invariants

- **Never auto-runs on `psm sync`**: `psm sync` and bare `psm extract` make zero outbound LLM HTTP calls.
- **Process-env-only URLs & hardened HTTP**: `PSM_LLM_BASE_URL` and `PSM_LLM_INSECURE_HOSTS` are ignored in `.env` files (`load_dotenv()` uses an explicit key allowlist and refuses any `.env` inside `data_dir`). The BYOM client sets `trust_env=False`, `follow_redirects=False`, enforces HTTPS except literal loopback or `PSM_LLM_INSECURE_HOSTS`, and caps streamed responses at 2 MiB.
- **Durable & non-destructive**: Stored in `<data_dir>/extractions/<mail_id>.json` (survives sender/month folder moves in `mail/`, never mutates `meta.json` or `items.raw`, rebuilds cleanly via `psm reindex`, and mirrors automatically to `ftp`/`webdav`/`s3` backends).
