#!/usr/bin/env python3
"""Read-only repository auditor for agent-hybridization (v2 — AAIF open standards).

Zero external dependencies (Python 3.11+ stdlib). Never modifies the target repo,
never follows symlinks/junctions outside the checkout, and treats skill bridges
as links rather than recursing into them.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

__version__ = "2.2.0"

WARN_BYTES = 24_576  # Google Antigravity per-file rule budget (24 KB)
MAX_BYTES = 32_768   # OpenAI Codex default combined instruction cap (32 KiB)
MAX_WORKING_NOTES_BULLETS = 10
VERSION_MARKER = "<!-- agent-hybridization: v2 -->"

SKIP_DIRS = frozenset({
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
    ".turbo",
    ".tox",
    ".pytest_cache",
})

INSTRUCTION_FILES = (
    "AGENTS.md",
    "AGENTS.override.md",
    "CLAUDE.md",
    "CLAUDE.local.md",
    "GEMINI.md",
    ".github/copilot-instructions.md",
    ".cursorrules",
)

RULE_DIRS = (
    ".claude/rules",
    ".agents/rules",
    ".github/instructions",
    ".cursor/rules",
)

SKILL_DIRS = (
    ".agents/skills",
    ".claude/skills",
    ".gemini/skills",
    ".agent/skills",
    ".cursor/skills",
)

MCP_CONFIGS: tuple[tuple[str, str, str], ...] = (
    (".mcp.json", "json", "claude-code"),
    (".cursor/mcp.json", "json", "cursor"),
    (".github/mcp.json", "json", "github-copilot"),
    (".vscode/mcp.json", "json", "vscode-copilot"),
    (".codex/config.toml", "toml", "openai-codex"),
    (".gemini/settings.json", "json", "gemini-cli"),
)

BULLET_RE = re.compile(r"^(?:[-*+]|\d+\.)\s+")
BLOCK_SCALAR_RE = re.compile(r"^[|>][+-]?$")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


@dataclass
class Finding:
    severity: str  # "info" | "warning" | "error"
    category: str  # "instructions" | "rules" | "skills" | "mcp" | "safety"
    path: str
    message: str


@dataclass
class AuditReport:
    root: str
    version: str = __version__
    instructions: list[dict[str, Any]] = field(default_factory=list)
    nested_agents: list[dict[str, Any]] = field(default_factory=list)
    rules: list[dict[str, Any]] = field(default_factory=list)
    skills: list[dict[str, Any]] = field(default_factory=list)
    mcp_configs: list[dict[str, Any]] = field(default_factory=list)
    mcp_drift: list[dict[str, Any]] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def add(self, severity: str, category: str, path: str, message: str) -> None:
        self.findings.append(Finding(severity=severity, category=category, path=path, message=message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "version": self.version,
            "instructions": self.instructions,
            "nested_agents": self.nested_agents,
            "rules": self.rules,
            "skills": self.skills,
            "mcp_configs": self.mcp_configs,
            "mcp_drift": self.mcp_drift,
            "findings": [asdict(f) for f in self.findings],
            "summary": {
                "errors": sum(1 for f in self.findings if f.severity == "error"),
                "warnings": sum(1 for f in self.findings if f.severity == "warning"),
                "info": sum(1 for f in self.findings if f.severity == "info"),
            },
        }


def is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            return bool(is_junction())
        except OSError:
            return False
    return False


def is_outside_root(path: Path, root_resolved: Path) -> bool:
    try:
        resolved = path.resolve(strict=False)
    except OSError:
        return True
    try:
        resolved.relative_to(root_resolved)
        return False
    except ValueError:
        return True


def strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments and trailing commas outside string literals."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in ("\n", "\r"):
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    cleaned = "".join(out)
    # Remove trailing commas before } or ]
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def _ends_double_quoted(s: str) -> bool:
    """Return True if s ends with an unescaped double quote."""
    if not s.endswith('"'):
        return False
    backslashes = 0
    idx = len(s) - 2
    while idx >= 0 and s[idx] == "\\":
        backslashes += 1
        idx -= 1
    return (backslashes % 2) == 0


def parse_frontmatter(text: str) -> tuple[dict[str, str] | None, str | None]:
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    if not match:
        return None, "missing or malformed YAML frontmatter"
    fields: dict[str, str] = {}
    lines = match.group(1).splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue
        if ":" not in line:
            return None, f"invalid frontmatter line: {line!r}"
        key, raw_value = line.split(":", 1)
        key = key.strip()
        value = raw_value.strip()

        if BLOCK_SCALAR_RE.match(value):
            block_lines: list[str] = []
            while i < len(lines) and (not lines[i].strip() or lines[i].startswith((" ", "\t"))):
                if lines[i].strip():
                    block_lines.append(lines[i].strip())
                i += 1
            fields[key] = " ".join(block_lines)
            continue

        if value.startswith('"'):
            if len(value) >= 2 and _ends_double_quoted(value):
                fields[key] = value[1:-1]
                continue
            parts = [value[1:]]
            closed = False
            while i < len(lines):
                cont = lines[i].rstrip()
                i += 1
                if _ends_double_quoted(cont):
                    parts.append(cont[:-1].strip())
                    closed = True
                    break
                parts.append(cont.strip())
            if not closed:
                return None, f"unterminated double-quoted frontmatter value for {key!r}"
            fields[key] = " ".join(p for p in parts if p)
            continue

        fields[key] = value
    return fields, None


def count_working_notes_bullets(text: str) -> int:
    match = re.search(r"^##\s+Working notes\s*$", text, re.MULTILINE | re.IGNORECASE)
    if not match:
        return 0
    rest = text[match.end():]
    next_heading = re.search(r"^##\s+", rest, re.MULTILINE)
    section = rest[:next_heading.start()] if next_heading else rest
    section = HTML_COMMENT_RE.sub("", section)
    return sum(
        1
        for line in section.splitlines()
        if BULLET_RE.match(line) and "working-notes-archive.md" not in line.lower()
    )


def classify_pointer(rel_path: str, text: str) -> str:
    non_empty = [
        line.strip()
        for line in HTML_COMMENT_RE.sub("", text).splitlines()
        if line.strip()
    ]
    if rel_path == "CLAUDE.md":
        if non_empty == ["@AGENTS.md"] or non_empty == ["@./AGENTS.md"]:
            return "stub"
        return "full"
    if rel_path == "GEMINI.md":
        if non_empty == ["@./AGENTS.md"] or non_empty == ["@AGENTS.md"]:
            return "stub"
        return "full"
    if rel_path == ".github/copilot-instructions.md":
        joined = " ".join(non_empty)
        if "AGENTS.md" in joined and len(joined) <= 300:
            return "pointer"
        return "full"
    return "content"


def git_ignored_paths(root: Path, rel_paths: list[str]) -> set[str]:
    """Return subset of POSIX relative paths ignored by git (empty if not a git repo)."""
    if not rel_paths or not (root / ".git").exists():
        return set()
    payload = ("\0".join(rel_paths) + "\0").encode("utf-8")
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
            input=payload,
            capture_output=True,
            check=False,
        )
    except OSError:
        return set()
    if proc.returncode not in (0, 1):
        return set()
    return {
        chunk.decode("utf-8", errors="replace").replace("\\", "/")
        for chunk in proc.stdout.split(b"\0")
        if chunk
    }


def is_excluded(rel_path: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(rel_path, pat) for pat in patterns)


def audit_instructions(
    root: Path,
    root_resolved: Path,
    report: AuditReport,
    excludes: tuple[str, ...] = (),
) -> None:
    root_bytes: dict[str, int] = {}
    found_root_paths: set[str] = set()

    for rel in INSTRUCTION_FILES:
        path = root / rel
        if not path.exists() and not is_link_or_junction(path):
            continue
        if is_link_or_junction(path) and is_outside_root(path, root_resolved):
            report.add("warning", "safety", rel, "symlink/junction points outside checkout; skipped")
            continue
        if not path.is_file():
            continue

        found_root_paths.add(rel)
        data = path.read_bytes()
        size = len(data)
        root_bytes[rel] = size
        text = data.decode("utf-8", errors="replace")

        entry: dict[str, Any] = {"path": rel, "bytes": size}
        if rel == "AGENTS.md":
            if VERSION_MARKER in text:
                entry["hybridization_version"] = "v2"
            elif re.search(r"^##\s+Cross-agent conventions\b", text, re.MULTILINE):
                entry["hybridization_version"] = "v1"
                report.add("warning", "instructions", rel, "uses v1 Cross-agent conventions block; upgrade to v2")
            else:
                entry["hybridization_version"] = "none"
                report.add("info", "instructions", rel, "missing Cross-agent conventions v2 block")

            if any("append short dated notes here" in c.lower() for c in HTML_COMMENT_RE.findall(text)):
                report.add(
                    "warning",
                    "instructions",
                    rel,
                    "contains stale v1 Working notes HTML comment ('append short dated notes here'); update to v2 comment",
                )

            for heading in ("Cross-agent conventions", "Working notes"):
                heading_count = len(
                    re.findall(rf"^##\s+{re.escape(heading)}\s*$", text, re.MULTILINE | re.IGNORECASE)
                )
                if heading_count > 1:
                    report.add(
                        "warning",
                        "instructions",
                        rel,
                        f"duplicate '## {heading}' heading ({heading_count} occurrences); consolidate into a single section",
                    )

            notes_count = count_working_notes_bullets(text)
            entry["working_notes_bullets"] = notes_count
            if notes_count > MAX_WORKING_NOTES_BULLETS:
                report.add(
                    "warning",
                    "instructions",
                    rel,
                    f"Working notes has {notes_count} bullets (> {MAX_WORKING_NOTES_BULLETS}); prune or spill to .agents/notes/ or docs/",
                )

            if size > MAX_BYTES:
                report.add(
                    "warning",
                    "instructions",
                    rel,
                    f"size {size} bytes exceeds Codex 32 KiB default cap ({MAX_BYTES}); tail may be truncated",
                )
            elif size > WARN_BYTES:
                report.add(
                    "warning",
                    "instructions",
                    rel,
                    f"size {size} bytes exceeds Antigravity 24 KB per-file budget ({WARN_BYTES})",
                )
        elif rel in ("CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md"):
            kind = classify_pointer(rel, text)
            entry["kind"] = kind
            if kind == "full":
                report.add(
                    "warning",
                    "instructions",
                    rel,
                    f"contains full instructions ({size} bytes) instead of a thin pointer/stub to AGENTS.md",
                )
        elif rel == ".cursorrules":
            report.add(
                "warning",
                "instructions",
                rel,
                "legacy .cursorrules found; migrate unique prose to AGENTS.md or .cursor/rules/*.mdc",
            )

        report.instructions.append(entry)

    # Check .codex/*.md instruction-like files
    codex_dir = root / ".codex"
    if codex_dir.is_dir() and not is_outside_root(codex_dir, root_resolved):
        for md in sorted(codex_dir.glob("*.md")):
            if is_link_or_junction(md) and is_outside_root(md, root_resolved):
                continue
            rel = md.relative_to(root).as_posix()
            size = md.stat().st_size
            report.instructions.append({"path": rel, "bytes": size, "kind": "codex-markdown"})
            report.add("info", "instructions", rel, "Codex markdown file present; review for unique instructions")

    if "AGENTS.md" not in found_root_paths:
        report.add("warning", "instructions", "AGENTS.md", "missing canonical root AGENTS.md")
    elif "CLAUDE.md" not in found_root_paths:
        report.add(
            "info",
            "instructions",
            "CLAUDE.md",
            "absent — Claude Code v2.1.277+ falls back to AGENTS.md natively (add stub only for older versions)",
        )

    combined_root = root_bytes.get("AGENTS.md", 0) + root_bytes.get("AGENTS.override.md", 0)
    if "AGENTS.override.md" in found_root_paths and combined_root > MAX_BYTES:
        report.add(
            "warning",
            "instructions",
            "AGENTS.md+AGENTS.override.md",
            f"combined size {combined_root} bytes exceeds Codex 32 KiB cap ({MAX_BYTES})",
        )

    # Discover nested AGENTS.md / AGENTS.override.md (bounded walk, skipping links, vendor dirs, .gitignore, and --exclude)
    candidates: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS and not is_link_or_junction(current / d)
        )
        if current == root:
            continue
        for fname in ("AGENTS.md", "AGENTS.override.md"):
            if fname in filenames:
                fpath = current / fname
                rel = fpath.relative_to(root).as_posix()
                if not is_excluded(rel, excludes):
                    candidates.append((rel, fpath))

    ignored = git_ignored_paths(root, [rel for rel, _ in candidates])
    for rel, fpath in candidates:
        if rel in ignored:
            continue
        size = fpath.stat().st_size
        report.nested_agents.append({"path": rel, "bytes": size})
        if size > MAX_BYTES:
            report.add(
                "warning",
                "instructions",
                rel,
                f"nested file {size} bytes exceeds Codex 32 KiB cap ({MAX_BYTES})",
            )


def audit_rules(root: Path, root_resolved: Path, report: AuditReport) -> None:
    for rel_dir in RULE_DIRS:
        path = root / rel_dir
        if not path.exists() and not is_link_or_junction(path):
            continue
        if is_link_or_junction(path) and is_outside_root(path, root_resolved):
            report.add("warning", "safety", rel_dir, "symlink/junction points outside checkout; skipped")
            continue
        if not path.is_dir():
            continue

        files = [f for f in sorted(path.rglob("*")) if f.is_file() and not is_link_or_junction(f)]
        total_bytes = sum(f.stat().st_size for f in files)
        oversized: list[str] = []
        if rel_dir == ".agents/rules":
            for f in files:
                if f.stat().st_size > WARN_BYTES:
                    rel_f = f.relative_to(root).as_posix()
                    oversized.append(rel_f)
                    report.add(
                        "warning",
                        "rules",
                        rel_f,
                        f"rule file exceeds Antigravity 24 KB per-file budget ({f.stat().st_size} bytes)",
                    )
        report.rules.append({
            "path": rel_dir,
            "file_count": len(files),
            "total_bytes": total_bytes,
            "oversized": oversized,
        })


def audit_skills(root: Path, root_resolved: Path, report: AuditReport) -> None:
    real_non_empty_dirs: list[str] = []

    for rel_dir in SKILL_DIRS:
        path = root / rel_dir
        if not path.exists() and not is_link_or_junction(path):
            continue

        is_bridge = is_link_or_junction(path)
        entry: dict[str, Any] = {"path": rel_dir, "is_link": is_bridge}
        if is_bridge:
            outside = is_outside_root(path, root_resolved)
            entry["points_outside_repo"] = outside
            try:
                entry["target"] = os.readlink(path)
            except OSError:
                entry["target"] = str(path.resolve(strict=False))
            if outside:
                report.add(
                    "warning",
                    "safety",
                    rel_dir,
                    f"skill bridge points outside checkout ({entry['target']}); not traversed",
                )
            else:
                report.add("info", "skills", rel_dir, f"compatibility bridge link -> {entry['target']}")
            report.skills.append(entry)
            continue

        if not path.is_dir():
            continue

        skill_items: list[dict[str, Any]] = []
        for child in sorted(path.iterdir()):
            if child.name.startswith(".") or not child.is_dir() or is_link_or_junction(child):
                continue
            skill_md = child / "SKILL.md"
            if not skill_md.is_file():
                continue
            text = skill_md.read_text(encoding="utf-8", errors="replace")
            fm, err = parse_frontmatter(text)
            item: dict[str, Any] = {"name": child.name, "valid": err is None}
            if err:
                item["error"] = err
                report.add("error", "skills", f"{rel_dir}/{child.name}/SKILL.md", err)
            elif fm is not None:
                fm_name = fm.get("name", "")
                fm_desc = fm.get("description", "")
                if fm_name != child.name:
                    item["valid"] = False
                    report.add(
                        "error",
                        "skills",
                        f"{rel_dir}/{child.name}/SKILL.md",
                        f"frontmatter name {fm_name!r} does not match directory {child.name!r}",
                    )
                if not fm_desc:
                    item["valid"] = False
                    report.add(
                        "error",
                        "skills",
                        f"{rel_dir}/{child.name}/SKILL.md",
                        "missing frontmatter description",
                    )
            skill_items.append(item)

        entry["skill_count"] = len(skill_items)
        entry["skills"] = skill_items
        report.skills.append(entry)

        if skill_items:
            real_non_empty_dirs.append(rel_dir)

    if len(real_non_empty_dirs) > 1:
        report.add(
            "warning",
            "skills",
            ", ".join(real_non_empty_dirs),
            "multiple independent real skill directories contain skills; consolidate into .agents/skills/ and use a bridge for .claude/skills/",
        )


def normalize_transport(cfg: Any) -> str:
    if not isinstance(cfg, dict):
        return "unknown"
    raw_type = str(cfg.get("type", "")).strip().lower()
    if raw_type in ("streamable-http", "streamable_http", "http"):
        return "http"
    if raw_type == "sse":
        return "sse"
    if raw_type == "stdio":
        return "stdio"
    if "command" in cfg:
        return "stdio"
    if "url" in cfg or "serverUrl" in cfg or "http_url" in cfg:
        return "http"
    return "unknown"


def extract_mcp_servers(path: Path, fmt: str) -> tuple[dict[str, str], str | None]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if fmt == "toml":
        if tomllib is None:
            return {}, "Python 3.11+ required to parse TOML"
        try:
            data = tomllib.loads(raw)
        except Exception as exc:
            return {}, f"TOML parse error: {exc}"
        servers_obj = data.get("mcp_servers", {})
        if not isinstance(servers_obj, dict):
            return {}, None
        return {str(k): normalize_transport(v) for k, v in servers_obj.items()}, None

    try:
        data = json.loads(strip_jsonc(raw))
    except Exception as exc:
        return {}, f"JSON parse error: {exc}"

    if not isinstance(data, dict):
        return {}, "expected top-level JSON object"

    servers_obj = data.get("mcpServers")
    if not isinstance(servers_obj, dict):
        servers_obj = data.get("servers")
    if not isinstance(servers_obj, dict):
        return {}, None
    return {str(k): normalize_transport(v) for k, v in servers_obj.items()}, None


def audit_mcp(root: Path, root_resolved: Path, report: AuditReport) -> None:
    parsed_configs: list[tuple[str, dict[str, str]]] = []

    for rel, fmt, tool in MCP_CONFIGS:
        path = root / rel
        if not path.exists() and not is_link_or_junction(path):
            continue
        if is_link_or_junction(path) and is_outside_root(path, root_resolved):
            report.add("warning", "safety", rel, "symlink/junction points outside checkout; skipped")
            continue
        if not path.is_file():
            continue

        servers, err = extract_mcp_servers(path, fmt)
        entry: dict[str, Any] = {
            "path": rel,
            "tool": tool,
            "format": fmt,
            "servers": servers,
        }
        if err:
            entry["error"] = err
            report.add("error", "mcp", rel, err)
        else:
            parsed_configs.append((rel, servers))
        report.mcp_configs.append(entry)

    if len(parsed_configs) < 2:
        return

    all_servers: dict[str, dict[str, str]] = {}
    for rel, servers in parsed_configs:
        for name, transport in servers.items():
            all_servers.setdefault(name, {})[rel] = transport

    all_paths = [rel for rel, _ in parsed_configs]
    for name in sorted(all_servers):
        locations = all_servers[name]
        missing = [p for p in all_paths if p not in locations]
        transports = sorted(set(locations.values()))
        if missing:
            report.mcp_drift.append({
                "server": name,
                "kind": "missing_from_configs",
                "present_in": locations,
                "missing_from": missing,
            })
            report.add(
                "warning",
                "mcp",
                ", ".join(missing),
                f"MCP server {name!r} present in {', '.join(sorted(locations))} but missing from {', '.join(missing)}",
            )
        if len(transports) > 1:
            report.mcp_drift.append({
                "server": name,
                "kind": "transport_mismatch",
                "present_in": locations,
                "transports": transports,
            })
            report.add(
                "warning",
                "mcp",
                ", ".join(sorted(locations)),
                f"MCP server {name!r} has differing transports across configs: {locations}",
            )


def run_audit(target: Path, excludes: tuple[str, ...] = ()) -> AuditReport:
    root = target.resolve()
    report = AuditReport(root=str(root))
    audit_instructions(root, root, report, excludes=excludes)
    audit_rules(root, root, report)
    audit_skills(root, root, report)
    audit_mcp(root, root, report)
    return report


def format_text(report: AuditReport) -> str:
    lines: list[str] = [f"agent-hybridization audit v{report.version} — {report.root}", ""]

    lines.append("Instructions:")
    if not report.instructions:
        lines.append("  (none found)")
    for item in report.instructions:
        extras: list[str] = [f"{item['bytes']} B"]
        if "hybridization_version" in item:
            extras.append(f"block={item['hybridization_version']}")
        if "working_notes_bullets" in item:
            extras.append(f"notes={item['working_notes_bullets']}")
        if "kind" in item:
            extras.append(f"kind={item['kind']}")
        lines.append(f"  - {item['path']} ({', '.join(extras)})")

    if report.nested_agents:
        lines.append("Nested AGENTS files:")
        for item in report.nested_agents:
            lines.append(f"  - {item['path']} ({item['bytes']} B)")

    if report.rules:
        lines.append("Scoped rules:")
        for item in report.rules:
            lines.append(f"  - {item['path']} ({item['file_count']} file(s), {item['total_bytes']} B)")

    if report.skills:
        lines.append("Skills:")
        for item in report.skills:
            if item.get("is_link"):
                status = "OUTSIDE-REPO" if item.get("points_outside_repo") else "bridge"
                lines.append(f"  - {item['path']} ({status} -> {item.get('target', '?')})")
            else:
                lines.append(f"  - {item['path']} ({item.get('skill_count', 0)} skill(s))")

    if report.mcp_configs:
        lines.append("MCP configs:")
        for item in report.mcp_configs:
            if "error" in item:
                lines.append(f"  - {item['path']} [{item['tool']}]: ERROR ({item['error']})")
            else:
                lines.append(f"  - {item['path']} [{item['tool']}]: {len(item['servers'])} server(s)")

    lines.append("")
    if not report.findings:
        lines.append("Findings: none (clean).")
    else:
        lines.append("Findings:")
        for f in report.findings:
            lines.append(f"  [{f.severity.upper()}] ({f.category}) {f.path}: {f.message}")

    summary = report.to_dict()["summary"]
    lines.append("")
    lines.append(
        f"Summary: {summary['errors']} error(s), {summary['warnings']} warning(s), {summary['info']} info."
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit for AGENTS.md, skills, scoped rules, byte budgets, and MCP drift."
    )
    parser.add_argument("path", nargs="?", default=".", help="Target repository root (default: .)")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with status 1 if any warning or error is reported",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="Exclude matching relative POSIX paths when scanning nested AGENTS.md (repeatable)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    target = Path(args.path)
    if not target.is_dir():
        print(f"ERROR: target directory does not exist: {target}", file=sys.stderr)
        return 1

    report = run_audit(target, excludes=tuple(args.exclude))
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_text(report))

    if args.strict and any(f.severity in ("error", "warning") for f in report.findings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
