"""agent-skills spec: the skill files, their front matter, the shared preflight block and the text rules."""
import re
import unittest

from dmem import render
from dmem.cli import main
from tests.support import PLUGIN_ROOT, REPO_ROOT

COMMANDS = "|".join(sorted(main.build_parser()._subparsers._group_actions[0].choices))  # pylint: disable=protected-access
"""Every `dmem` subcommand: a line for the user may name dmem, but never one of its commands."""
SKILLS = ("recall-decisions", "capture-decision", "harvest-decisions", "curate-decisions")
SHARED = re.compile(r"<!-- shared:(\w+) -->\n(.*?)<!-- /shared:\1 -->", re.S)
AGENT_NAMES = ("claude", "codex", "chatgpt", "openai", "anthropic", "gpt", "gemini", "copilot", "cursor", "opus",
               "sonnet", "haiku")


def skill_text(name: str) -> str:
    """The text of one skill's SKILL.md."""
    return (PLUGIN_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def front_matter(text: str) -> dict[str, str]:
    """The `key: value` lines between the opening `---` lines."""
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if match is None:
        return {}
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def shared_blocks(text: str) -> dict[str, str]:
    """{block name: content} of the shared blocks in a skill."""
    return dict(SHARED.findall(text))


def agent_words(text: str) -> list[str]:
    """The names of specific agent products or models that appear as words in the text."""
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    return [name for name in AGENT_NAMES if name in words]


class SkillFileTests(unittest.TestCase):
    def test_exactly_the_four_skills_ship_in_the_plugin(self):
        found = sorted(p.name for p in (PLUGIN_ROOT / "skills").iterdir() if p.is_dir())
        self.assertEqual(found, sorted(SKILLS))
        self.assertFalse((REPO_ROOT / "skills").exists())

    def test_front_matter_names_the_folder_and_describes_when_to_load(self):
        for name in SKILLS:
            meta = front_matter(skill_text(name))
            self.assertEqual(meta.get("name"), name)
            self.assertGreater(len(meta.get("description", "")), 80, name)

    def test_shared_blocks_are_the_same_in_every_skill(self):
        for block in ("preflight", "talking"):
            found = [shared_blocks(skill_text(name)).get(block) for name in SKILLS]
            with self.subTest(block=block):
                self.assertIsNotNone(found[0])
                self.assertTrue(all(b == found[0] for b in found), f"the shared:{block} blocks differ")

    def test_no_line_for_the_user_claims_the_data_never_leaves(self):
        for name in SKILLS:
            for line in skill_text(name).splitlines():
                if line.lstrip().startswith(">"):
                    self.assertNotRegex(line.lower(), r"only here|stays on|never leaves|sends nothing", name)

    def test_preflight_covers_every_setup_answer(self):
        block = shared_blocks(skill_text(SKILLS[0]))["preflight"]
        for word in ("dmem status --setup", "`ok`", "`not-initialized`", "`store-error`", "dmem init", "uv run --project"):
            self.assertIn(word, block)

    def test_a_blocked_setup_gives_the_user_the_command_to_run(self):
        block = shared_blocks(skill_text(SKILLS[0]))["preflight"]
        self.assertIn("> The decision memory has to be set up once from your own terminal", block)
        self.assertIn('`uv run --project "<plugin folder>" dmem init`', block)

    def test_no_agent_product_is_named(self):
        for name in SKILLS:
            self.assertEqual(agent_words(skill_text(name)), [], name)

    def test_a_named_agent_is_caught(self):
        self.assertEqual(agent_words("Ask Codex to run it"), ["codex"])
        self.assertEqual(agent_words("encodex claudette"), [])

    def test_lines_for_the_user_name_no_command_or_file(self):
        for name in SKILLS:
            for line in skill_text(name).splitlines():
                if line.lstrip().startswith(">"):
                    self.assertNotRegex(line, rf"`|\bdmem (?:{COMMANDS})\b|\.json|\.md|/", f"{name}: {line.strip()}")


class SkillRuleTests(unittest.TestCase):
    def test_recall_scans_then_reads_in_full(self):
        text = skill_text("recall-decisions")
        self.assertIn("--format text", text)
        self.assertRegex(text, r"`dmem show D-\w+ D-\w+`")
        self.assertIn("direction_of_use", text)

    def test_capture_gives_the_three_answers_and_their_actions(self):
        text = skill_text("capture-decision")
        for answer, action in (("Change of mind", "supersedes"), ("Different situation", "context"), ("Slip", "do not record")):
            self.assertRegex(text, rf"\*\*{answer}:\*\*[^\n]*{action}")
        self.assertRegex(text, r"same answer:\*\* record with a `reaffirms` link to it, without asking")

    def test_capture_checks_the_draft_and_reads_close_candidates(self):
        text = skill_text("capture-decision")
        self.assertIn("pipe it to `dmem check -`", text)
        self.assertIn("`same_problem` is true, or `score` is 0.5 or more", text)

    def test_capture_rules_for_who_decided(self):
        text = skill_text("capture-decision")
        self.assertIn("picking your recommended option", text)
        self.assertIn("`decided_by: agent/<model>` with `approved_by: user`", text)
        self.assertIn("`decided_by: user`", text)

    def test_harvest_names_every_step(self):
        text = skill_text("harvest-decisions")
        for command in ("dmem harvest scan", "dmem harvest windows --limit 10", "dmem harvest ingest -", "dmem confirm",
                        "dmem check -", "dmem recall --review unreviewed"):
            self.assertIn(command, text)
        self.assertIn("more than 50 windows", text)
        self.assertIn("drop the draft; the decision is already recorded", text)

    def test_harvest_quotes_the_offer_word_for_word(self):
        text = skill_text("harvest-decisions")
        quoted = " ".join(line[2:] for line in text.splitlines() if line.startswith("> I might have missed")
                          or (line.startswith("> ") and "I ask every" in line)
                          or line.startswith("> decisions from our recent") or line.startswith("> it finds")
                          or line.startswith("> often, or not at all"))
        self.assertEqual(quoted, render.HARVEST_QUESTION.replace("{period}", "<period>"))
        self.assertIn("> " + render.harvest_done(3), text)
        self.assertIn(render.harvest_done(1), text)
        for command in ("dmem harvest later", "dmem harvest schedule"):
            self.assertIn(command, text)

    def test_curate_prunes_only_after_a_dry_run_and_a_yes(self):
        text = skill_text("curate-decisions")
        self.assertLess(text.index("Run the prune without `--apply`"), text.index("Only after a clear yes"))
        for command in ("dmem project link", "dmem topics merge", "dmem confirm", "dmem retract"):
            self.assertIn(command, text)

    def test_capture_title_rule_and_topics(self):
        text = skill_text("capture-decision")
        self.assertIn("Title: the choice and what it solves", text)
        self.assertIn("| Weak (only the choice) | Strong (the choice and what it solves) |", text)
        self.assertIn("run `dmem topics` first", text)
