---
name: hybridize-repo
description: Use when a repo (new or existing) should share the same instructions, skills, and working memory across coding agents (Claude Code, OpenAI Codex, Google Antigravity / Gemini CLI, GitHub Copilot, Cursor) — sets up AAIF open-standard AGENTS.md and .agents/skills/ with thin compatibility pointers and size/MCP audits. Trigger on "hybridize this repo", "set up agent instructions", "make this repo cross-agent", or right after creating/cloning a new repo.
metadata:
  version: "2.2"
  spec: https://agents.md
  skills_spec: https://agentskills.io
---

# Hybridize a repo (v2 — AAIF open standards)

Goal: make the repository read consistently across coding agents using AAIF open standards — `AGENTS.md` as the single always-on source of truth, `.agents/skills/` (`SKILL.md`) for reusable workflows, and thin pointers only where a tool still requires one. The procedure is idempotent and safe to re-run (uses `<!-- agent-hybridization: v2 -->`).

## Layout produced

| Path | Role |
|---|---|
| `AGENTS.md` | Canonical always-on instructions (non-discoverable facts only; target < 24 KB, hard warning at 32 KiB) |
| `CLAUDE.md` | Optional 2-line `@AGENTS.md` stub (`assets/CLAUDE.md.stub`) for older Claude Code / explicit import; omit only for pure Claude Code v2.1.277+ fallback |
| `GEMINI.md` | Optional legacy `@./AGENTS.md` stub (`assets/GEMINI.md.stub`), only if older Gemini CLI compatibility is needed |
| `.github/copilot-instructions.md` | Thin pointer (`assets/copilot-instructions.md`), only if the file already existed |
| `.agents/skills/` | Canonical open-standard repository skills directory (`agentskills.io`) |
| `.claude/skills/` | Optional untracked pointer, symlink, junction, or generated mirror (Claude Code does not scan `.agents/skills/` natively) |

## Procedure

1. **Pre-flight**: Run `git status --porcelain`; note pre-existing dirty files and never touch, stage, or revert them. Before writing, resolve each destination and its parent directories; if a link/junction points outside the checkout, leave it untouched and report it. Treat an existing skill bridge as a link, never as a directory to recurse into. If behind origin, `git pull --ff-only` (if that fails, do the work locally, skip push, and report it).
2. **Audit (read-only)**: Run `python scripts/audit.py <repo> --json` (bundled inside this skill directory; Python 3.11+ stdlib, strictly read-only; automatically skips `.gitignore`d nested `AGENTS.md` files and accepts repeatable `--exclude <glob>`) or manually inventory instruction files (`AGENTS.md`, `AGENTS.override.md`, `CLAUDE.md`, `CLAUDE.local.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursorrules`, `.codex/*.md`), path-scoped rule dirs (`.claude/rules/`, `.agents/rules/`, `.github/instructions/`, `.cursor/rules/`), skill dirs (`.agents/skills/`, `.claude/skills/`, `.gemini/skills/`, `.agent/skills/`, `.cursor/skills/`), and MCP configs (`.mcp.json`, `.cursor/mcp.json`, `.github/mcp.json`, `.vscode/mcp.json`, `.codex/config.toml`, `.gemini/settings.json`).
3. **Build `AGENTS.md`**:
   - Migrate/merge unique prose from existing root instruction files mechanically (never rewrite or "improve" the user's prose; deduplicate exact overlaps only).
   - Keep path-scoped rules in their rule directories instead of flattening them into root `AGENTS.md`.
   - If creating `AGENTS.md` from scratch, write **non-discoverable facts only**: exact non-obvious build/test commands, CI landmines, hard boundaries, and forbidden patterns. Do not pad with directory trees or manifest restatements.
   - Under the H1 add: `> Canonical instructions for coding agents (AAIF AGENTS.md open standard). Tool-specific files are pointers only.`
   - Append `assets/cross-agent-block.md` (or upgrade a v1 `## Cross-agent conventions` section in place, preserving existing `Working notes`). Skip if `<!-- agent-hybridization: v2 -->` is already present.
   - If `.github/copilot-instructions.md` already existed, replace it with `assets/copilot-instructions.md` after migrating unique content.
   - Check byte size: warn if > 24,576 bytes (Antigravity per-file budget); flag truncation risk if > 32,768 bytes (Codex default combined cap) and recommend splitting into nested `AGENTS.md`, scoped rules, or `.agents/skills/`.
4. **Configure `CLAUDE.md` (and optional `GEMINI.md`)**: By default write `CLAUDE.md` from `assets/CLAUDE.md.stub` (always safe). Only omit/remove `CLAUDE.md` if the repo explicitly targets Claude Code v2.1.277+ fallback with no Claude-specific overrides. If `GEMINI.md` existed, migrate unique content into `AGENTS.md` and either remove it or replace it with `assets/GEMINI.md.stub` (`@./AGENTS.md`) for legacy Gemini CLI compatibility.
5. **Migrate skills**: Create or preserve `.agents/skills/`. Move legacy `.claude/skills/`, `.gemini/skills/`, or `.agent/skills/` content into `.agents/skills/` and update active references. Keep `.claude/skills/` only as an untracked pointer/symlink/junction/generated mirror; never maintain two independent sources. **Windows NTFS junction safety**: when removing tracked `.claude/skills/` to replace it with a local junction, create the junction only **after** the removal is merged on `main` (or remove the junction before switching branches that still track `.claude/skills/`), because `git checkout` on Windows can follow an NTFS junction and delete files in `.agents/skills/`.
6. **Report MCP drift (read-only)**: If multiple MCP config files exist, flag differing server names or transports without overwriting them.
7. **Commit & push**: Review `git diff` for explicit migration paths (including both sides of moves). Stage those paths and run `git commit --only -m "chore: hybridize agent instructions (AGENTS.md canonical)" -- <paths>`. Skip commit if nothing changed. Push to a task branch (`chore/agent-hybridization`) for a PR by default, or current branch if explicitly requested. Never force-push.
8. **Report**: Summarize what existed, what changed, final `AGENTS.md` byte size vs. budgets, MCP drift findings, commit hash/author, push/PR status, and any anomalies.

## Rules

- Preserve the user's prose: move it, dedupe exact overlaps, never "improve" it.
- Keep `Working notes` bounded (5–10 short active bullets); spill longer history to `.agents/notes/` or `docs/`.
- Never touch dirty files, git config, remotes, hooks, or credentials. Never force-push.
- Never silently rewrite oversized files; report the 24 KB / 32 KiB limits clearly.
