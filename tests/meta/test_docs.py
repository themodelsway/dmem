"""Every `dmem ...` command written in the docs and skills names real subcommands and options on that exact subcommand."""
import argparse
import re
import shlex
import unittest

from dmem.cli import main as cli
from tests.support import PLUGIN_ROOT, REPO_ROOT

DOCS = [REPO_ROOT / "README.md", REPO_ROOT / "AGENTS.md", PLUGIN_ROOT / "README.md", *(REPO_ROOT / "docs").rglob("*.md"),
        *(PLUGIN_ROOT / "skills").glob("*/SKILL.md")]
SPAN = re.compile(r"`(dmem [^`]+)`")


def subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    """{name: parser} of a parser's subcommands."""
    for action in parser._actions:  # pylint: disable=protected-access
        if isinstance(action, argparse._SubParsersAction):  # pylint: disable=protected-access
            return dict(action.choices)
    return {}


def parsers(parser: argparse.ArgumentParser, path: str = "dmem") -> list[tuple[str, argparse.ArgumentParser]]:
    """(command path, parser) of every subcommand, at any depth."""
    found = []
    for name, child in subparsers(parser).items():
        found += [(f"{path} {name}", child), *parsers(child, f"{path} {name}")]
    return found


def options(parser: argparse.ArgumentParser) -> dict[str, bool]:
    """{option string: whether it takes a value} for every option the parser accepts."""
    return {s: a.nargs != 0 for a in parser._actions for s in a.option_strings}  # pylint: disable=protected-access


def check(words: list[str]) -> str | None:
    """None when the written command is real, else what is wrong."""
    parser = cli.build_parser()
    allowed = options(parser)
    skip = False
    for word in words[1:]:
        if skip:                       # the value of the option before it
            skip = False
            continue
        subs = subparsers(parser)
        if word in subs:
            parser = subs[word]
            allowed |= options(parser)
        elif word.startswith("-") and word != "-":
            name = word.split("=")[0]
            if name not in allowed:
                return f"unknown option {word}"
            skip = allowed[name] and "=" not in word
        elif subs and word not in subs:
            return f"unknown subcommand {word}"
    return None


MANUAL = [REPO_ROOT / "docs" / "manual.md", *sorted((REPO_ROOT / "docs" / "guides").glob("*.md"))]


class ManualTests(unittest.TestCase):
    """The manual pages name every command, subcommand and option the parser defines."""

    def test_every_command_and_option_is_documented(self):
        manual = "\n".join(page.read_text(encoding="utf-8") for page in MANUAL)
        missing = []
        for path, parser in parsers(cli.build_parser()):
            if f"`{path}" not in manual:
                missing.append(path)
            missing += [f"{path} {o}" for o in options(parser) if o not in ("-h", "--help") and o not in manual]
        self.assertEqual(missing, [], "add these to docs/manual.md or docs/guides/")

    def test_every_guide_is_listed_in_the_manual(self):
        manual = (REPO_ROOT / "docs" / "manual.md").read_text(encoding="utf-8")
        for guide in MANUAL[1:]:
            self.assertIn(f"guides/{guide.name}", manual)


def anchors(page) -> set[str]:
    """The heading anchors of a Markdown page, as GitHub makes them."""
    headings = re.findall(r"^#+ (.+)$", page.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in headings}


class TrustBoundaryTests(unittest.TestCase):
    """project-isolation spec: the docs say where output goes and that the hooks run under the host's permissions."""

    def test_each_page_states_the_boundary(self):
        for page in (REPO_ROOT / "README.md", PLUGIN_ROOT / "README.md", REPO_ROOT / "docs" / "manual.md"):
            text = " ".join(page.read_text(encoding="utf-8").split())
            with self.subTest(page=page.name):
                self.assertIn("dmem sends nothing anywhere", text)
                self.assertRegex(text, r"goes (in)?to the agent session")

    def test_readme_names_the_hook_permissions_and_how_to_turn_them_off(self):
        text = " ".join((REPO_ROOT / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("under its own hook permissions rather than the agent's sandbox", text)
        self.assertIn('"disableAllHooks": true', text)


class LinkTests(unittest.TestCase):
    def test_every_relative_link_and_anchor_resolves(self):
        broken = []
        for page in [REPO_ROOT / "README.md", PLUGIN_ROOT / "README.md", *(REPO_ROOT / "docs").rglob("*.md")]:
            text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if target.startswith("http"):
                    continue
                path, _, anchor = target.partition("#")
                dest = (page.parent / path).resolve() if path else page
                if not dest.exists() or (anchor and dest.suffix == ".md" and anchor not in anchors(dest)):
                    broken.append(f"{page.name}: {target}")
        self.assertEqual(broken, [])


class WrittenCommandTests(unittest.TestCase):
    def test_every_written_command_exists(self):
        found = 0
        for doc in DOCS:
            for span in SPAN.findall(doc.read_text(encoding="utf-8")):
                if "..." in span or "…" in span:
                    continue
                found += 1
                with self.subTest(doc=doc.name, command=span):
                    self.assertIsNone(check(shlex.split(span)))
        self.assertGreater(found, 15)

    def test_every_help_example_exists(self):
        found = 0
        for path, parser in parsers(cli.build_parser()):
            for example in re.findall(r"example: (dmem [^(\n]+)", parser.epilog or ""):
                found += 1
                with self.subTest(command=path):
                    self.assertIsNone(check(shlex.split(example)))
        self.assertGreater(found, 20)

    def test_every_argument_has_help(self):
        missing = [f"{path} {a.dest}" for path, parser in parsers(cli.build_parser()) for a in parser._actions  # pylint: disable=protected-access
                   if a.help is None and not isinstance(a, argparse._SubParsersAction)]  # pylint: disable=protected-access
        self.assertEqual(missing, [])

    def test_a_wrong_option_is_caught(self):
        self.assertEqual(check(["dmem", "show", "7F3K", "--topic", "x"]), "unknown option --topic")
        self.assertEqual(check(["dmem", "frobnicate"]), "unknown subcommand frobnicate")
