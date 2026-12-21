# agent-hybridization — Agent instructions

> Canonical instructions for coding agents (AAIF AGENTS.md open standard). Tool-specific files are pointers only.

This repo holds the reusable v2 "repo-hybridization" scheme and its self-contained Agent Skill (`agentskills.io`): it keeps repos consistent across OpenAI Codex, Anthropic Claude Code, Google Antigravity, Google Gemini CLI, GitHub Copilot, and Cursor using `AGENTS.md` and `.agents/skills/`.

- `README.md` — overview, POSIX/Windows install instructions, usage, validation, and rollback.
- `docs/spec.md` — the full v2 spec this skill implements (target matrix, migration steps, byte budgets, MCP audit).
- `skills/hybridize-repo/SKILL.md` — the self-contained skill package (installable globally via symlink/junction).
- `skills/hybridize-repo/assets/` — single source of truth for templates (`CLAUDE.md.stub`, `GEMINI.md.stub`, `copilot-instructions.md`, `cross-agent-block.md`).
- `skills/hybridize-repo/scripts/audit.py` — read-only zero-dependency Python 3.11+ auditor (byte budgets, scoped rules, skill bridges/drift, MCP drift across JSON/JSONC/TOML).
- `scripts/validate.py` — zero-dependency Python 3 validator (frontmatter, templates, exact block sync, byte budgets, links, pointer integrity).
- `tests/test_audit_and_validate.py` — zero-dependency `unittest` suite covering `validate.py` and `audit.py`.
- `.github/workflows/validate.yml` — cross-platform CI matrix (`ubuntu-latest`, `windows-latest`).

## Validation

Run before opening a PR:

```sh
python scripts/validate.py
python -m unittest discover -s tests -v
python skills/hybridize-repo/scripts/audit.py . --strict
```

Keep `AGENTS.md` well under 24 KB (Antigravity per-file budget) / 32 KiB (Codex default cap). Do not duplicate template contents from `skills/hybridize-repo/assets/` into `docs/spec.md`.

## Git workflow

- Start each session on a task branch. Run `python scripts/validate.py`, commit completed work, push, open a pull request, watch CI, merge once green, pull `main`, and clean up merged branches autonomously.
- Never modify git config, never force-push.

<!-- agent-hybridization: v2 -->
## Cross-agent conventions

- This file (`AGENTS.md`) is the single source of truth for always-on agent instructions in this repo (AAIF open standard). Tool-specific pointer files (`CLAUDE.md`, `.github/copilot-instructions.md`, `GEMINI.md` if present) are pointers only — never duplicate content into them. Keep this file focused on **non-discoverable** facts and well under 24 KB (Antigravity per-file budget) / 32 KiB (Codex default cap).
- Shared repository skills live in `.agents/skills/` (one folder per skill with a `SKILL.md` per the `agentskills.io` open standard). Codex, GitHub Copilot, Cursor, Google Antigravity, and Gemini CLI scan `.agents/skills/`. Claude Code scans `.claude/skills/` natively — keep any `.claude/skills/` compatibility bridge pointer-only or generated from `.agents/skills/`; never maintain two independent sources. New shared skills always go in `.agents/skills/`.
- Path-scoped rules (e.g., `.claude/rules/`, `.agents/rules/`, `.github/instructions/`, `.cursor/rules/`) stay scoped to their file globs rather than being flattened into root `AGENTS.md`.
- Local/personal overrides (`AGENTS.override.md`, `CLAUDE.local.md`, `.claude/settings.local.json`) belong outside shared instructions.
- MCP server configs vary by tool (`.mcp.json`, `.cursor/mcp.json`, `.github/mcp.json`/`.vscode/mcp.json`, `.codex/config.toml`, `.gemini/settings.json`). Keep server definitions aligned when modifying them.
- Session continuity across tools: before ending substantial work in ANY tool, record durable context (decisions, gotchas, resumable state) in "Working notes" below or fold it into the relevant section above.

## Working notes

<!-- Any agent: keep at most 5–10 short dated bullets (YYYY-MM-DD — note). Prune stale notes, fold durable rules into sections above, or spill longer logs to .agents/notes/ or docs/ so AGENTS.md stays lean. -->

- 2026-12-01 — Keep migration commits scoped to explicit paths, preserve unrelated staged changes, and resolve write destinations before following compatibility links. README documents rollback.
- 2026-12-21 — Added bundled read-only auditor (`skills/hybridize-repo/scripts/audit.py`), optional `GEMINI.md.stub` (`@./AGENTS.md`), exact cross-agent block sync check in `scripts/validate.py`, `tests/test_audit_and_validate.py`, and Ubuntu+Windows CI matrix.
- 2026-12-21 — `audit.py` v2.1/v2.2: automatic `.gitignore` skipping and `--exclude <glob>` for nested `AGENTS.md`, top-level-only Working notes bullet counting (excluding `working-notes-archive.md`), stale v1 comment and duplicate heading checks, multiline YAML frontmatter (`|`, `>`, `|-`, `>-`, double-quoted), and Windows NTFS junction checkout safety note.
