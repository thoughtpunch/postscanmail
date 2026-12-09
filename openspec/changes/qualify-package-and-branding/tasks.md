# Tasks

## 1. Python & TypeScript Packaging Qualification

- [ ] 1.1 Update `pyproject.toml` `[project].name` to `postscanmail-mcp`, `[project.urls]` to `https://github.com/thoughtpunch/postscanmail-mcp`, and re-lock `uv.lock`; wire single-source version resolution (`importlib.metadata.version("postscanmail-mcp")`) in `src/postscanmail/__init__.py` and `src/postscanmail/cli.py`, and verify `uv sync`, `uv run psm --version`, and a new `--version` test in `tests/test_cli.py` pass.
- [ ] 1.2 Update `ts/package.json` (`"name": "@thoughtpunch/postscanmail-mcp"`, `"private": true`, `"Unofficial "` description prefix, `"files": ["dist", "LICENSE"]`, copy/sync `LICENSE` into `ts/` or build step) and read version dynamically in `ts/src/mcp.ts`; verify `cd ts && npm test` and `npm pack --dry-run` confirm `LICENSE` and compiled `dist/` entrypoints are included.

## 2. Protocol Metadata & Offline Schema Compatibility

- [ ] 2.1 Update `src/postscanmail/mcp_server.py` (`title="Unofficial MCP Server for PostScan Mail"`, `website_url="https://github.com/thoughtpunch/postscanmail-mcp"`, platform-neutral `instructions`) while keeping `postscanmail` as the documented client registration alias; verify `tests/test_mcp_server.py` asserts updated `initialize` metadata and full `tools/list` output.
- [ ] 2.2 Update `SCHEMA_BASE_ID` in `src/postscanmail/schemas.py` to `https://raw.githubusercontent.com/thoughtpunch/postscanmail-mcp/main/schemas`, retain `LEGACY_SCHEMA_BASE_ID` in an offline local resolver mapping, regenerate `schemas/*.schema.json` via `uv run psm schema export schemas`, and verify `tests/test_schemas.py` tests both canonical and legacy `$id` resolution offline.

## 3. Visual Branding, Public Surfaces & Upgrade Documentation

- [ ] 3.1 Replace `assets/header.png` with an updated hero graphic displaying `postscanmail-mcp` and `UNOFFICIAL` subtitle; record manual visual confirmation in PR description.
- [ ] 3.2 Update `README.md`, `docs/*.md`, `examples/mcp/*`, `CODE_OF_CONDUCT.md`, `robots.txt`, `SECURITY.md`, `CONTRIBUTING.md`, `ROADMAP.md`, `.claude/commands/*`, `.agents/skills/*`, and `CHANGELOG.md` (including explicit upgrade steps for `uv tool uninstall postscanmail`, moved checkouts + `psm schedule install`, and `uvx` vs `npx` binary disambiguation); verify `rg -n 'thoughtpunch/postscanmail(?!-mcp)' --pcre2 README.md docs/ examples/ pyproject.toml src/ schemas/ ts/ CODE_OF_CONDUCT.md robots.txt .claude/ .agents/` returns zero unintended matches.

## 4. Integration & Distribution Verification

- [ ] 4.1 Run full offline Python suite with strict warning check (`uv run coverage run -m unittest discover -s tests -t . && uv run coverage report -m --fail-under=100` and `uv run python -W error -m unittest discover -s tests -t .`), build a wheel into an isolated venv to test `psm --version` and `postscanmail-mcp` stdio `initialize`/`tools/list`, and verify an existing in-place checkout launchd plist / MCP config still launches the upgraded Python package.

## Workflow follow-up (Owner-Controlled External Steps)

- Merge PR into `main`, immediately rename the GitHub repository from `thoughtpunch/postscanmail` to `thoughtpunch/postscanmail-mcp` (never re-create `thoughtpunch/postscanmail`), update GitHub About text to lead with `Unofficial`, and update local git remote (`git remote set-url origin https://github.com/thoughtpunch/postscanmail-mcp.git`).
- Independently verify PyPI (`postscanmail-mcp`) and npm (`@thoughtpunch`) namespace ownership before removing `"private": true` or publishing any registry package.
- Open external awesome-list PRs (`awesome-hermes`, `awesome-mail`, `awesome-mcp-servers`) using canonical `Unofficial ... for PostScan Mail` copy.
- Archive the change (`openspec archive qualify-package-and-branding`) after merge and repository rename are verified.
