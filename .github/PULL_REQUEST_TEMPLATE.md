## Summary
Describe what changed and why.

## Checklist
- [ ] Offline unit tests added or updated (`uv run python -m unittest discover -s tests -t . -v`)
- [ ] Coverage verified (`uv run coverage run -m unittest discover -s tests -t . && uv run coverage report -m`)
- [ ] No secrets, `.env`, signed URLs, or personal mail data included
- [ ] Destructive operations remain guarded and annotated in MCP / confirmed in CLI
- [ ] Docs and `CHANGELOG.md` updated where relevant
