"""Helpers for the harvest tests: a throw-away Claude Code and Codex home with generic, synthetic history."""
import json
import os
from pathlib import Path

from tests.cli.support import CliCase


def write_lines(path: Path, records: list[dict]) -> Path:
    """Write JSON lines, creating folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def claude_record(kind: str, cwd: Path, uuid: str, content, at: str = "2026-11-01T10:00:00Z") -> dict:
    """One Claude Code transcript record."""
    return {"type": kind, "cwd": str(cwd), "timestamp": at, "uuid": uuid,
            "message": {"role": kind, "content": content}}


def ask_and_answer(cwd: Path) -> list[dict]:
    """A transcript where the agent asks which sync option to use and the user picks option A."""
    question = {"type": "tool_use", "id": "t1", "name": "AskUserQuestion",
                "input": {"questions": [{"question": "Which sync option should we use?",
                                         "options": [{"label": "Option A (recommended)"}, {"label": "Option B"}]}]}}
    return [claude_record("user", cwd, "u1", "Help me pick a sync option for the nodes."),
            claude_record("assistant", cwd, "a1", [{"type": "text", "text": "Two options fit."}, question]),
            claude_record("user", cwd, "u2", [{"type": "tool_result", "tool_use_id": "t1",
                                               "content": "User chose: Option A (recommended)"}],
                          at="2026-11-01T10:01:00Z")]


class HarvestCase(CliCase):
    """A CliCase with CLAUDE_CONFIG_DIR and CODEX_HOME pointing into the test home."""

    def setUp(self) -> None:
        super().setUp()
        self.claude = self.home / "agent-a"
        self.codex = self.home / "agent-b"
        for name, value in (("CLAUDE_CONFIG_DIR", self.claude), ("CODEX_HOME", self.codex)):
            previous = os.environ.get(name)
            os.environ[name] = str(value)
            self.addCleanup(self._restore, name, previous)

    @staticmethod
    def _restore(name: str, previous: str | None) -> None:
        if previous is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = previous

    def transcript(self, folder: Path, records: list[dict], name: str = "s1") -> Path:
        """Write a Claude Code transcript for a project folder (in a folder not named after it)."""
        return write_lines(self.claude / "projects" / "elsewhere" / f"{name}.jsonl", records)

    def windows(self, folder: Path, limit: int = 50) -> dict:
        """`dmem harvest windows` for a folder."""
        return self.json_of("harvest", "windows", "--cwd", folder, "--limit", limit)
