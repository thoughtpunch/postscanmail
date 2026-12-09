# Proposal

## Why

The project currently uses the bare third-party trademark `postscanmail` as its GitHub repository name, PyPI package name, npm package name, README H1, and hero banner wordmark. Before socializing the project on curated directories (`awesome-hermes`, `awesome-mail`, `awesome-mcp-servers`) or publishing to PyPI/npm, qualifying the public naming and branding (Option B: `postscanmail-mcp`) reduces namespace-conflict risk while preserving discoverability for PostScan Mail users.

**Rollout order:** This change is **Phase 1 of 3** and lands independently before `standards-based-byom-extraction` (Phase 2) and `optional-docker-containerization` (Phase 3), establishing the canonical repository URL (`thoughtpunch/postscanmail-mcp`) and `SCHEMA_BASE_ID` that downstream specs consume.

## Prior Art & Alternatives Considered

- **Option A (Distinct brand name, e.g. `paperbox` / `snailvault`)**: Lowest trademark exposure and best fit if multi-provider virtual mailbox support is added later, but drops direct "PostScan Mail" search discovery and requires a larger rename. Deferred unless the project expands beyond PostScan Mail.
- **Option B (`postscanmail-mcp` + `@thoughtpunch/postscanmail-mcp`) — Chosen**: Standard community MCP/CLI qualification pattern (used across `awesome-mcp-servers`), avoids squatting bare `postscanmail` on PyPI/npm, and minimizes churn while keeping existing local archives intact.
- **Option C (Keep bare `postscanmail`)**: Rejected before public registry publication and awesome-list promotion because bare vendor package names are the most common trigger for registry/trademark disputes.

## What Changes

- **Qualified public project & repository identity**: Target `thoughtpunch/postscanmail-mcp` as the canonical GitHub repository name (relying on GitHub's redirect from `thoughtpunch/postscanmail`, never re-creating the old repo) and update README, docs, badges, `CODE_OF_CONDUCT.md`, `robots.txt`, and `SCHEMA_BASE_ID`.
- **Qualified registry package names**:
  - Change Python distribution name in `pyproject.toml` from `postscanmail` to `postscanmail-mcp` and source CLI `--version` from a single canonical package version (keeping internal Python import package `src/postscanmail` and console scripts `psm`, `postscanmail-mcp`).
  - Change TypeScript package name in `ts/package.json` from `postscanmail` to `@thoughtpunch/postscanmail-mcp`, prepend `"Unofficial "` to its description, include `"LICENSE"` in `"files"`, set `"private": true` until `@thoughtpunch` scope ownership is verified before publish, and read version from `package.json` in `ts/src/mcp.ts` rather than hardcoding `"0.1.0"`.
- **Clear unofficial visual & protocol identity**:
  - Replace `assets/header.png` so the hero banner displays `postscanmail-mcp` with a visible `UNOFFICIAL` qualifier rather than a bare `postscanmail` wordmark.
  - Update MCP server metadata (`title="Unofficial MCP Server for PostScan Mail"`, `website_url`, platform-neutral `instructions`) while keeping `postscanmail` as the documented MCP client registration alias so `.claude/commands/*.md` (`mcp__postscanmail__*`) keep working.
- **Archive compatibility + documented upgrade path for existing installs**:
  - Local archive paths (`~/Documents/postscanmail`, `~/.cache/postscanmail`), environment variables (`POSTSCANMAIL_API_KEY`, `PSM_API_KEY`, `PSM_DATA_DIR`, `MAIL_STORAGE_PATH`), and the `co.thoughtpunch.postscanmail.sync` launchd label remain unchanged.
  - **Upgrade note (breaking only for global tool / moved-clone setups)**: Document uninstalling any prior `uv tool install` of `postscanmail` before installing `postscanmail-mcp`, keeping existing local checkout paths (or re-running `psm schedule install` and updating MCP configs if a user moves their clone), and using runtime-qualified invocations (`uvx --from postscanmail-mcp` vs `npx @thoughtpunch/postscanmail-mcp`) to avoid PATH collisions between the full Python archive CLI/MCP and the API-only TypeScript companion.

## Capabilities

### New Capabilities
- `package-and-brand-qualification`: Observable requirements for qualified package manifests, canonical repository and schema identifiers, unofficial protocol/documentation disclosures, offline schema-ID compatibility, and documented upgrade behavior.

### Modified Capabilities
<!-- No existing specs in openspec/specs/ yet -->

## Impact

- **Packaging & metadata**: `pyproject.toml`, `uv.lock`, `ts/package.json`, `ts/src/mcp.ts`, `src/postscanmail/__init__.py`, `src/postscanmail/cli.py`, `src/postscanmail/mcp_server.py`, `src/postscanmail/schemas.py`, `schemas/*.schema.json`.
- **Visual & public documentation surfaces**: `assets/header.png`, `README.md`, `CHANGELOG.md`, `ROADMAP.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `robots.txt`, `docs/*.md`, `examples/mcp/*`, `.claude/commands/*`, `.agents/skills/*`.
- **Tests**: `tests/test_cli.py`, `tests/test_mcp_server.py`, `tests/test_schemas.py`, `ts/test.mjs`.
- **Owner-controlled external actions (tracked outside automated tests)**: GitHub repository rename, verifying PyPI/npm namespace ownership before publication, trademark review if needed, and external awesome-list PRs.
