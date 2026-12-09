# Design

## Context

See `proposal.md` for motivation, prior-art comparison, and Phase 1 rollout order. Today the repository lives at `thoughtpunch/postscanmail` (`v0.1.0`, not yet published to PyPI or npm). Both `pyproject.toml` and `ts/package.json` declare bare `"postscanmail"`, `assets/header.png` renders a standalone `postscanmail` wordmark, `src/postscanmail/__init__.py` and `pyproject.toml` duplicate the version string, `ts/src/mcp.ts` hardcodes `"0.1.0"`, and `ts/package.json` omits `"LICENSE"` from `"files"` and lacks `"private": true`.

## Goals / Non-Goals

**Goals:**
- Replace bare `postscanmail` naming in manifests, canonical URLs, schema `$id`s, MCP metadata, and hero graphic with qualified `postscanmail-mcp` / `@thoughtpunch/postscanmail-mcp`.
- Maintain 100% backward compatibility for local archives (`~/Documents/postscanmail`), `.env` variables, internal Python imports (`src/postscanmail`), and in-place checkouts.
- Maintain 100% Python statement coverage and passing TypeScript tests (including isolated wheel and npm tarball verification).

**Non-Goals:**
- Rebranding to an unrelated product name (Option A).
- Renaming `src/postscanmail/` or changing environment variable prefixes (`POSTSCANMAIL_*`, `PSM_*`).
- Publishing to PyPI or npm inside this PR (handled as an explicit owner-controlled release step after namespace ownership is verified).
- Performing legal trademark clearance via automated tests (tracked separately as an owner checklist item).

## Decisions

### 1. Python distribution name, internal import path, and single-source version
- **Decision**: Rename `[project].name` in `pyproject.toml` to `postscanmail-mcp` while keeping `packages = ["src/postscanmail"]` and console scripts `psm` and `postscanmail-mcp`. Resolve `__version__` in `src/postscanmail/__init__.py` via `importlib.metadata.version("postscanmail-mcp")` (falling back to `"0.0.0+dev"` only if uninstalled) and pass `version=__version__` to `@click.version_option` in `src/postscanmail/cli.py`.
- **Rationale**: Eliminates bare-name squatting on PyPI and removes duplicated version literals across `pyproject.toml` and `__init__.py` while avoiding import churn across 12 modules and 73 tests.
- **Alternative considered**: Renaming `src/postscanmail/` to `src/postscanmail_mcp/`. Rejected due to high internal/user churn with no added namespace benefit.

### 2. Scoped npm package, license inclusion, and binary disambiguation
- **Decision**: Rename `ts/package.json` `"name"` to `"@thoughtpunch/postscanmail-mcp"`, set `"private": true` until `@thoughtpunch` scope ownership is verified, prepend `"Unofficial "` to `"description"`, copy/include `LICENSE` in `ts/package.json` `"files"`, and read `package.json` version dynamically in `ts/src/mcp.ts`. Document runtime-qualified execution (`uvx --from postscanmail-mcp` vs `npx @thoughtpunch/postscanmail-mcp`) because both packages define `psm` and `postscanmail-mcp` bins while the TS server only wraps the remote API.
- **Rationale**: Prevents accidental publication under bare `postscanmail`, ensures MIT license compliance inside npm tarballs, and prevents PATH collisions from silently starting the API-only TS server instead of the full Python archive server.

### 3. MCP server metadata vs. client registration alias
- **Decision**: Keep `postscanmail` as the documented MCP client registration alias across `README.md`, `docs/MCP.md`, `examples/mcp/*`, and `.claude/commands/*.md` (`mcp__postscanmail__*`). Update `MCPServer` metadata in `src/postscanmail/mcp_server.py` to `title="Unofficial MCP Server for PostScan Mail"`, `website_url="https://github.com/thoughtpunch/postscanmail-mcp"`, and platform-neutral `instructions` (removing macOS-only `launchd` phrasing so containerized/Linux setups are accurate too). Keep `serverInfo.name = "postscanmail"` (or document clearly that client tool prefixes come from the client registration alias, not `serverInfo.name`).
- **Rationale**: Preserves zero-breakage compatibility with existing `.claude/commands/*.md` allowlists and user MCP configs while making protocol-level metadata unambiguously unofficial and cross-platform.

### 4. Schema `$id` migration & offline legacy alias resolution
- **Decision**: Update `SCHEMA_BASE_ID` in `src/postscanmail/schemas.py` to `https://raw.githubusercontent.com/thoughtpunch/postscanmail-mcp/main/schemas`, export regenerated `schemas/*.schema.json`, and retain a local `LEGACY_SCHEMA_BASE_ID = "https://raw.githubusercontent.com/thoughtpunch/postscanmail/main/schemas"` mapping in `schemas.py` so local validators resolve both generations offline with zero network calls.
- **Rationale**: Avoids breaking cached consumers holding `v0.1.0` `$id` URIs and prepares the offline schema registry needed by Phase 2 (`standards-based-byom-extraction`).

### 5. Hero banner & repository rename sequencing
- **Decision**: Replace `assets/header.png` with an updated dark-blueprint banner displaying `postscanmail-mcp` and `UNOFFICIAL OPEN-SOURCE CLI • LOCAL OCR ARCHIVE • MCP SERVER`. Rename the GitHub repo immediately after merging the PR (accepting only a brief minutes-long 404 window on raw `$id` URLs between merge and rename) and NEVER re-create a repo named `thoughtpunch/postscanmail` so GitHub redirects remain permanently active.

## Risks / Trade-offs

- **[Risk] PostScan Mail could still object to `postscanmail` as a prefix** → Mitigation: Option A (distinct brand name) remains a clean follow-up before `v1.0.0` if multi-provider support or stronger separation is needed.
- **[Risk] Existing `uv tool install --editable .` users hit binary clashes after distribution rename** → Mitigation: Document exact `uv tool uninstall postscanmail && uv tool install --editable .` migration in `README.md` and `CHANGELOG.md`.
- **[Risk] Moving a local checkout breaks embedded paths in macOS `launchd` plists and native MCP configs** → Mitigation: Document that existing checkouts can stay in place (only `git remote set-url` needed) and list exact re-registration commands if a user renames their local directory.
- **[Risk] Brief raw-URL 404 window between PR merge and GitHub repo rename** → Mitigation: Execute GitHub Settings rename immediately after merge before tagging a release or submitting external directory PRs.

## Migration Plan

1. Open feature branch `chore/qualify-package-and-branding` and apply manifest, code, schema, asset, doc, and test updates.
2. Verify offline Python test suite (100% coverage, `-W error`), isolated wheel build + `psm --version` + MCP `initialize`/`tools/list`, TypeScript `npm test` + `npm pack --dry-run` check, and repository-wide stale-URL scan (`rg -n 'thoughtpunch/postscanmail(?!-mcp)' --pcre2`).
3. Merge PR into `main` once all CI checks pass.
4. **Owner-controlled external steps**:
   - Immediately rename GitHub repo `thoughtpunch/postscanmail` → `thoughtpunch/postscanmail-mcp` (never re-create the old repo name) and update GitHub About description to lead with `Unofficial`.
   - Update local remote (`git remote set-url origin https://github.com/thoughtpunch/postscanmail-mcp.git`).
   - Verify PyPI (`postscanmail-mcp`) and npm (`@thoughtpunch` scope) availability before removing `"private": true` or publishing.
   - Submit awesome-list PRs (`awesome-hermes`, `awesome-mail`, `awesome-mcp-servers`) using `Unofficial ... for PostScan Mail` copy.
5. **Rollback**: Before PyPI/npm publication, reverting the PR and renaming the GitHub repo back restores prior state cleanly.
