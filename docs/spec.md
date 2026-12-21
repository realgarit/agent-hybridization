# Agent-hybridization spec (v2 — AAIF open standards)

Goal: make any repository read consistently across coding agents built on the **Agentic AI Foundation (AAIF)** open standards — **`AGENTS.md`**, **Agent Skills (`SKILL.md` / `agentskills.io`)**, and **MCP**.

Canonical instruction file: `AGENTS.md` at the repository root. Everything else is a pointer, a scoped rule, or an on-demand skill.

## Target ecosystem matrix

| Tool / Platform | Always-on instructions | Local override | Path-scoped rules | Repository skills | MCP config |
|---|---|---|---|---|---|
| **OpenAI Codex** | `AGENTS.md` (cascading tree, **32 KiB** default combined cap) | `AGENTS.override.md` | Nested `AGENTS.md` | `.agents/skills/` | `.codex/config.toml` (TOML `[mcp_servers.<name>]`) |
| **Anthropic Claude Code** | Native `AGENTS.md` fallback (v2.1.277+ when `CLAUDE.md` absent); or `@AGENTS.md` stub | `CLAUDE.local.md` | `.claude/rules/` (YAML `paths` frontmatter) | `.claude/skills/` (**not** `.agents/skills/` natively) | `.mcp.json` |
| **Google Antigravity** | `AGENTS.md` | — | `.agents/rules/` + `rules.json` (**24 KB**/file, 20k token budget) | `.agents/skills/` (compat: `.agent/skills/`) | `~/.gemini/config/mcp_config.json` |
| **Google Gemini CLI** | `AGENTS.md` (legacy: `GEMINI.md`) | — | Nested `AGENTS.md` | `.agents/skills/` (compat: `.gemini/skills/`) | `.gemini/settings.json` |
| **GitHub Copilot** | `AGENTS.md` (pointer: `.github/copilot-instructions.md`) | — | `.github/instructions/*.instructions.md` | `.agents/skills/` | `.github/mcp.json` or `.vscode/mcp.json` |
| **Cursor** | `AGENTS.md` | — | `.cursor/rules/*.mdc` (legacy: `.cursorrules`) | `.agents/skills/` (also `.cursor/skills/`) | `.cursor/mcp.json` |

## Templates (single source of truth)

Templates live inside the skill package so globally linked installs remain self-contained. Do not duplicate template contents in this document:

- **T1 — `CLAUDE.md` stub**: [`skills/hybridize-repo/assets/CLAUDE.md.stub`](../skills/hybridize-repo/assets/CLAUDE.md.stub)
- **T2 — `.github/copilot-instructions.md` pointer**: [`skills/hybridize-repo/assets/copilot-instructions.md`](../skills/hybridize-repo/assets/copilot-instructions.md) (only in repos that already have this file)
- **T3 — Shared cross-agent block**: [`skills/hybridize-repo/assets/cross-agent-block.md`](../skills/hybridize-repo/assets/cross-agent-block.md) (includes `<!-- agent-hybridization: v2 -->` for idempotent upgrades)
- **T4 — Optional legacy `GEMINI.md` stub**: [`skills/hybridize-repo/assets/GEMINI.md.stub`](../skills/hybridize-repo/assets/GEMINI.md.stub) (`@./AGENTS.md`, only when legacy Gemini CLI compatibility is required)

Automated read-only auditor: [`skills/hybridize-repo/scripts/audit.py`](../skills/hybridize-repo/scripts/audit.py) (zero-dependency Python 3.11+ stdlib; supports `--json`, `--strict`, and repeatable `--exclude <glob>`, and automatically skips `.gitignore`d nested `AGENTS.md` files).

## Per-repo procedure (order matters)

1. **Pre-flight & safety**: `cd` into the repo and run `git status --porcelain`. Note pre-existing dirty files and leave them untouched. Before writing, resolve each destination and its parent directories; if a link or junction points outside the target checkout, leave it untouched and report it. Treat an existing skill bridge as a link, never as a directory to recurse into.
2. **Sync check**: If behind origin (`git fetch` then check), run `git pull --ff-only`. If fast-forward fails, continue with local state and **do not push** at the end; note it in the report.
3. **Read-only discovery & audit**: Run `python skills/hybridize-repo/scripts/audit.py <repo> --json` (or inspect manually) before editing:
   - Instruction files: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursorrules`, `.codex/*.md`
   - Path-scoped rule directories: `.claude/rules/`, `.agents/rules/`, `.github/instructions/`, `.cursor/rules/`
   - Skill directories: `.agents/skills/`, `.claude/skills/`, `.gemini/skills/`, `.agent/skills/`, `.cursor/skills/`
   - MCP config files: `.mcp.json`, `.cursor/mcp.json`, `.github/mcp.json`, `.vscode/mcp.json`, `.codex/config.toml`, `.gemini/settings.json`
4. **Build `AGENTS.md`**:
   - If `AGENTS.md` exists and legacy root files exist (`CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursorrules`, `.codex/*.md`): merge unique content mechanically into `AGENTS.md`. Preserve the user's prose; deduplicate only exact/near-exact overlaps.
   - If only `CLAUDE.md` (or `GEMINI.md`) exists and `AGENTS.md` does not: `git mv` it to `AGENTS.md` (or copy if untracked).
   - If no root instruction file exists: create a **minimal** `AGENTS.md` containing `# <repo> — Agent instructions` and **non-discoverable facts only** — exact non-obvious build/test/lint commands, CI quirks, hard boundaries, and forbidden patterns. Do **not** pad with generic directory trees, manifest restatements, or prose summaries (empirical evaluations such as ETH Zurich / LogicStar.ai show bloated auto-generated context files lower task success rates ~3% and increase token costs >20%).
   - Keep path-scoped rules in their respective rule directories (`.claude/rules/`, `.agents/rules/`, `.github/instructions/`, `.cursor/rules/`) instead of flattening them into root `AGENTS.md`.
   - Right under the H1, add this one-liner if not present:
     `> Canonical instructions for coding agents (AAIF AGENTS.md open standard). Tool-specific files are pointers only.`
   - Append template T3 (`cross-agent-block.md`) at the end of `AGENTS.md`. If a v1 block (`## Cross-agent conventions` without `<!-- agent-hybridization: v2 -->`) exists, update that section in place without losing existing `Working notes` entries. If `<!-- agent-hybridization: v2 -->` is already present, leave it untouched.
   - Replace `.github/copilot-instructions.md` with template T2 **only** if that file already existed.
   - **Byte-budget check**: measure the resulting `AGENTS.md`:
     - **> 24,576 bytes (24 KB)**: warn — exceeds Antigravity's per-file rule budget (excess rules fall back to pointers).
     - **> 32,768 bytes (32 KiB)**: flag truncation risk — exceeds OpenAI Codex's default combined instruction cap (tail content including `Cross-agent conventions` and `Working notes` will be truncated). Do **not** silently rewrite the user's prose; report the size and recommend splitting into nested `AGENTS.md` files, path-scoped rules, or on-demand `.agents/skills/`.
5. **`CLAUDE.md` handling** (configurable):
   - **Default (compatible)**: write `CLAUDE.md` from template T1 (`@AGENTS.md`) so older Claude Code versions and explicit-import setups load `AGENTS.md` reliably.
   - **Pure-fallback option**: if the target repo explicitly targets Claude Code v2.1.277+ only and has no Claude-specific overrides, omit/remove `CLAUDE.md` so Claude Code falls back to `AGENTS.md` natively.
   - If `GEMINI.md` contained unique content and was migrated into `AGENTS.md`, remove it (or replace with template T4 `assets/GEMINI.md.stub` if the repo still targets legacy Gemini CLI versions).
6. **Skills layout (`.agents/skills/` canonical per `agentskills.io`)**:
   - Create `.agents/skills/` as the checked-in, open-standard repository skill directory (one subfolder per skill with `SKILL.md` YAML frontmatter).
   - Migrate shared skills from legacy `.claude/skills/`, `.gemini/skills/`, or `.agent/skills/` into `.agents/skills/` and update active references.
   - Because Claude Code still discovers `.claude/skills/` natively (not `.agents/skills/`), keep `.claude/skills/` **only** as an untracked pointer, symlink, junction, or generated mirror of `.agents/skills/`. Never maintain two independent sources.
   - **Windows NTFS junction safety**: when removing tracked `.claude/skills/` to replace it with a local junction, create the junction only **after** the removal is merged on `main` (or remove the junction before switching branches that still track `.claude/skills/`), because `git checkout` on Windows can follow an NTFS junction and delete files in `.agents/skills/`.
7. **MCP drift report (read-only)**:
   - If two or more MCP config files exist, compare server names and transport types (handling both JSON `mcpServers` and Codex TOML `[mcp_servers.<name>]`) and include any drift in the final report. Do **not** overwrite MCP configs automatically.
8. **Commit (scoped & vendor-neutral)**:
   - Review `git diff` for an explicit list of migration paths, including both sides of moves.
   - Stage only those paths and commit with:
     ```
     git commit --only -m "chore: hybridize agent instructions (AGENTS.md canonical)" -- <paths>
     ```
   - Skip the commit if no files changed. Use the repo's existing Git author identity. Do not hardcode a vendor-specific `Co-Authored-By` trailer.
9. **Push / Pull Request**:
   - Default to a task branch (`chore/agent-hybridization`) and report that a PR is ready — or push to the current branch when the user explicitly requests it. Never force-push.
10. **Report per repo**:
    - What existed before (instructions, scoped rules, skills, MCP files)
    - What was created, migrated, merged, or left untouched
    - Final `AGENTS.md` byte size vs. 24 KB / 32 KiB budgets
    - Any MCP drift findings
    - Commit hash + author identity used
    - Push / PR status and any anomalies

## Hard rules

- Never touch, stage, revert, or stash pre-existing dirty files.
- Never modify git config, remotes, hooks, or credentials.
- Never force-push.
- Never follow symlinks or junctions outside the target checkout; treat skill bridges as links, never as directories to recurse into.
- Content migration is mechanical: preserve the user's prose; deduplicate only exact/near-exact overlaps; do not "improve" their instructions.
- Never silently rewrite oversized files; preserve them and flag the 24 KB / 32 KiB truncation risks explicitly.
