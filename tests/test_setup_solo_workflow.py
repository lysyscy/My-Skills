"""Behavioral checks for setup-solo-workflow skill and templates."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "setup-solo-workflow"
TEMPLATES_DIR = SKILL_DIR / "templates"


def parse_pre_commit_hooks(yaml_text: str) -> dict[str, dict[str, str]]:
    """Extract hook id -> {files, exclude, entry, pass_filenames} via stdlib."""
    hooks: dict[str, dict[str, str]] = {}
    current_id: str | None = None
    for raw_line in yaml_text.splitlines():
        line = raw_line.rstrip()
        id_match = re.match(r"^\s*-\s+id:\s+(\S+)\s*$", line)
        if id_match:
            current_id = id_match.group(1)
            hooks[current_id] = {}
            continue
        if re.match(r"^\s*-\s+repo:\s+", line):
            current_id = None
            continue
        if current_id is None:
            continue
        kv_match = re.match(r"^\s+(files|exclude|entry|pass_filenames):\s*(.+?)\s*$", line)
        if kv_match:
            key, val = kv_match.group(1), kv_match.group(2)
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            hooks[current_id][key] = val
    return hooks


def hook_matches(hook: dict[str, str], rel_path: str) -> bool:
    files_pat = hook.get("files")
    if files_pat and not re.search(files_pat, rel_path):
        return False
    exclude_pat = hook.get("exclude")
    if exclude_pat and re.search(exclude_pat, rel_path):
        return False
    return True


class SetupSoloWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        cls.agents_text = (TEMPLATES_DIR / "AGENTS.example.md").read_text(encoding="utf-8")
        cls.pre_commit_text = (TEMPLATES_DIR / "pre-commit-config.example.yaml").read_text(
            encoding="utf-8"
        )

    def test_all_skill_and_test_files_use_lf_only(self):
        for path in SKILL_DIR.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"\r\n", path.read_bytes(), str(path))
        self.assertNotIn(b"\r\n", Path(__file__).read_bytes())

    def test_all_templates_referenced_and_relative_links_exist(self):
        for path in TEMPLATES_DIR.iterdir():
            if path.is_file():
                self.assertIn(f"templates/{path.name}", self.skill_text, path.name)
        for link in re.findall(r"\[[^]]+\]\(([^)]+)\)", self.skill_text):
            if not re.match(r"(?:[a-z]+:)?//", link) and not link.startswith("#"):
                self.assertTrue((SKILL_DIR / link).exists(), link)

    def test_tool_configs_parse_and_exclude_scratch(self):
        ruff_cfg = tomllib.loads(
            (TEMPLATES_DIR / "ruff-pyproject.example.toml").read_text(encoding="utf-8")
        )
        self.assertIn(".scratch", ruff_cfg["tool"]["ruff"]["extend-exclude"])
        self.assertIn(".scratch", ruff_cfg["tool"]["ty"]["src"]["exclude"])

        oxlint_cfg = json.loads(
            (TEMPLATES_DIR / "oxlintrc.example.json").read_text(encoding="utf-8")
        )
        self.assertIn(".scratch/**", oxlint_cfg["ignorePatterns"])

    def test_pre_commit_credential_hooks_cover_scratch(self):
        hooks = parse_pre_commit_hooks(self.pre_commit_text)
        block_env = hooks["block-env"]
        self.assertTrue(hook_matches(block_env, ".env.local"))
        self.assertTrue(hook_matches(block_env, ".scratch/.env"))
        self.assertTrue(hook_matches(block_env, ".scratch/prod.env"))
        self.assertFalse(hook_matches(block_env, ".env.example"))
        self.assertFalse(hook_matches(block_env, "sub/.env.example"))

        betterleaks = hooks["betterleaks"]
        self.assertNotIn("exclude", betterleaks)
        self.assertTrue(hook_matches(betterleaks, ".scratch/secret.txt"))
        self.assertTrue(hook_matches(betterleaks, "src/app.py"))

    def test_pre_commit_non_credential_hooks_exclude_scratch_and_match_sources(self):
        hooks = parse_pre_commit_hooks(self.pre_commit_text)
        builtin_ids = [
            "check-merge-conflict",
            "check-json",
            "check-toml",
            "end-of-file-fixer",
            "trailing-whitespace",
            "mixed-line-ending",
            "fix-byte-order-marker",
        ]
        for hook_id in builtin_ids:
            hook = hooks[hook_id]
            self.assertFalse(hook_matches(hook, ".scratch/notes.json"), hook_id)
            self.assertFalse(hook_matches(hook, "dist/bundle.js"), hook_id)
            self.assertTrue(hook_matches(hook, "src/data.json"), hook_id)

        self.assertFalse(hook_matches(hooks["fix-byte-order-marker"], "scripts/run.ps1"))
        self.assertFalse(hook_matches(hooks["ruff"], ".scratch/debug.py"))
        self.assertTrue(hook_matches(hooks["ruff"], "src/app.py"))
        self.assertFalse(hook_matches(hooks["oxlint"], ".scratch/debug.ts"))
        self.assertTrue(hook_matches(hooks["oxlint"], "src/app.ts"))

    def test_cli_commands_and_template_boundaries(self):
        self.assertNotRegex(self.skill_text, r"\bruff\s+--add-noqa\b")
        self.assertNotRegex(self.skill_text, r"\bty\s+--exclude\b")
        self.assertIn("uv run --locked ruff check --add-noqa", self.skill_text)
        self.assertIn("uv run --locked ty check --exclude", self.skill_text)
        self.assertIn("ty check --baseline", self.skill_text)
        self.assertIn("golangci-lint", self.skill_text)
        self.assertIn("Base + Local Hook Adapter", self.skill_text)
        self.assertIn("Docs-Ops", self.skill_text)

        self.assertIn("<择一：Day-0 | Baseline | Mature>", self.agents_text)
        self.assertIn("<择一：Repo-Scoped | Package-Scoped>", self.agents_text)
        self.assertIn("<择一：维护/低侵入模式 | 全权主导模式>", self.agents_text)
        self.assertIn("go test -failfast ./...", self.agents_text)
        self.assertIn("pytest -x -q --tb=short", self.agents_text)
        self.assertIn("vitest run --bail=1 --reporter=dot", self.agents_text)
        self.assertNotIn("Readiness Check", self.agents_text)
        self.assertNotIn("CLAUDE.md", self.agents_text)
        self.assertNotIn(".artifacts/runs", self.agents_text)
        self.assertNotIn("T0 ", self.agents_text)

    def test_single_scratch_contract_and_retired_artifact_lifecycle(self):
        for retired in (".artifacts/runs", "artifact_lifecycle.py", "managed_runs"):
            self.assertNotIn(retired, self.skill_text)
            self.assertNotIn(retired, self.agents_text)

        self.assertIn("scratch_dirs", self.skill_text)
        self.assertIn("stale_days: 14", self.skill_text)
        self.assertIn("workstation/components/artifact-cleanup/config.json", self.skill_text)
        self.assertIn(r"D:\_quarantine", self.skill_text)
        self.assertIn("Package-Scoped", self.skill_text)
        self.assertIn("Day-0", self.skill_text)

        gitignore_lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("/.scratch/", gitignore_lines)
        self.assertNotIn("/.artifacts/runs/", gitignore_lines)

        self.assertFalse((ROOT / "tools" / "artifact_lifecycle.py").exists())
        self.assertFalse((ROOT / "tools" / "_vendor" / "setup_solo_workflow").exists())
        self.assertFalse((ROOT / "docs" / "guides" / "artifact-lifecycle.md").exists())

        manifest = json.loads(
            (ROOT / "tools" / "audit" / "directory-manifest.json").read_text(encoding="utf-8")
        )
        self.assertNotIn(".artifacts", manifest["hard_protected"])
        dirs_by_path = {entry["path"]: entry for entry in manifest["directories"]}
        self.assertNotIn(".artifacts", dirs_by_path)
        self.assertEqual(dirs_by_path[".scratch"]["git_policy"], "ignored")

        doc_paths = [
            ROOT / "AGENTS.md",
            ROOT / "CONTRIBUTING.md",
            ROOT / "README.md",
            ROOT / "docs" / "architecture.md",
            *(ROOT / "docs" / "agents").glob("*.md"),
            *(ROOT / "docs" / "guides").glob("*.md"),
        ]
        for doc_path in doc_paths:
            text = doc_path.read_text(encoding="utf-8")
            self.assertNotIn("artifact-lifecycle.md", text, str(doc_path))
            self.assertNotIn(".artifacts/runs", text, str(doc_path))
            for link in re.findall(r"\[[^]]+\]\(([^)]+)\)", text):
                target = link.split("#", 1)[0]
                if not target or re.match(r"(?:[a-z]+:)?//", target):
                    continue
                self.assertTrue((doc_path.parent / target).exists(), f"{doc_path}: {link}")

        handoff_ref = (
            ROOT / "skills" / "project-handoff" / "references" / "handoff.md"
        ).read_text(encoding="utf-8")
        self.assertIn(".scratch/<effort>/handoff.md", handoff_ref)
        self.assertIn(r"D:\_quarantine", handoff_ref)
        self.assertIn("docs/status.md", handoff_ref)

    def test_ruff_template_live_scratch_exclusion_and_ratchet(self):
        ruff_bin = shutil.which("ruff")
        if ruff_bin is None:
            self.skipTest("ruff executable not on PATH")
        with tempfile.TemporaryDirectory(prefix="ssw-ruff-") as tmp:
            root = Path(tmp)
            shutil.copy(TEMPLATES_DIR / "ruff-pyproject.example.toml", root / "pyproject.toml")
            (root / ".scratch").mkdir()
            (root / "legacy").mkdir()
            (root / "src").mkdir()
            (root / ".scratch" / "bad.py").write_text("import os\n", encoding="utf-8")
            (root / "legacy" / "old.py").write_text("import sys\n", encoding="utf-8")
            (root / "src" / "ok.py").write_text("VALUE = 1\n", encoding="utf-8")

            first = subprocess.run(
                [ruff_bin, "check", "."],
                cwd=root,
                text=True,
                capture_output=True,
                encoding="utf-8",
            )
            self.assertNotEqual(first.returncode, 0)
            self.assertIn("old.py", first.stdout)
            self.assertNotIn(".scratch", first.stdout)

            ratchet = subprocess.run(
                [ruff_bin, "check", "--add-noqa", "legacy/old.py"],
                cwd=root,
                text=True,
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(ratchet.returncode, 0, ratchet.stderr)

            second = subprocess.run(
                [ruff_bin, "check", "."],
                cwd=root,
                text=True,
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)


if __name__ == "__main__":
    unittest.main()
