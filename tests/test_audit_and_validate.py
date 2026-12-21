"""Zero-dependency unit tests for scripts/validate.py and skills/hybridize-repo/scripts/audit.py."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT_PATH = ROOT / "skills" / "hybridize-repo" / "scripts" / "audit.py"
VALIDATE_PATH = ROOT / "scripts" / "validate.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


audit = load_module("hybridize_audit", AUDIT_PATH)
validate = load_module("hybridize_validate", VALIDATE_PATH)


def write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


class ValidateRepoTests(unittest.TestCase):
    def test_current_repo_passes_validation(self) -> None:
        errors, warnings = validate.validate_repo(ROOT)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_detects_missing_assets_and_bad_claude_pointer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", "# test\n\n" + validate.VERSION_MARKER + "\n")
            write_text(root / "CLAUDE.md", "Duplicated instructions\n" * 6)
            errors, _ = validate.validate_repo(root)
            self.assertTrue(any("missing skill file" in e for e in errors))
            self.assertTrue(any("CLAUDE.md must begin with @AGENTS.md" in e for e in errors))
            self.assertTrue(any("CLAUDE.md looks duplicated" in e for e in errors))

    def test_detects_forbidden_patterns_and_legacy_templates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "templates").mkdir()
            write_text(root / "docs" / "spec.md", "homelab's CLAUDE.md\nCo-Authored-By: Claude Fable 5\n")
            errors, _ = validate.validate_repo(root)
            self.assertTrue(any("legacy templates/" in e for e in errors))
            self.assertTrue(any("personal repo hardcode" in e for e in errors))
            self.assertTrue(any("hardcoded vendor Co-Authored-By" in e for e in errors))

    def test_detects_block_drift_and_size_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = root / "skills" / "hybridize-repo" / "assets"
            write_text(assets / "cross-agent-block.md", f"{validate.VERSION_MARKER}\n## Cross-agent conventions\n- rule\n")
            big_body = "x" * (validate.WARN_BYTES + 100)
            write_text(root / "AGENTS.md", f"# big\n\n{validate.VERSION_MARKER}\n{big_body}\n")
            errors, warnings = validate.validate_repo(root)
            self.assertTrue(any("drifted from skills/hybridize-repo/assets/cross-agent-block.md" in e for e in errors))
            self.assertTrue(any("Antigravity per-file budget" in w for w in warnings))


class AuditCliTests(unittest.TestCase):
    def test_audit_current_repo_is_clean_strict(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(AUDIT_PATH), str(ROOT), "--strict", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["summary"]["errors"], 0)
        self.assertEqual(data["summary"]["warnings"], 0)

    def test_empty_repo_reports_missing_agents_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = audit.run_audit(Path(tmp))
            self.assertTrue(
                any(f.severity == "warning" and f.path == "AGENTS.md" for f in report.findings)
            )

    def test_clean_v2_repo_with_pure_fallback_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "AGENTS.md",
                "# Demo\n\n"
                f"{audit.VERSION_MARKER}\n"
                "## Cross-agent conventions\n- single source\n\n"
                "## Working notes\n- 2026-12-21 — initial note\n",
            )
            write_text(
                root / ".agents" / "skills" / "demo" / "SKILL.md",
                "---\nname: demo\ndescription: Demo skill.\n---\n# Demo\n",
            )
            report = audit.run_audit(root)
            data = report.to_dict()
            self.assertEqual(data["summary"]["errors"], 0)
            self.assertEqual(data["summary"]["warnings"], 0)
            self.assertEqual(data["summary"]["info"], 1)  # CLAUDE.md absent fallback note

    def test_detects_legacy_pointers_v1_block_and_oversized_agents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = "\n".join(f"- 2026-12-01 — bullet {i}" for i in range(12))
            padding = "a" * (audit.MAX_BYTES + 200)
            write_text(
                root / "AGENTS.md",
                f"# Legacy\n\n## Cross-agent conventions\n- old\n\n## Working notes\n{notes}\n\n{padding}\n",
            )
            write_text(root / "CLAUDE.md", "# Full legacy Claude instructions\nLots of rules.\n")
            write_text(root / "GEMINI.md", "# Legacy Gemini instructions\n")
            write_text(root / ".github" / "copilot-instructions.md", "A" * 400 + " AGENTS.md")
            write_text(root / ".cursorrules", "legacy cursor rules\n")

            report = audit.run_audit(root)
            messages = [f.message for f in report.findings]
            self.assertTrue(any("uses v1 Cross-agent conventions" in m for m in messages))
            self.assertTrue(any("Working notes has 12 bullets" in m for m in messages))
            self.assertTrue(any("exceeds Codex 32 KiB default cap" in m for m in messages))
            self.assertTrue(any("contains full instructions" in m for m in messages))
            self.assertTrue(any("legacy .cursorrules found" in m for m in messages))

    def test_detects_nested_agents_and_combined_override_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", f"{audit.VERSION_MARKER}\n" + "a" * 20_000)
            write_text(root / "AGENTS.override.md", "b" * 20_000)
            write_text(root / "packages" / "web" / "AGENTS.md", "# Web\n")
            write_text(root / "node_modules" / "ignored" / "AGENTS.md", "# Ignored\n")

            report = audit.run_audit(root)
            nested_paths = [n["path"] for n in report.nested_agents]
            self.assertEqual(nested_paths, ["packages/web/AGENTS.md"])
            self.assertTrue(
                any(f.path == "AGENTS.md+AGENTS.override.md" for f in report.findings)
            )

    def test_detects_dual_real_skill_dirs_and_bad_skill_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / ".agents" / "skills" / "alpha" / "SKILL.md",
                "---\nname: alpha\ndescription: Valid skill.\n---\n",
            )
            write_text(
                root / ".claude" / "skills" / "beta" / "SKILL.md",
                "---\nname: wrong-name\ndescription:\n---\n",
            )
            report = audit.run_audit(root)
            self.assertTrue(
                any("multiple independent real skill directories" in f.message for f in report.findings)
            )
            self.assertTrue(
                any("does not match directory 'beta'" in f.message for f in report.findings)
            )
            self.assertTrue(
                any("missing frontmatter description" in f.message for f in report.findings)
            )

    def test_detects_mcp_drift_across_json_jsonc_and_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / ".mcp.json",
                json.dumps({
                    "mcpServers": {
                        "shared": {"command": "uvx", "args": ["srv"]},
                        "claude-only": {"type": "streamable-http", "url": "https://example.com/mcp"},
                    }
                }),
            )
            write_text(
                root / ".vscode" / "mcp.json",
                """{
                  // JSONC comment in VS Code config
                  "servers": {
                    "shared": {
                      "type": "sse",
                      "url": "https://example.com/sse", /* trailing comma */
                    },
                  },
                }""",
            )
            write_text(
                root / ".codex" / "config.toml",
                """
[mcp_servers.shared]
command = "uvx"
args = ["srv"]

[mcp_servers.claude-only]
url = "https://example.com/mcp"
""",
            )
            report = audit.run_audit(root)
            drift_kinds = {(d["server"], d["kind"]) for d in report.mcp_drift}
            self.assertIn(("claude-only", "missing_from_configs"), drift_kinds)
            self.assertIn(("shared", "transport_mismatch"), drift_kinds)

    def test_detects_oversized_antigravity_rule_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", f"{audit.VERSION_MARKER}\n# Ok\n")
            write_text(root / ".agents" / "rules" / "huge.md", "r" * (audit.WARN_BYTES + 10))
            report = audit.run_audit(root)
            self.assertTrue(
                any(f.category == "rules" and f.path == ".agents/rules/huge.md" for f in report.findings)
            )

    def test_strict_flag_exits_nonzero_on_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, str(AUDIT_PATH), tmp, "--strict"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)

    def test_skips_gitignored_and_excluded_nested_agents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            write_text(root / ".gitignore", "local/\n")
            write_text(root / "AGENTS.md", f"{audit.VERSION_MARKER}\n# Root\n")
            write_text(root / "local" / "upstream" / "AGENTS.md", "u" * (audit.MAX_BYTES + 10))
            write_text(root / "docs" / "versions" / "old" / "AGENTS.md", "v" * (audit.MAX_BYTES + 10))
            write_text(root / "packages" / "app" / "AGENTS.md", "# App\n")

            report = audit.run_audit(root, excludes=("docs/versions/*",))
            nested_paths = [n["path"] for n in report.nested_agents]
            self.assertEqual(nested_paths, ["packages/app/AGENTS.md"])
            self.assertEqual(report.to_dict()["summary"]["warnings"], 0)

    def test_working_notes_counts_only_top_level_and_excludes_archive_link(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lines = [f"- 2026-12-21 — top-level {i}\n  - indented sub-bullet {i}" for i in range(10)]
            lines.append("- Older notes archived in `.agents/notes/working-notes-archive.md`.")
            write_text(
                root / "AGENTS.md",
                f"# Demo\n\n{audit.VERSION_MARKER}\n## Cross-agent conventions\n- ok\n\n"
                "## Working notes\n\n" + "\n".join(lines) + "\n",
            )
            report = audit.run_audit(root)
            agents_entry = next(i for i in report.instructions if i["path"] == "AGENTS.md")
            self.assertEqual(agents_entry["working_notes_bullets"], 10)
            self.assertFalse(
                any("Working notes has" in f.message for f in report.findings)
            )

    def test_detects_stale_v1_comment_and_duplicate_headings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(
                root / "AGENTS.md",
                f"# Demo\n\n{audit.VERSION_MARKER}\n"
                "## Cross-agent conventions\n- a\n\n"
                "## Cross-agent conventions\n- b\n\n"
                "## Working notes\n<!-- Append short dated notes here -->\n- 2026-12-21 — note 1\n\n"
                "## Working notes\n- 2026-12-21 — note 2\n",
            )
            report = audit.run_audit(root)
            messages = [f.message for f in report.findings]
            self.assertTrue(any("stale v1 Working notes HTML comment" in m for m in messages))
            self.assertTrue(any("duplicate '## Cross-agent conventions' heading" in m for m in messages))
            self.assertTrue(any("duplicate '## Working notes' heading" in m for m in messages))

    def test_parses_multiline_yaml_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_text(root / "AGENTS.md", f"# Demo\n\n{audit.VERSION_MARKER}\n")
            write_text(
                root / ".agents" / "skills" / "block-scalar" / "SKILL.md",
                "---\n"
                "name: block-scalar\n"
                "description: |\n"
                "  First line of block scalar.\n"
                "  Second line with colon: still valid.\n"
                "---\n# Block\n",
            )
            write_text(
                root / ".agents" / "skills" / "quoted-multiline" / "SKILL.md",
                "---\n"
                "name: quoted-multiline\n"
                'description: "First quoted line\n'
                "second line without indent\n"
                'third line."\n'
                "---\n# Quoted\n",
            )
            write_text(
                root / ".agents" / "skills" / "folded-strip" / "SKILL.md",
                "---\n"
                "name: folded-strip\n"
                "description: >-\n"
                "  Folded stripped description.\n"
                "---\n# Folded\n",
            )
            report = audit.run_audit(root)
            data = report.to_dict()
            self.assertEqual(data["summary"]["errors"], 0)
            self.assertEqual(data["summary"]["warnings"], 0)
            skill_items = {s["name"]: s for s in report.skills[0]["skills"]}
            self.assertTrue(skill_items["block-scalar"]["valid"])
            self.assertTrue(skill_items["quoted-multiline"]["valid"])
            self.assertTrue(skill_items["folded-strip"]["valid"])


if __name__ == "__main__":
    unittest.main()
