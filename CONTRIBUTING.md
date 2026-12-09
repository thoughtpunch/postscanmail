# Contributing to postscanmail

Thank you for your interest in contributing to `postscanmail`! Whether you are fixing an API edge case, improving OCR support, adding an MCP capability, or clarifying documentation, contributions are welcome.

## Development Setup

```sh
git clone https://github.com/thoughtpunch/postscanmail-mcp.git
cd postscanmail-mcp
uv sync
```

Optional system tools for local OCR and PDF rendering (not required to run the test suite):

```sh
# macOS
brew install poppler tesseract

# Debian / Ubuntu
sudo apt-get install poppler-utils tesseract-ocr
```

## Running Tests & Coverage

All tests are fast, deterministic, and **100% offline**—they use `httpx.MockTransport` and stub OCR/subprocess calls so they never hit the live PostScan Mail API or touch `~/Documents/postscanmail`.

```sh
# Run the full test suite
uv run python -m unittest discover -s tests -t . -v

# Run with coverage report
uv run coverage run -m unittest discover -s tests -t .
uv run coverage report -m
```

TypeScript companion package (`ts/`):

```sh
cd ts && pnpm install && pnpm run typecheck && pnpm run build
```

## Project Conventions

- **Keep local archive reads offline and fast.** Only `sync` and `api`/remote tools should access the network.
- **Trust observed live API behavior.** PostScan Mail's live REST API differs from its published docs in several ways; check [docs/API_NOTES.md](docs/API_NOTES.md) and `src/postscanmail/api.py` before assuming doc parity.
- **Guard destructive operations.** Anything that physically destroys mail (`shred_item`, `discard_item`, `auto_shred`, `auto_discard`) must stay annotated destructive in MCP and require explicit confirmation.
- **Protect secrets and signed URLs.** Never log, print, or commit API keys, `.env` files, personal mail data, or signed `cover_image` / `pdf_content` URLs.
- **Maintain test coverage.** New behavior and bug fixes should include offline unit tests and keep coverage near 100%.

## Submitting a Pull Request

1. Fork the repository and create a descriptive branch (`feat/...`, `fix/...`, `docs/...`).
2. Make focused, well-tested changes.
3. Run the full test suite and coverage check.
4. Update `CHANGELOG.md` and relevant `docs/` if your change adds or modifies user-facing behavior.
5. Open a pull request using the PR template and describe how you verified your changes.
