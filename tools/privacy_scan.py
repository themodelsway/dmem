"""Scan for personal content: the files git would commit, every file a commit range touched, the plugin as shipped.

    uv run python tools/privacy_scan.py [RANGE]

RANGE is a git revision range (default: all of HEAD's history), such as `v0.1.0..HEAD` for a release. Every file
added or changed by a commit in the range is checked as it was in that commit, so content added and later removed is
still found; then every file under `plugins/dmem/` at the range's tip, which is what a user installs. A file must be
of an allowed type and hold no home-folder path, email address, phone number, or the contributor's login name or git
email (read at run time, never stored). Exit status 1 names each find; 0 means nothing was found.
"""
from __future__ import annotations

import getpass
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "plugins/dmem/"
HOME_PATH = re.compile("/" + "Users/|/" + "home/[a-z]|C:" + r"\\Users", re.I)
EMAIL = re.compile(r"\b[\w.+-]+@(?!example\.)[\w-]+\.(?:com|net|org|io|dev|ai)\b")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,2}[ -])?\(?\d{3}\)?[ -]\d{3}[ -]\d{4}(?!\d)")
# The kinds of file the repository holds. Data a test needs is built in a temporary folder, so a transcript, a
# database, an export or an image is never committed; adding a type here is a reviewed decision.
ALLOWED_SUFFIXES = {".py", ".md", ".json", ".toml", ".yaml", ".js", ".css", ".html", ".lock"}
ALLOWED_NAMES = {".gitkeep", ".gitignore", ".gitleaksignore", ".gitattributes", ".python-version", ".pylintrc", "LICENSE", "pre-commit"}
# This file and its test hold the patterns themselves.
EXEMPT = {"tools/privacy_scan.py", "tests/meta/test_no_personal.py"}


def git(*args: str, cwd: Path = REPO_ROOT) -> str:
    """Output of one git command; fails loudly, so a scan never passes by reading nothing."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          encoding="utf-8", errors="replace").stdout


def personal_terms(cwd: Path = REPO_ROOT) -> list[str]:
    """The contributor's login name and git email, when known and long enough to mean something."""
    terms = [getpass.getuser()]
    email = subprocess.run(["git", "config", "user.email"], cwd=cwd, capture_output=True, text=True, check=False)
    if email.stdout.strip():
        terms.append(email.stdout.strip())
    return [t for t in terms if len(t) >= 4]


def allowed(path: str) -> bool:
    """Whether a file of this name may be committed."""
    name = PurePosixPath(path).name
    return name in ALLOWED_NAMES or PurePosixPath(path).suffix in ALLOWED_SUFFIXES


def problems(text: str, terms: list[str]) -> list[str]:
    """Line numbers and reasons for personal content in one file's text."""
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if HOME_PATH.search(line) or EMAIL.search(line) or PHONE.search(line):
            found.append(f"{n}: home path, email or phone")
        found += [f"{n}: personal term" for t in terms if t.lower() in line.lower()]
    return found


def check(path: str, text: str, terms: list[str]) -> list[str]:
    """Every find for one file: its type, then its content."""
    if path in EXEMPT:
        return []
    return ([] if allowed(path) else ["file type not allowed"]) + problems(text, terms)


def blob(ref: str, cwd: Path) -> str:
    """A file's text by blob id, or by `revision:path`."""
    return git("cat-file", "-p", ref, cwd=cwd)


def touched(rev: str, cwd: Path) -> list[tuple[str, str]]:
    """(path, blob id) of the files a commit added or changed, against its first parent (all, for a root commit)."""
    out = git("diff-tree", "-r", "--root", "--no-commit-id", "--raw", "--no-abbrev", "--diff-filter=AM", "-m",
              "--first-parent", rev, cwd=cwd)
    rows = (line.split("\t", 1) for line in out.splitlines() if line.startswith(":"))
    return sorted({(path, meta.split()[3]) for meta, path in rows})


def scan_range(spec: str, terms: list[str], cwd: Path = REPO_ROOT) -> list[str]:
    """Finds in every file version the commits of a range added or changed, as `path@commit:line: reason`."""
    finds, seen = [], set()
    for rev in git("rev-list", "--reverse", spec, cwd=cwd).split():
        for path, key in touched(rev, cwd):
            if (path, key) not in seen:
                seen.add((path, key))
                finds += [f"{path}@{rev[:9]}:{p}" for p in check(path, blob(key, cwd), terms)]
    return finds


def scan_plugin(rev: str, terms: list[str], cwd: Path = REPO_ROOT) -> list[str]:
    """Finds in every file of the plugin folder at a revision, which is what a user installs."""
    finds = []
    for path in git("ls-tree", "-r", "--name-only", rev, "--", PLUGIN, cwd=cwd).splitlines():
        finds += [f"{path}@{rev}:{p}" for p in check(path, blob(f"{rev}:{path}", cwd), terms)]
    return finds


def tip(spec: str) -> str:
    """The newest revision a range names (`A..B` gives B; a single revision is itself)."""
    end = spec.split("..")[-1].lstrip(".")
    return end or "HEAD"


def main(argv: list[str]) -> int:
    """Scan the range given (default all of HEAD), then the plugin at its tip; print finds, exit 1 when any."""
    spec = argv[0] if argv else "HEAD"
    terms = personal_terms()
    finds = scan_range(spec, terms) + scan_plugin(tip(spec), terms)
    for find in finds:
        print(find)
    print(f"{len(finds)} find(s) in {spec} and in {PLUGIN} at {tip(spec)}", file=sys.stderr)
    return 1 if finds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
