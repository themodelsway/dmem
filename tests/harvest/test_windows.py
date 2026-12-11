"""harvest spec: anchors, redaction and window ids (`dmem/harvest/windows.py`)."""
import unittest
from pathlib import Path

from dmem.harvest import windows
from dmem.harvest.sources import Source, Turn


def source(kind: str = "claude-transcript") -> Source:
    return Source(kind, Path("/data/s1.jsonl"))


class AnchorTests(unittest.TestCase):
    def test_question_and_answer(self):
        turns = [Turn("assistant", "ask", "Which option? Options: A; B", anchor="t1"),
                 Turn("user", "answer", "User chose: A", at="2026-11-01T10:00:00Z", anchor="t1")]
        (found,) = windows.conversation(source(), turns)
        self.assertEqual((found["signal"], found["at"], found["precision"]), ("ask-answer", "2026-11-01T10:00:00Z", "exact"))
        self.assertIn("Which option?", found["text"])
        self.assertIn("User answered: User chose: A", found["text"])

    def test_plan_approved_and_refused(self):
        turns = [Turn("assistant", "plan", "Step 1: use option A", anchor="p1"),
                 Turn("user", "plan-result", "approved", anchor="p1"),
                 Turn("assistant", "plan", "Step 1: use option B", anchor="p2"),
                 Turn("user", "plan-result", "refused", anchor="p2", failed=True)]
        found = windows.conversation(source(), turns)
        self.assertEqual([w["signal"] for w in found], ["plan-approval"])
        self.assertIn("option A", found[0]["text"])

    def test_rule_keeps_the_agent_text_before_it(self):
        turns = [Turn("assistant", "text", "I used option B here."),
                 Turn("user", "text", "Always use option A, never option B.", anchor="u9")]
        (found,) = windows.conversation(source(), turns)
        self.assertEqual(found["signal"], "rule")
        self.assertTrue(found["text"].startswith("Agent: I used option B here.\nUser: Always use option A"))

    def test_short_approval_only_after_a_proposal(self):
        proposal = [Turn("assistant", "text", "I recommend option A."), Turn("user", "text", "yes", anchor="u1")]
        plain = [Turn("assistant", "text", "Done with the rename."), Turn("user", "text", "ok", anchor="u1")]
        self.assertEqual([w["signal"] for w in windows.conversation(source(), proposal)], ["approval"])
        self.assertEqual(windows.conversation(source(), plain), [])

    def test_ordinary_message_is_not_a_window(self):
        self.assertEqual(windows.conversation(source(), [Turn("user", "text", "Rename this variable.")]), [])

    def test_ids_are_stable_and_text_is_capped(self):
        turns = [Turn("user", "text", "Always use option A. " + "x " * 2000, anchor="u1")]
        first, again = windows.conversation(source(), turns), windows.conversation(source(), turns)
        self.assertEqual(first[0]["id"], again[0]["id"])
        self.assertRegex(first[0]["id"], r"^W-[0-9A-F]{16}$")
        self.assertLessEqual(len(first[0]["text"]), windows.MAX_CHARS)
        self.assertEqual(len(first[0]["source"]["hash"]), 64)


class RedactionTests(unittest.TestCase):
    def test_secrets_are_replaced(self):
        cases = {"api_key = sk-abcdefghijklmnopqrstuvwx": ["sk-abc"],
                 "token: ghp_abcdefghijklmnopqrstuvwxyz0123": ["ghp_"],
                 "aws " + "AKIA" + "ABCDEFGHIJKLMNOP here": ["AKIAABCD"],   # split: a whole fake key trips gitleaks
                 "mail someone@example.com now": ["someone@"],
                 "password=hunter2 and more": ["hunter2"],
                 "id 0123456789abcdef0123456789abcdef!": ["0123456789abcdef0123"],
                 "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc\n-----END RSA " + "PRIVATE KEY-----": ["MIIabc"],
                 "jwt eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.abcdefghijk": ["eyJhbGci"]}
        for text, gone in cases.items():
            with self.subTest(text=text[:20]):
                clean = windows.redact(text)
                for piece in gone:
                    self.assertNotIn(piece, clean)

    def test_home_folder_is_hidden(self):
        clean = windows.redact(str(Path.home() / "work" / "file.py"))
        self.assertTrue(clean.startswith("~"))


class ClippedSecretTests(unittest.TestCase):
    def test_a_secret_crossing_the_clip_is_gone(self):
        value = "fakevalue" + "x" * 600
        said = f'Set password = "{value}" and I recommend option A.'
        turns = [Turn("assistant", "text", said), Turn("user", "text", "Always use option A.", anchor="u1")]
        (found,) = windows.conversation(source(), turns)
        self.assertNotIn("xxxxxxxxxx", found["text"])
        self.assertIn("option A", found["text"])

    def test_a_private_key_crossing_the_clip_is_gone(self):
        key = "-----BEGIN RSA " + "PRIVATE KEY-----\n" + "QUJD" * 200 + "\n-----END RSA " + "PRIVATE KEY-----"
        turns = [Turn("assistant", "text", f"{key}\nI recommend option A."),
                 Turn("user", "text", "Always use option A.", anchor="u1")]
        (found,) = windows.conversation(source(), turns)
        self.assertNotIn("QUJDQUJD", found["text"])


class StructuredSecretTests(unittest.TestCase):
    """Secrets in JSON, YAML and env form, with quoted, multiword and multiline values."""

    CASES = {
        "json, quoted name, multiword value": ('{"password": "correct horse battery staple", "user": "x"}',
                                               "correct horse", '"user": "x"'),
        "json, escaped quote": ("{'client_secret': 'a b\\'c d'}", "c d", "client_secret"),
        "json, multiline value": ('"token": "first line\nsecond line"', "second line", '"token"'),
        "env, prefixed name": ("DB_PASSWORD=hunter2 next", "hunter2", "next"),
        "yaml block": ("password: |\n  line one\n  line two\nnext: ok", "line two", "next: ok"),
        "list item": ("api-key: abc123, other: 1", "abc123", "other: 1"),
    }

    def test_each_value_is_redacted_and_the_rest_kept(self):
        for name, (text, secret, kept) in self.CASES.items():
            with self.subTest(name):
                clean = windows.redact(text)
                self.assertNotIn(secret, clean)
                self.assertIn("[redacted]", clean)
                self.assertIn(kept, clean)

    def test_prose_that_names_a_secret_word_is_kept(self):
        for text in ("We decided the token budget matters.", "Use the passwordless login."):
            self.assertEqual(windows.redact(text), text)


class DocumentTests(unittest.TestCase):
    def test_sections_split_by_level(self):
        text = "# T\n\n## One\nbody one\n### Sub\nsub body\n## Two\nbody two\n"
        self.assertEqual(windows.sections(text, 2), [("One", "body one\n### Sub\nsub body"), ("Two", "body two")])
