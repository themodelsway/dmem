"""Helpers for the command tests: a fresh data home with two project folders outside git, each set up by `dmem init`
as its own project."""
import json

from dmem.cli import main as cli
from tests.support import HomeCase, call, sample_draft


class CliCase(HomeCase):
    """A data home made by `dmem init`, with project folders `self.a` (alpha) and `self.b` (beta)."""

    def setUp(self) -> None:
        super().setUp()
        self.a = self.home / "work" / "alpha"
        self.b = self.home / "work" / "beta"
        self.a.mkdir(parents=True)
        self.b.mkdir(parents=True)
        for folder in (self.a, self.b):
            code, _, err = self.dmem("init", "--cwd", folder)
            assert code == 0, err

    def dmem(self, *argv: object, stdin: str | None = None) -> tuple[int, str, str]:
        """Run `dmem` in-process; (status, stdout, stderr)."""
        return call(cli.main, *argv, stdin=stdin)

    def json_of(self, *argv: object, stdin: str | None = None) -> dict:
        """Run `dmem` and parse its JSON output (the command must succeed)."""
        code, out, err = self.dmem(*argv, stdin=stdin)
        assert code == 0, err
        return json.loads(out)

    def record(self, folder, **changes: object) -> dict:
        """Record one decision in a project folder; its output item."""
        return self.json_of("record", "-", "--cwd", folder, stdin=json.dumps(sample_draft(**changes)))["items"][0]
