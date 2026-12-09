# Spec Delta

## Purpose

Defines standards-based Draft 2020-12 JSON Schemas, offline validation, and zero-model deterministic normalization for physical mail addresses, parties, postal markings, document semantics, and provenance.

## ADDED Requirements

### Requirement: JSContact 2.0 and USPS Publication 28 postal address wrapper schema
The system SHALL define a Draft 2020-12 `PostalAddress` schema placing a strict RFC 9553 / RFC 9982 (JSContact 2.0) `Address` under `jscontact` (no unprefixed vendor keys inside `jscontact`) alongside an optional sibling `usps_pub28` object distinguishing `pmb` from `po_box`.

#### Scenario: Standard US address with PMB validates without breaking JSContact conformance
- **WHEN** a US address containing street components, `PMB 300`, city, state, and ZIP+4 is normalized
- **THEN** `jscontact` SHALL contain valid RFC 9553/9982 `@type: "Address"`, `countryCode: "US"`, `full`, and `components[]` without unprefixed vendor keys, and `usps_pub28.pmb` SHALL be populated separately from `usps_pub28.po_box`

#### Scenario: Non-US international address validates cleanly
- **WHEN** a non-US address with `countryCode` other than `"US"` is validated
- **THEN** `PostalAddress` SHALL accept `jscontact` with international `components` and allow `usps_pub28` to be omitted or `null`

### Requirement: Orthogonal versioned USPS DMM postal vocabularies
The system SHALL model observable envelope markings using a versioned local profile of separate nullable USPS Domestic Mail Manual (DMM) fields (`processing_category`, `service_class`, `packaging`, `postage_payment`, `extra_services`, `endorsements`, `postmark_date`, `tracking_numbers`) and map common synonyms prior to validation.

#### Scenario: Certified First-Class window envelope letter validates orthogonally
- **WHEN** an extraction records a First-Class Certified Mail letter in a window envelope with `Return Service Requested`
- **THEN** `postal.processing_category` (`"letter"`), `postal.service_class` (`"first_class_mail"`), `postal.packaging` (`"window_envelope"`), `postal.extra_services` (`["certified_mail"]`), and `postal.endorsements` (`["return_service_requested"]`) SHALL validate simultaneously

#### Scenario: Unobservable postal fields remain null and unknown markings do not fabricate values
- **WHEN** an envelope scan does not display postage type or service class
- **THEN** omitted or `null` postal fields SHALL validate cleanly without synthetic defaults

### Requirement: Four-layer separation with unified top-level and per-field provenance
`MailExtraction` MUST separate `observed`, `normalized`, `resolved`, and `document` layers with string `maxLength` bounds, exact monetary objects (`{amount, currency}`), a top-level `provenance` block (`ingested_at`, `method`, `source_revision`, `normalizer_version`, optional `reported_model`), and per-field `field_provenance` entries (`source`, `evidence_ref`, bounded `confidence`).

#### Scenario: Mixed-source extraction records distinct per-field provenance
- **WHEN** a document combines an OCR-observed monetary amount (`{"amount": "142.50", "currency": "USD"}`), an LLM-inferred due date, and a fuzzy-matched canonical sender
- **THEN** `observed` SHALL preserve verbatim raw text, `field_provenance` SHALL map each field path to its own `source`, `evidence_ref`, and `confidence` in `[0.0, 1.0]`, and `provenance` SHALL record ingestion method, timestamp, and source revision

#### Scenario: Schema rejects missing provenance, invalid confidence, or oversized strings
- **WHEN** a `MailExtraction` payload omits required `provenance` fields, supplies `confidence` outside `[0.0, 1.0]`, or exceeds string `maxLength` bounds
- **THEN** Draft 2020-12 validation SHALL reject the payload with safe field-path errors

### Requirement: Zero-model deterministic normalization and canonical sender resolution
Normalization MUST ship zero bundled ML, CRF, or LLM model weights and SHALL deterministically normalize USPS Pub 28 components, RFC 3339 dates (pinned to an explicit reference date and strict parsing), and canonical sender aliases from `<data_dir>/senders.json` while abstaining on ties or low-confidence matches.

#### Scenario: Rule-based US address and strict date normalization run offline with zero ML weights
- **WHEN** raw US address strings and unambiguous dates (e.g. `"November 4, 2026"`) are normalized offline
- **THEN** the normalizer SHALL emit USPS Pub 28 standardized components and RFC 3339 `YYYY-MM-DD` dates identically in core-only and `[extract]` installs, leaving ambiguous numeric or unanchored relative dates unresolved

#### Scenario: Canonical sender matching links unique alias matches and abstains on ambiguity
- **WHEN** a raw sender string is matched against `<data_dir>/senders.json` at the configured threshold (`0.90` default)
- **THEN** a unique match at or above threshold SHALL populate `resolved.sender` (preserving verbatim `observed` text), while ties or scores below threshold SHALL remain unresolved (`null`)

### Requirement: Offline schema catalog validation and backward-compatible item projection
All Draft 2020-12 schemas MUST resolve `$ref` pointers strictly through a local offline `referencing.Registry` (supporting both canonical and legacy `$id` URIs with zero network calls), and `PhysicalMailItem` projection MUST remain backward compatible for unextracted items.

#### Scenario: Standalone and bundled cross-schema references validate strictly offline
- **WHEN** `mail-extraction.schema.json`, `physical-mail.schema.json`, and `postscanmail.schema.json` are validated with network access disabled
- **THEN** all `$ref` targets and both canonical (`thoughtpunch/postscanmail-mcp`) and legacy (`thoughtpunch/postscanmail`) `$id` URIs SHALL resolve locally without any outbound HTTP call

#### Scenario: Unextracted items omit extraction while extracted items embed validated data
- **WHEN** `psm schema item <mail_id>` or `psm://mail/{mail_id}/schema-doc` projects an item
- **THEN** items without an extraction SHALL omit the `extraction` key (preserving compatibility with legacy closed-schema consumers), and items with an extraction SHALL embed the schema-valid `MailExtraction` object
