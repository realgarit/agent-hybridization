# agent-hybridization

Reusable scheme + skill for making a repo read identically across Claude Code, OpenAI Codex, and GitHub Copilot.

## The scheme

- `AGENTS.md` at the repo root is the **canonical** instruction file for all three tools (Claude Code, Codex, and Copilot all read it natively).
- `CLAUDE.md` is a 2-line stub that imports `AGENTS.md` (`@AGENTS.md`) — Claude Code loads it but the real content lives in AGENTS.md.
- `.github/copilot-instructions.md`, if present, is replaced with a thin pointer back to `AGENTS.md`.
- `.agents/skills/` is the canonical home for repository-local reusable skills; Codex scans this directory natively. If Claude compatibility is needed, `.claude/skills/` is a pointer or generated mirror of it.
- A "Working notes" section at the end of `AGENTS.md` is cross-tool memory — any agent, in any tool, records durable decisions and resumable state there so the next agent (in any tool) picks up context.

Full spec: [`docs/spec.md`](docs/spec.md). Skill implementation: [`skills/hybridize-repo/SKILL.md`](skills/hybridize-repo/SKILL.md).

## Install the skill globally

From the root of this checkout, run in a POSIX shell:

```sh
mkdir -p ~/.agents/skills && ln -s "$(pwd -P)/skills/hybridize-repo" ~/.agents/skills/hybridize-repo
mkdir -p ~/.claude/skills && ln -s "$(pwd -P)/skills/hybridize-repo" ~/.claude/skills/hybridize-repo
```

## Use it

In any repo, in any tool (Claude Code, Codex, Copilot), say:

> hybridize this repo

The skill sets up `AGENTS.md`, `CLAUDE.md`, the copilot pointer (if applicable), and the Codex-native `.agents/skills` directory per the procedure in `docs/spec.md`.

## Rollback

In the target repository, start with a clean working tree and index. Review the migration with `git show <migration-commit>`, then run `git revert --no-edit <migration-commit>`. If later edits conflict, run `git revert --abort` and review the conflicting changes with their owner. Verify the restored files with `git show --stat HEAD` and publish the revert through the usual branch or pull request. Git restores tracked files only. If the migration created an untracked compatibility link, verify its target and unlink only that link.

## Contact

[Contact the maintainer through GitHub Issues](https://github.com/realgarit/agent-hybridization/issues).
