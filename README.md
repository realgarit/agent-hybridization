# agent-hybridization

Reusable v2 scheme + Agent Skill for making a repo read consistently across coding agents using the **Agentic AI Foundation (AAIF)** open standards: **`AGENTS.md`**, **Agent Skills (`SKILL.md` / `agentskills.io`)**, and **MCP**.

Supported ecosystem: OpenAI Codex, Anthropic Claude Code, Google Antigravity, Google Gemini CLI, GitHub Copilot, Cursor, and other AAIF-aligned tools.

## The scheme

- `AGENTS.md` at the repo root is the **canonical** always-on instruction file — keep it focused on **non-discoverable** facts and under **24 KB** (Antigravity per-file budget) / **32 KiB** (Codex default combined cap).
- `CLAUDE.md` is an optional 2-line stub (`@AGENTS.md`) for older Claude Code versions or explicit imports. Modern Claude Code (v2.1.277+) falls back to `AGENTS.md` natively when `CLAUDE.md` is absent.
- `.github/copilot-instructions.md`, if it already existed, is replaced with a thin pointer back to `AGENTS.md`.
- `.agents/skills/` is the canonical home for repository-local skills (`SKILL.md` per `agentskills.io`). Codex, Copilot, Cursor, Antigravity, and Gemini CLI scan it natively; Claude Code scans `.claude/skills/`, so keep `.claude/skills/` as a pointer/symlink/junction/generated mirror only.
- Path-scoped rules (`.claude/rules/`, `.agents/rules/`, `.github/instructions/`, `.cursor/rules/`) stay scoped instead of being flattened into root `AGENTS.md`.
- A bounded `Working notes` section (5–10 active bullets) at the end of `AGENTS.md` acts as cross-tool memory, using `<!-- agent-hybridization: v2 -->` for idempotent upgrades.
- MCP configs (`.mcp.json`, `.cursor/mcp.json`, `.github/mcp.json`/`.vscode/mcp.json`, `.codex/config.toml`, `.gemini/settings.json`) are audited read-only for drift during migration.

Full spec: [`docs/spec.md`](docs/spec.md). Self-contained skill package: [`skills/hybridize-repo/SKILL.md`](skills/hybridize-repo/SKILL.md) (templates under [`skills/hybridize-repo/assets/`](skills/hybridize-repo/assets/), read-only auditor at [`skills/hybridize-repo/scripts/audit.py`](skills/hybridize-repo/scripts/audit.py)).

## Install the skill globally

### POSIX (macOS / Linux / Git Bash)

```sh
mkdir -p ~/.agents/skills && ln -s "$(pwd -P)/skills/hybridize-repo" ~/.agents/skills/hybridize-repo
mkdir -p ~/.claude/skills && ln -s "$(pwd -P)/skills/hybridize-repo" ~/.claude/skills/hybridize-repo
# Optional — Google Antigravity global skills directory:
mkdir -p ~/.gemini/config/skills && ln -s "$(pwd -P)/skills/hybridize-repo" ~/.gemini/config/skills/hybridize-repo
```

### Windows (PowerShell)

```powershell
$skill = (Resolve-Path "skills\hybridize-repo").Path
foreach ($dest in @(
    "$HOME\.agents\skills\hybridize-repo",
    "$HOME\.claude\skills\hybridize-repo",
    "$HOME\.gemini\config\skills\hybridize-repo"  # Optional — Antigravity
)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
    New-Item -ItemType Junction -Path $dest -Target $skill | Out-Null
}
```

## Use it

In any repo, in any tool, say:

> hybridize this repo

The skill audits existing instructions, scoped rules, skills, and MCP configs; updates `AGENTS.md`, pointers, and `.agents/skills/` per [`docs/spec.md`](docs/spec.md); checks the 24 KB / 32 KiB budgets; and reports any drift.

## Audit any repo (read-only)

Run the bundled zero-dependency Python 3.11+ auditor before migrating (never writes to the target repo, never follows links outside the checkout):

```sh
python skills/hybridize-repo/scripts/audit.py /path/to/repo
python skills/hybridize-repo/scripts/audit.py /path/to/repo --json
python skills/hybridize-repo/scripts/audit.py /path/to/repo --strict
python skills/hybridize-repo/scripts/audit.py /path/to/repo --exclude "docs/versions/*"
```

Automatically respects `.gitignore` for nested `AGENTS.md` discovery (and accepts repeatable `--exclude <glob>` for frozen snapshot trees). Reports instruction files and byte budgets (24 KB / 32 KiB + combined `AGENTS.md` + `AGENTS.override.md`), nested `AGENTS.md` files, `Working notes` bullet counts, path-scoped rule dirs, skill bridges and dual-source drift, `SKILL.md` frontmatter issues, and MCP config drift across JSON, VS Code JSONC, and Codex TOML.

## Validate & test this repo

```sh
python scripts/validate.py
python -m unittest discover -s tests -v
python skills/hybridize-repo/scripts/audit.py . --strict
```

Checks `SKILL.md` frontmatter (`agentskills.io`), template asset integrity and exact cross-agent block sync with `AGENTS.md`, `audit.py` compilation, byte budgets, `CLAUDE.md` pointer integrity, relative Markdown links, and stale/personal hardcodes. CI runs all three checks on both `ubuntu-latest` and `windows-latest`.

## Rollback

In the target repository, start with a clean working tree and index. Review the migration with `git show <migration-commit>`, then run `git revert --no-edit <migration-commit>`. If later edits conflict, run `git revert --abort` and review the conflicting changes with their owner. Verify the restored files with `git show --stat HEAD` and publish the revert through the usual branch or pull request. Git restores tracked files only. If the migration created an untracked compatibility link, verify its target and unlink only that link.

## Contact

[Contact the maintainer through GitHub Issues](https://github.com/realgarit/agent-hybridization/issues).
