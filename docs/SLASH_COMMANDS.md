# Slash Commands & Agent Skills

`postscanmail` ships first-class workflows across **Claude Code**, **OpenAI Codex**, **Google Antigravity (AGY)**, and any MCP client that supports MCP Prompts.

## Quick Reference

| Workflow | Claude Code Slash Command | MCP Prompt | Codex / AGY Skill | What It Does |
| --- | --- | --- | --- | --- |
| **Recent Digest** | `/mail-digest [days]` | `mail_digest(days=14)` | `mail-digest` | Summarizes recent mail grouped by Action Required, Informational, and Shred/Discard Candidates. |
| **Held Mail Triage** | `/mail-triage` | `mail_triage()` | `mail-triage` | Inspects physical mail held at the facility and builds a forward / keep / shred / discard recommendation table without auto-destroying anything. |
| **Archive Q&A** | `/mail-search <question>` | `mail_search_qa(question)` | `mail-search` | Runs FTS5 passage search, verifies scans visually when needed, and cites `(mail_id, page)`. |
| **Quality Audit** | `/mail-audit [low_ppi]` | `mail_audit(low_ppi=100)` | `mail-audit` | Audits missing PDFs/covers/OCR, thin text, low-PPI scans, envelope-only items, and held inventory. |
| **Sync & Brief** | `/mail-sync [limit]` | *(calls `sync_mail`)* | `postscanmail` | Pulls new items, runs OCR/indexing, and highlights newly arrived letters. |

---

## Where They Live

### 1. Claude Code (`.claude/commands/`)

Project slash commands are automatically discovered by Claude Code inside this repository:

- [`.claude/commands/mail-digest.md`](../.claude/commands/mail-digest.md)
- [`.claude/commands/mail-triage.md`](../.claude/commands/mail-triage.md)
- [`.claude/commands/mail-search.md`](../.claude/commands/mail-search.md)
- [`.claude/commands/mail-audit.md`](../.claude/commands/mail-audit.md)
- [`.claude/commands/mail-sync.md`](../.claude/commands/mail-sync.md)

To make these commands available in **every** Claude Code session (even outside this repo), symlink or copy them into `~/.claude/commands/`:

```sh
mkdir -p ~/.claude/commands
ln -sf /path/to/postscanmail/.claude/commands/*.md ~/.claude/commands/
```

### 2. Antigravity (AGY) & OpenAI Codex (`.agents/skills/`)

Workspace skills under `.agents/skills/<name>/SKILL.md` are automatically discovered by both **Antigravity** and **Codex**:

- [`.agents/skills/postscanmail/SKILL.md`](../.agents/skills/postscanmail/SKILL.md) — Core operations & safety playbook
- [`.agents/skills/mail-digest/SKILL.md`](../.agents/skills/mail-digest/SKILL.md)
- [`.agents/skills/mail-triage/SKILL.md`](../.agents/skills/mail-triage/SKILL.md)
- [`.agents/skills/mail-search/SKILL.md`](../.agents/skills/mail-search/SKILL.md)
- [`.agents/skills/mail-audit/SKILL.md`](../.agents/skills/mail-audit/SKILL.md)

To share globally with Antigravity (`~/.gemini/config/skills/`) or Codex (`~/.agents/skills/`), symlink the skill directories into your global skills folder.

### 3. Native MCP Prompts (`postscanmail-mcp`)

Whenever `postscanmail` is connected over MCP, the server itself advertises `mail_digest`, `mail_triage`, `mail_search_qa`, and `mail_audit` via `prompts/list` and `prompts/get`—so every MCP client gets slash-command workflows automatically with zero extra file copying.
