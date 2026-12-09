# Spec Delta

## Purpose

Defines observable package naming, canonical repository and schema identifiers, unofficial protocol and documentation disclosures, and upgrade compatibility guarantees for the unofficial PostScan Mail CLI and MCP server.

## ADDED Requirements

### Requirement: Qualified public package names and clean packaging manifests
Published Python and TypeScript package manifests MUST use qualified descriptive names instead of the bare mark `postscanmail`, carry explicit `Unofficial` descriptions, and include required license and version metadata.

#### Scenario: Python distribution metadata uses qualified package name
- **WHEN** the Python package is built as a wheel and inspected
- **THEN** the distribution name SHALL be `postscanmail-mcp`, its summary SHALL contain `Unofficial`, and `psm --version` SHALL report the single-source package version without error

#### Scenario: TypeScript manifest uses scoped qualified name and includes LICENSE
- **WHEN** `ts/package.json` is packed via `npm pack --dry-run` and inspected
- **THEN** the package name SHALL be `@thoughtpunch/postscanmail-mcp`, its description SHALL begin with `Unofficial`, `LICENSE` and `dist/` entrypoints SHALL be included in the tarball, `"private": true` SHALL guard against accidental publication until scope control is verified, and `ts/src/mcp.ts` SHALL report the manifest version

### Requirement: Qualified repository URLs and offline schema-ID compatibility
Canonical public repository links and exported JSON Schema `$id` values MUST reference `thoughtpunch/postscanmail-mcp`, while local schema tooling MUST retain backward-compatible offline resolution for legacy `thoughtpunch/postscanmail` `$id` URIs.

#### Scenario: Tracked public files contain no stale canonical repository URLs
- **WHEN** tracked public files (`README.md`, `docs/`, `examples/`, `pyproject.toml`, `src/`, `schemas/`, `ts/`, `CODE_OF_CONDUCT.md`, `robots.txt`, `.claude/`, `.agents/`) are scanned for `thoughtpunch/postscanmail(?!-mcp)`
- **THEN** zero canonical references to the unqualified repository URL SHALL remain outside explicitly allowlisted historical changelog entries

#### Scenario: Exported schemas use canonical base ID and resolve legacy IDs offline
- **WHEN** exported `schemas/*.schema.json` files are loaded with networking disabled
- **THEN** every schema `$id` SHALL use `https://raw.githubusercontent.com/thoughtpunch/postscanmail-mcp/main/schemas/...`, existing short aliases (`bundle`, `all`, `postscanmail`) SHALL continue working, and local offline schema resolution SHALL map legacy `thoughtpunch/postscanmail` `$id` URIs without network calls

### Requirement: Explicit unofficial identity across README, banner, and MCP metadata
The README, hero banner asset, and MCP server metadata MUST present the project as an unofficial, unaffiliated integration while preserving the documented MCP client registration alias `postscanmail`.

#### Scenario: MCP initialize response advertises unofficial identity and canonical URL
- **WHEN** an MCP client sends `initialize` to `postscanmail-mcp`
- **THEN** `serverInfo.title` SHALL be `"Unofficial MCP Server for PostScan Mail"`, `website_url` SHALL point to `https://github.com/thoughtpunch/postscanmail-mcp`, `instructions` SHALL use platform-neutral sync wording, and `tools/list` SHALL expose the full archive toolset

#### Scenario: README and slash commands stay consistent with client registration alias
- **WHEN** a user follows README or `examples/mcp/` setup instructions alongside `.claude/commands/*.md`
- **THEN** the README SHALL lead with `# postscanmail-mcp (Unofficial)` and the `[!IMPORTANT]` trademark notice, and all example configs and slash-command `allowed-tools` entries SHALL consistently use the `postscanmail` client alias

### Requirement: Archive preservation and documented upgrade path for existing installs
Renaming public packages MUST preserve existing local archives, environment variables, and in-place checkouts, and MUST document exact upgrade steps for global `uv tool` installs, moved checkouts, and Python-vs-TypeScript binary disambiguation.

#### Scenario: Existing local archive and in-place checkout continue working unchanged
- **WHEN** an existing user upgrades an in-place checkout without moving their directory or changing `.env`
- **THEN** default data directory (`~/Documents/postscanmail`), remote cache (`~/.cache/postscanmail`), environment variable names (`POSTSCANMAIL_API_KEY`, `PSM_API_KEY`, `PSM_DATA_DIR`, `MAIL_STORAGE_PATH`), launchd label (`co.thoughtpunch.postscanmail.sync`), and existing MCP configs SHALL continue operating without data migration

#### Scenario: Upgrade documentation covers global tool migration and binary disambiguation
- **WHEN** a user consults upgrade documentation after the package rename
- **THEN** docs SHALL provide explicit commands to uninstall any prior `uv tool` install of `postscanmail`, re-run `psm schedule install` if the checkout directory is moved, and use runtime-qualified commands (`uvx --from postscanmail-mcp` vs `npx @thoughtpunch/postscanmail-mcp`) so PATH collisions cannot silently launch the API-only TS server
