"""Committed (or committable) files must contain nothing personal and be of an allowed type; `tools/privacy_scan.py`
holds the patterns and also scans a commit range and the plugin as shipped."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO_ROOT
from tools import privacy_scan as scan


def committable() -> list[str]:
    """Every file git would commit, relative to the repository; fails rather than scanning nothing."""
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO_ROOT, capture_output=True,
                         text=True, check=True).stdout
    files = [f for f in out.splitlines() if (REPO_ROOT / f).is_file()]
    if not files:
        raise AssertionError("git listed no committable files, so nothing would be checked")
    return files


def repository(folder: Path) -> Path:
    """A throw-away git repository with a neutral author."""
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    for key, value in (("user.name", "Tester"), ("user.email", "tester@example.com"), ("commit.gpgsign", "false")):
        subprocess.run(["git", "-C", str(folder), "config", key, value], check=True)
    return folder


def commit(folder: Path, files: dict[str, str | None], message: str) -> None:
    """Write (or, for None, delete) files and commit them."""
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            path.unlink()
        else:
            path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(folder), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(folder), "commit", "-q", "-m", message], check=True)


class NoPersonalDataTests(unittest.TestCase):
    def test_committable_files(self):
        terms = scan.personal_terms()
        bad = {}
        for name in committable():
            if found := scan.check(name, (REPO_ROOT / name).read_text(encoding="utf-8", errors="ignore"), terms):
                bad[name] = found
        self.assertEqual(bad, {}, "personal content or a file type that is not allowed")

    def test_a_planted_leak_is_caught(self):
        text = "see " + "/" + "Users/someone/notes\nmail someone@" + "acme.com\n"
        self.assertEqual(len(scan.problems(text, [])), 2)

    def test_data_files_are_not_allowed(self):
        for name in ("tests/fixtures/session.jsonl", "notes/export.csv", "dmem.sqlite", "shot.png", "dump.txt"):
            self.assertEqual(scan.check(name, "", []), ["file type not allowed"], name)
        for name in ("tests/test_x.py", "docs/manual.md", "tools/.gitkeep", ".githooks/pre-commit", "LICENSE"):
            self.assertEqual(scan.check(name, "", []), [], name)


class HistoryScanTests(unittest.TestCase):
    def test_a_leak_removed_later_is_still_found_and_the_plugin_is_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = repository(Path(tmp) / "repo")
            commit(repo, {"README.md": "hello\n"}, "start")
            commit(repo, {"docs/a.md": "mail someone@" + "acme.com\n", "trace.jsonl": "{}\n"}, "leak")
            commit(repo, {"docs/a.md": "clean\n", "trace.jsonl": None}, "clean up")
            finds = scan.scan_range("HEAD", [], cwd=repo)
            self.assertEqual(sorted(f.split("@")[0] for f in finds), ["docs/a.md", "trace.jsonl"])
            self.assertEqual(scan.scan_range("HEAD~1..HEAD", [], cwd=repo), [])
            commit(repo, {"plugins/dmem/skills/x/SKILL.md": "from " + "/" + "home/someone\n"}, "plugin")
            self.assertEqual(len(scan.scan_plugin("HEAD", [], cwd=repo)), 1)

    def test_a_range_names_its_tip(self):
        self.assertEqual([scan.tip("v1..HEAD"), scan.tip("v1...main"), scan.tip("HEAD")], ["HEAD", "main", "HEAD"])


class LocalOnlyFolderTests(unittest.TestCase):
    def test_maintainer_notes_and_open_changes_are_git_ignored(self):
        rules = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for folder in ("/review/", "/openspec/changes/"):
            self.assertIn(folder, rules)


if __name__ == "__main__":
    unittest.main()
