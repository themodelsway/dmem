"""Committed (or committable) files must contain nothing personal: no home paths, user name, email or phone number."""
import getpass
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO_ROOT

HOME_PATH = re.compile("/" + "Users/|/" + "home/[a-z]|C:" + r"\\Users", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@(?!example\.)[\w-]+\.(?:com|net|org|io|dev|ai)\b")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,2}[ -])?\(?\d{3}\)?[ -]\d{3}[ -]\d{4}(?!\d)")
SKIP_SUFFIX = {".png", ".jpg", ".pdf", ".pyc", ".sqlite"}
SELF = Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()


def personal_terms() -> list[str]:
    """The contributor's login name and git email, when known (read at test time, never stored)."""
    terms = [getpass.getuser()]
    email = subprocess.run(["git", "config", "user.email"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if email.stdout.strip():
        terms.append(email.stdout.strip())
    return [t for t in terms if len(t) >= 4]


def problems(path: Path, terms: list[str]) -> list[str]:
    """Line numbers and reasons for personal content in one file."""
    found = []
    for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
        if HOME_PATH.search(line) or EMAIL.search(line) or PHONE.search(line):
            found.append(f"{n}: home path, email or phone")
        found += [f"{n}: personal term" for t in terms if t.lower() in line.lower()]
    return found


def committable() -> list[Path]:
    """Every file git would commit; fails rather than scanning nothing when git cannot list them."""
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO_ROOT, capture_output=True,
                         text=True, check=True).stdout
    files = [REPO_ROOT / f for f in out.splitlines() if (REPO_ROOT / f).is_file()
             and (REPO_ROOT / f).suffix not in SKIP_SUFFIX and f != SELF]
    if not files:
        raise AssertionError("git listed no committable files, so nothing would be checked")
    return files


class NoPersonalDataTests(unittest.TestCase):
    def test_committable_files(self):
        terms = personal_terms()
        bad = {str(f.relative_to(REPO_ROOT)): p for f in committable() if (p := problems(f, terms))}
        self.assertEqual(bad, {}, "personal content in committable files")

    def test_a_planted_leak_is_caught(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as handle:
            handle.write("see " + "/" + "Users/someone/notes\nmail someone@" + "acme.com\n")
        self.assertEqual(len(problems(Path(handle.name), [])), 2)


class LocalOnlyFolderTests(unittest.TestCase):
    def test_maintainer_notes_and_open_changes_are_git_ignored(self):
        rules = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for folder in ("/review/", "/openspec/changes/"):
            self.assertIn(folder, rules)
