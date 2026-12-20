"""Repo-wide structural invariants preventing silent retention of obsolete files."""

from collections import deque
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

ACTIVE_ROOT_FILES = (
    "AGENTS.md",
    "README.md",
    "CONTRIBUTING.md",
    ".github/workflows/tests.yml",
    "pyproject.toml",
)

MD_LINK_START_RE = re.compile(r"\[[^\]]+\]\(")
TITLE_SUFFIX_RE = re.compile(r"""\s+(?:"[^"]*"|'[^']*')\s*$""")
EXTERNAL_URL_RE = re.compile(r"^(?:https?://|mailto:)", re.IGNORECASE)
WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[/\\]")
PATH_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:\.\.?/)?[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)"
)


def list_active_tracked_files(root: Path) -> set[str]:
    """Return tracked and non-ignored repo files currently present on disk."""
    raw = subprocess.check_output(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "core.quotepath=false",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        text=True,
        encoding="utf-8",
    )
    return {
        PurePosixPath(line).as_posix()
        for line in raw.splitlines()
        if line and (root / line).is_file()
    }


def strip_fenced_code_blocks(text: str) -> str:
    """Remove triple-backtick and triple-tilde fenced blocks from Markdown text."""
    out: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        stripped = line.lstrip()
        if fence is None:
            if stripped.startswith("```"):
                fence = "```"
                continue
            if stripped.startswith("~~~"):
                fence = "~~~"
                continue
            out.append(line)
        elif stripped.startswith(fence):
            fence = None
    return "\n".join(out)


def _iter_raw_markdown_links(text: str) -> list[str]:
    """Extract raw Markdown link destinations, supporting balanced parentheses."""
    links: list[str] = []
    for match in MD_LINK_START_RE.finditer(text):
        i = match.end()
        depth = 1
        in_angle = i < len(text) and text[i] == "<"
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch in "\r\n":
                break
            if ch == "\\" and i + 1 < len(text):
                i += 2
                continue
            if in_angle:
                if ch == ">":
                    in_angle = False
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    links.append(text[match.end() : i])
                    break
            i += 1
    return links


def iter_markdown_link_targets(text: str) -> list[tuple[str, str]]:
    """Return (raw_link, clean_target) pairs from Markdown links outside code fences."""
    results: list[tuple[str, str]] = []
    for raw_match in _iter_raw_markdown_links(strip_fenced_code_blocks(text)):
        raw = raw_match.strip()
        cleaned = TITLE_SUFFIX_RE.sub("", raw).strip()
        if cleaned.startswith("<") and cleaned.endswith(">"):
            cleaned = cleaned[1:-1].strip()
        target = re.split(r"[#?]", cleaned, maxsplit=1)[0].strip()
        results.append((raw, target))
    return results


def is_host_absolute_path(target: str) -> bool:
    return (
        target.lower().startswith("file:")
        or Path(target).is_absolute()
        or bool(WINDOWS_DRIVE_RE.match(target))
        or target.startswith(("/", "\\"))
    )


def find_markdown_link_violations(
    root: Path, tracked_files: Iterable[str]
) -> list[str]:
    """Check every tracked .md file for host-local absolute or broken relative links."""
    root_resolved = root.resolve()
    violations: list[str] = []
    for rel in sorted(tracked_files):
        if not rel.endswith(".md"):
            continue
        doc_path = root / rel
        text = doc_path.read_text(encoding="utf-8")
        for raw, target in iter_markdown_link_targets(text):
            if not target or EXTERNAL_URL_RE.match(target):
                continue
            if is_host_absolute_path(target):
                violations.append(
                    f"{rel}: host-local absolute link {raw!r}; "
                    "replace with a repo-relative path or inline code"
                )
                continue
            resolved = (doc_path.parent / target).resolve()
            if not resolved.exists() or not resolved.is_relative_to(root_resolved):
                violations.append(
                    f"{rel}: broken or out-of-repo relative link {raw!r}; "
                    "point to an existing path inside the repository or remove the dead reference"
                )
    return violations


def _read_utf8_or_none(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def _normalize_candidate(base_dir: str, candidate: str) -> str:
    joined = posixpath.join(base_dir, candidate) if base_dir else candidate
    normalized = posixpath.normpath(joined)
    return normalized[2:] if normalized.startswith("./") else normalized


def extract_tracked_file_references(
    rel_path: str, text: str, tracked_set: set[str]
) -> set[str]:
    """Return tracked files explicitly referenced by rel_path."""
    parent_dir = PurePosixPath(rel_path).parent.as_posix()
    if parent_dir == ".":
        parent_dir = ""
    found: set[str] = set()

    if rel_path.endswith(".md"):
        for _, target in iter_markdown_link_targets(text):
            if not target or EXTERNAL_URL_RE.match(target) or is_host_absolute_path(target):
                continue
            resolved = _normalize_candidate(parent_dir, target.replace("\\", "/"))
            if resolved in tracked_set:
                found.add(resolved)

    scan_text = strip_fenced_code_blocks(text) if rel_path.endswith(".md") else text
    for match in PATH_TOKEN_RE.finditer(scan_text):
        token = match.group(1).rstrip(".,;:")
        for candidate in (
            _normalize_candidate("", token),
            _normalize_candidate(parent_dir, token),
        ):
            if candidate in tracked_set:
                found.add(candidate)

    return found


def active_roots(tracked_set: set[str]) -> list[str]:
    roots = [f for f in ACTIVE_ROOT_FILES if f in tracked_set]
    for f in sorted(tracked_set):
        parts = f.split("/")
        if len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md":
            roots.append(f)
    return roots


def find_reachability_violations(
    root: Path, tracked_files: Iterable[str]
) -> list[str]:
    """Ensure active roots reach all docs/ and tools/ files and no archive/unrun tests exist."""
    tracked_set = {PurePosixPath(f).as_posix() for f in tracked_files}
    violations: list[str] = []

    for rel in sorted(tracked_set):
        parts = rel.split("/")
        if rel.startswith("docs/archive/"):
            violations.append(
                f"{rel}: retired archive file in active tree; "
                "delete it (history lives in Git)"
            )
        elif len(parts) >= 4 and parts[0] == "skills" and parts[2] == "tests":
            violations.append(
                f"{rel}: unrun skill-local test outside root tests/; "
                "move active tests into tests/ or delete obsolete tests"
            )

    visited: set[str] = set()
    queue: deque[str] = deque(active_roots(tracked_set))
    visited.update(queue)

    while queue:
        current = queue.popleft()
        text = _read_utf8_or_none(root / current)
        if text is None:
            continue
        for ref in sorted(extract_tracked_file_references(current, text, tracked_set)):
            if ref not in visited:
                visited.add(ref)
                queue.append(ref)

    for rel in sorted(tracked_set):
        if rel.startswith("docs/archive/"):
            continue
        if (rel.startswith("docs/") or rel.startswith("tools/")) and rel not in visited:
            violations.append(
                f"{rel}: unreachable from active roots; "
                "link it from an active entry doc/workflow or delete the obsolete file"
            )

    return violations


class RepoStructuralInvariantsTest(unittest.TestCase):
    def test_tracked_markdown_links_are_relative_and_exist(self):
        tracked = list_active_tracked_files(ROOT)
        violations = find_markdown_link_violations(ROOT, tracked)
        self.assertEqual(violations, [], "\n".join(violations))

    def test_active_roots_reach_all_docs_and_tools_without_archives(self):
        tracked = list_active_tracked_files(ROOT)
        violations = find_reachability_violations(ROOT, tracked)
        self.assertEqual(violations, [], "\n".join(violations))

    def test_markdown_link_check_rejects_host_absolute_and_broken_relative_links(self):
        with tempfile.TemporaryDirectory(prefix="repo-inv-links-") as tmp:
            root = Path(tmp)
            (root / "docs").mkdir()
            (root / "docs" / "ok.md").write_text("# OK\n", encoding="utf-8")
            (root / "docs" / "ok_(v2).md").write_text("# OK v2\n", encoding="utf-8")
            (root / "README.md").write_text(
                "\n".join(
                    [
                        "[ok](docs/ok.md)",
                        "[ok-paren](docs/ok_(v2).md)",
                        "[ext](https://example.com)",
                        "Inline host path `D:/dev/tooling/ok.md` is allowed.",
                        "[win](D:/dev/tooling/foo.md)",
                        "[posix](/etc/hosts)",
                        "[uri](file:///C:/secret.md)",
                        "[missing](docs/nope.md)",
                        "[missing-paren](docs/foo_(old).md)",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            tracked = {"README.md", "docs/ok.md", "docs/ok_(v2).md"}
            violations = find_markdown_link_violations(root, tracked)
            self.assertEqual(len(violations), 5, violations)
            joined = "\n".join(violations)
            self.assertIn("D:/dev/tooling/foo.md", joined)
            self.assertIn("/etc/hosts", joined)
            self.assertIn("file:///C:/secret.md", joined)
            self.assertIn("replace with a repo-relative path or inline code", joined)
            self.assertIn("docs/nope.md", joined)
            self.assertIn("docs/foo_(old).md", joined)
            self.assertIn("point to an existing path inside the repository", joined)

    def test_reachability_check_rejects_orphan_doc_archive_and_unrun_skill_tests(self):
        with tempfile.TemporaryDirectory(prefix="repo-inv-reach-") as tmp:
            root = Path(tmp)
            for rel in (
                "docs/linked.md",
                "docs/nested.md",
                "docs/orphan.md",
                "docs/test-only.md",
                "docs/archive/old.md",
                "tools/stale.py",
                "skills/demo/SKILL.md",
                "skills/demo/tests/test_unrun.py",
                "tests/test_demo.py",
            ):
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# placeholder\n", encoding="utf-8")

            (root / "AGENTS.md").write_text(
                "See [linked](docs/linked.md).\n\n```text\ndocs/orphan.md\ntools/stale.py\n```\n",
                encoding="utf-8",
            )
            (root / "docs" / "linked.md").write_text(
                "See [nested](nested.md).\n", encoding="utf-8"
            )
            (root / "tests" / "test_demo.py").write_text(
                'DOC = "docs/test-only.md"\n', encoding="utf-8"
            )

            tracked = {
                "AGENTS.md",
                "docs/linked.md",
                "docs/nested.md",
                "docs/orphan.md",
                "docs/test-only.md",
                "docs/archive/old.md",
                "tools/stale.py",
                "skills/demo/SKILL.md",
                "skills/demo/tests/test_unrun.py",
                "tests/test_demo.py",
            }
            violations = find_reachability_violations(root, tracked)
            joined = "\n".join(violations)
            self.assertIn("docs/orphan.md", joined)
            self.assertIn("docs/test-only.md", joined)
            self.assertIn("tools/stale.py", joined)
            self.assertIn("docs/archive/old.md", joined)
            self.assertIn("skills/demo/tests/test_unrun.py", joined)
            self.assertNotIn("docs/linked.md", joined)
            self.assertNotIn("docs/nested.md", joined)


if __name__ == "__main__":
    unittest.main()
