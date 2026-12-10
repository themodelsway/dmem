"""Shared test helpers: repository paths, running a command in-process, home-folder cases, a fixed clock, a seeded id
source, a fake git, and a recorder of the files a block of code opens.

Helpers used by one test package only live in that package's `support.py`; a test module never imports another.
"""
import contextlib
import io
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "dmem"
PACKAGE_ROOT = PLUGIN_ROOT / "src" / "dmem"


def call(main: Callable[[list[str]], int | None], *argv: object, stdin: str | None = None) -> tuple[int, str, str]:
    """Run a command's `main` in-process; (exit status, stdout, stderr).

    Arguments are turned into strings, an argparse error (SystemExit) becomes its exit status, and with `stdin`
    standard input reads that text.
    """
    out, err = io.StringIO(), io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(err))
        if stdin is not None:
            stack.enter_context(mock.patch.object(sys, "stdin", io.StringIO(stdin)))
        try:
            code = main([str(a) for a in argv])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
    return code or 0, out.getvalue(), err.getvalue()


class HomeCase(unittest.TestCase):
    """A test case with its own empty data home (`self.home`), restored to the run-wide one afterwards."""

    def setUp(self) -> None:
        super().setUp()
        self.previous_home = os.environ.get("DMEM_HOME")
        self.home = Path(tempfile.mkdtemp(prefix="dmem-case-"))
        os.environ["DMEM_HOME"] = str(self.home)
        settings = REPO_ROOT / ".dmem"
        had_settings = settings.exists()
        self.addCleanup(lambda: self.assertTrue(had_settings or not settings.exists(),
                                                "this test wrote .dmem/ into the repository; give init a --cwd"))
        self.addCleanup(self._restore_home)

    def _restore_home(self) -> None:
        """Back to the run-wide test home."""
        if self.previous_home is None:
            os.environ.pop("DMEM_HOME", None)
        else:
            os.environ["DMEM_HOME"] = self.previous_home
        shutil.rmtree(self.home, ignore_errors=True)


class FixedClock:
    """A clock that returns a set UTC time and moves on by `step` each call (deterministic timestamps)."""

    def __init__(self, start: str = "2026-11-27T10:00:00+00:00", step: timedelta = timedelta(seconds=1)) -> None:
        self.current = datetime.fromisoformat(start)
        self.step = step

    def __call__(self) -> datetime:
        """The next time."""
        value = self.current
        self.current += self.step
        return value


def seeded_random(seed: int = 7) -> random.Random:
    """A random source with a fixed seed, for deterministic ids."""
    return random.Random(seed)


@contextlib.contextmanager
def fixed_time(start: str = "2026-11-27T10:00:00+00:00", seed: int = 7) -> Iterator[FixedClock]:
    """Inside the block, `base.now()` is a FixedClock and new ids come from a seeded source on that clock."""
    from dmem import base, ids  # pylint: disable=import-outside-toplevel  # after DMEM_HOME is set
    clock = FixedClock(start)
    previous_clock = base.set_clock(clock)
    previous_ids = ids.use_source(ids.UlidSource(lambda: int(clock.current.timestamp() * 1000), seeded_random(seed)))
    try:
        yield clock
    finally:
        base.set_clock(previous_clock)
        ids.use_source(previous_ids)


def utc(text: str) -> datetime:
    """A UTC datetime from an ISO string (helper for building expected values)."""
    return datetime.fromisoformat(text).astimezone(UTC)


def git_checkout(folder: Path, origin: str | None = None) -> Path:
    """A git repository with one commit in `folder` (created when missing), with `origin` when given."""
    folder.mkdir(parents=True, exist_ok=True)
    steps = [["init", "-q"], ["-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q",
                              "--allow-empty", "-m", "start"]]
    steps += [["remote", "add", "origin", origin]] if origin else []
    for argv in steps:
        subprocess.run(["git", "-C", str(folder), *argv], check=True, capture_output=True)
    return folder


def needs_git(case: unittest.TestCase, folder: Path, origin: str | None = None) -> Path:
    """A git checkout in `folder` (see `git_checkout`), or the test is skipped when git is missing."""
    if shutil.which("git") is None:
        case.skipTest("git is not installed")
    return git_checkout(folder, origin)


class FakeGit:
    """A stand-in for running `git`: answers from a table of {(folder, args): output}; anything else fails (None)."""

    def __init__(self, answers: Mapping[tuple[str, tuple[str, ...]], str]) -> None:
        self.answers = dict(answers)
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def __call__(self, args: Sequence[str], cwd: Path) -> str | None:
        """The recorded output of `git <args>` in `cwd`, or None when git would fail."""
        key = (str(cwd), tuple(args))
        self.calls.append(key)
        return self.answers.get(key)


class _OpenedFiles:
    """Process-wide audit hook (installed once) that records file and database opens while a recording is active."""

    active: list[list[str]] = []
    installed = False

    @classmethod
    def hook(cls, event: str, args: tuple[object, ...]) -> None:
        """Record the path of `open` and `sqlite3.connect` events."""
        if not cls.active or event not in ("open", "sqlite3.connect") or not args:
            return
        target = args[0]
        if isinstance(target, (str, bytes, os.PathLike)):
            cls.active[-1].append(os.fsdecode(target))


@contextlib.contextmanager
def opened_files() -> Iterator[list[str]]:
    """Record every file path opened (by `open` or `sqlite3.connect`) inside the block; yields the growing list."""
    if not _OpenedFiles.installed:
        sys.addaudithook(_OpenedFiles.hook)
        _OpenedFiles.installed = True
    seen: list[str] = []
    _OpenedFiles.active.append(seen)
    try:
        yield seen
    finally:
        _OpenedFiles.active.pop()


def fake_repo(folder: Path, roots: Sequence[str] = ("ROOT1",), remote: str | None = None, branch: str = "main",
              default: str | None = "main", shallow: bool = False) -> dict[tuple[str, tuple[str, ...]], str]:
    """The answers git would give for a repository whose top folder is `folder` (for FakeGit)."""
    top = str(folder.resolve())
    answers = {(top, ("rev-parse", "--is-shallow-repository", "--show-toplevel")):
               f"{'true' if shallow else 'false'}\n{top}",
               (top, ("rev-list", "--max-parents=0", "HEAD")): "\n".join(roots),
               (top, ("rev-parse", "--abbrev-ref", "HEAD")): branch}
    if remote:
        answers[(top, ("config", "--get", "remote.origin.url"))] = remote
    if default:
        answers[(top, ("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"))] = f"origin/{default}"
    return answers


def repos(*answers: Mapping[tuple[str, tuple[str, ...]], str]) -> FakeGit:
    """One FakeGit answering for several fake repositories."""
    merged: dict[tuple[str, tuple[str, ...]], str] = {}
    for item in answers:
        merged.update(item)
    return FakeGit(merged)


def sample_draft(**changes: object) -> dict[str, object]:
    """A valid raw draft; a change to None removes that field."""
    raw: dict[str, object] = {
        "title": "Option A for sync", "problem": "How should records sync between nodes?",
        "decision": "Use option A: each node polls once a minute.",
        "why": "Option B needs a server nobody runs.", "context": "Nodes keep copies of the same records and drift apart when offline.",
        "decided_by": "agent", "approved_by": "user", "topics": ["area-a/item-a"], "scope": "tech"}
    raw.update(changes)
    return {k: v for k, v in raw.items() if v is not None}


class StoreCase(HomeCase):
    """A HomeCase with an initialized data home and two empty project folders (`self.a`, `self.b`)."""

    def setUp(self) -> None:
        super().setUp()
        from dmem import operations  # pylint: disable=import-outside-toplevel  # after DMEM_HOME is set
        operations.init_home()
        self.a = self.home / "work" / "alpha"
        self.b = self.home / "work" / "beta"
        self.a.mkdir(parents=True)
        self.b.mkdir(parents=True)
        self.git = repos(fake_repo(self.a, ["ROOT-A"], "git@example.com:acme/alpha.git"),
                         fake_repo(self.b, ["ROOT-B"], "https://example.com/acme/beta"))


def refer(workspace: Path, *others: Path) -> None:
    """Make `workspace` refer to the projects at `others` (its `.dmem/config.toml`), each named by its folder."""
    folder = Path(workspace) / ".dmem"
    folder.mkdir(parents=True, exist_ok=True)
    lines = "".join(f'"{Path(o).name}" = "{Path(o).as_posix()}"\n' for o in others)
    (folder / "config.toml").write_text("[referred-projects]\n" + lines, encoding="utf-8")
