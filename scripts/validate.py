#!/usr/bin/env python3
"""Zero-dependency validator for agent-hybridization."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

WARN_BYTES = 24_576  # Google Antigravity per-file rule budget (24 KB)
MAX_BYTES = 32_768   # OpenAI Codex default combined instruction cap (32 KiB)
VERSION_MARKER = "<!-- agent-hybridization: v2 -->"

REQUIRED_ASSETS = (
    "CLAUDE.md.stub",
    "copilot-instructions.md",
    "cross-agent-block.md",
)

MARKDOWN_FILES = (
    Path("README.md"),
    Path("AGENTS.md"),
    Path("docs/spec.md"),
    Path("skills/hybridize-repo/SKILL.md"),
)

FORBIDDEN_PATTERNS = (
    (re.compile(r"\bhomelab's CLAUDE\.md\b", re.IGNORECASE), "personal repo hardcode"),
    (re.compile(r"Co-Authored-By:\s*Claude Fable", re.IGNORECASE), "hardcoded vendor Co-Authored-By trailer"),
)

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def parse_frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    if not match:
        raise ValueError("missing or malformed YAML frontmatter")
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue
        if ":" not in line:
            raise ValueError(f"invalid frontmatter line: {line!r}")
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip()
    return fields


def check_skill(errors: list[str]) -> None:
    skill_dir = ROOT / "skills" / "hybridize-repo"
    skill_file = skill_dir / "SKILL.md"
    if not skill_file.is_file():
        errors.append(f"missing skill file: {skill_file.relative_to(ROOT)}")
        return

    text = skill_file.read_text(encoding="utf-8")
    try:
        fm = parse_frontmatter(text)
    except ValueError as exc:
        errors.append(f"skills/hybridize-repo/SKILL.md: {exc}")
        return

    name = fm.get("name", "")
    description = fm.get("description", "")
    if name != skill_dir.name:
        errors.append(
            f"skills/hybridize-repo/SKILL.md: frontmatter name {name!r} "
            f"does not match directory {skill_dir.name!r}"
        )
    if not description:
        errors.append("skills/hybridize-repo/SKILL.md: missing frontmatter description")
    if len(description) > 1024:
        errors.append(
            f"skills/hybridize-repo/SKILL.md: description exceeds 1024 chars ({len(description)})"
        )
    if VERSION_MARKER not in text:
        errors.append(
            f"skills/hybridize-repo/SKILL.md: missing version marker {VERSION_MARKER}"
        )


def check_assets(errors: list[str]) -> None:
    if (ROOT / "templates").exists():
        errors.append("legacy templates/ directory still exists; keep templates only in skills/hybridize-repo/assets/")

    assets_dir = ROOT / "skills" / "hybridize-repo" / "assets"
    for name in REQUIRED_ASSETS:
        asset = assets_dir / name
        if not asset.is_file():
            errors.append(f"missing asset template: {asset.relative_to(ROOT)}")

    cross_agent = assets_dir / "cross-agent-block.md"
    if cross_agent.is_file():
        content = cross_agent.read_text(encoding="utf-8")
        if VERSION_MARKER not in content:
            errors.append(
                f"{cross_agent.relative_to(ROOT)}: missing version marker {VERSION_MARKER}"
            )


def check_agents_md(errors: list[str], warnings: list[str]) -> None:
    agents = ROOT / "AGENTS.md"
    if not agents.is_file():
        errors.append("missing root AGENTS.md")
        return

    data = agents.read_bytes()
    size = len(data)
    if size > MAX_BYTES:
        errors.append(f"AGENTS.md is {size} bytes (> {MAX_BYTES} Codex default cap)")
    elif size > WARN_BYTES:
        warnings.append(f"AGENTS.md is {size} bytes (> {WARN_BYTES} Antigravity per-file budget)")

    text = data.decode("utf-8")
    if VERSION_MARKER not in text:
        errors.append(f"AGENTS.md: missing version marker {VERSION_MARKER}")


def check_claude_pointer(errors: list[str]) -> None:
    claude = ROOT / "CLAUDE.md"
    if not claude.is_file():
        return
    lines = [line.strip() for line in claude.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines or lines[0] != "@AGENTS.md":
        errors.append("CLAUDE.md must begin with @AGENTS.md when present")
    if len(lines) > 4:
        errors.append(f"CLAUDE.md looks duplicated rather than pointer-only ({len(lines)} non-empty lines)")


def check_links(errors: list[str]) -> None:
    for rel in MARKDOWN_FILES:
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"missing expected markdown file: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        for target in LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (path.parent / target_path).resolve()
            if not resolved.exists():
                errors.append(f"{rel}: broken relative link -> {target}")


def check_forbidden_patterns(errors: list[str]) -> None:
    for rel in (Path("docs/spec.md"), Path("skills/hybridize-repo/SKILL.md"), Path("README.md")):
        path = ROOT / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for pattern, label in FORBIDDEN_PATTERNS:
            if pattern.search(text):
                errors.append(f"{rel}: contains {label}")


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    check_skill(errors)
    check_assets(errors)
    check_agents_md(errors, warnings)
    check_claude_pointer(errors)
    check_links(errors)
    check_forbidden_patterns(errors)

    for warning in warnings:
        print(f"WARN: {warning}")
    for error in errors:
        print(f"ERROR: {error}")

    if errors:
        print(f"\nValidation failed with {len(errors)} error(s), {len(warnings)} warning(s).")
        return 1

    agents_size = (ROOT / "AGENTS.md").stat().st_size
    print(f"OK: validation passed (AGENTS.md = {agents_size} bytes, {len(warnings)} warning(s)).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
