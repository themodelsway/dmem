import re
import unittest

from dmem.ui import server
from tests.support import StoreCase
from tests.ui.support import client

OUTSIDE = re.compile(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//|url\(\s*["']?(?:https?:)?//|@import""", re.I)
INLINE_STYLE = re.compile(r"""\sstyle\s*=""", re.I)
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\ssrc=)[^>]*>", re.I)


class PageTests(StoreCase):
    def test_page_has_its_parts(self):
        page = client().get("/").text
        for part in ('id="q"', 'id="scope"', 'id="by"', 'id="status"', 'id="matrix"', 'id="terms"', 'id="results"',
                     'id="record"', 'id="ov"', 'id="nav"', 'id="bulk"', 'id="del"', 'id="notice"', 'src="/static/app.js"', 'href="/static/app.css"'):
            self.assertIn(part, page)

    def test_not_finding_a_decision(self):
        page = client().get("/").text
        self.assertRegex(page, r'id="hnote" role="region" aria-labelledby="hnote-title"')
        for words in ("Not finding a decision?", "might have missed recording", "harvest decisions from this project's history", "[harvest]",
                      'frequency = "30d"', "background = false"):
            self.assertIn(words, page)
        script = client().get("/static/app.js").text
        for part in ('const NOTE_ASK = "Not finding a decision?"', "data-hnote", 'aria-controls="hnote"',
                     'aria-expanded="${noteOpen()}"', '"aria-expanded", String(open)', 'class="caret"',
                     'e.key === "Escape" && !$("hnote").hidden', "harvestMark"):
            self.assertIn(part, script)

    def test_static_files_are_served_with_their_types(self):
        test_client = client()
        for path, kind in (("/static/app.js", "javascript"), ("/static/app.css", "text/css")):
            with self.subTest(path=path):
                response = test_client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn(kind, response.headers["content-type"])

    def test_no_outside_urls_inline_scripts_or_inline_styles(self):
        for name in ("index.html", "app.js", "app.css"):
            text = (server.STATIC / name).read_text(encoding="utf-8")
            with self.subTest(file=name):
                self.assertIsNone(OUTSIDE.search(text), "the page loads nothing from other hosts")
                self.assertIsNone(INLINE_STYLE.search(text), "the CSP forbids inline style attributes")
                self.assertIsNone(INLINE_SCRIPT.search(text), "the CSP forbids inline scripts")

    def test_labels_the_spec_names(self):
        script = (server.STATIC / "app.js").read_text(encoding="utf-8")
        for label in ('"Generic"', '"Project-specific"', '"User"', '"Agent (approved by user)"', '"Agent (not approved by user)"', '"Not needed"'):
            self.assertIn(label, script)
        self.assertNotRegex(script, r'"(You|Agent \+ you|Shareable)"')

    def test_overview_heading_follows_the_number_of_projects(self):
        script = (server.STATIC / "app.js").read_text(encoding="utf-8")
        html = (server.STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="ovtitle"', html)
        self.assertIn('PROJECTS.length === 1 ? "Project overview" : "Overview by project"', script)
        self.assertNotIn("Concerns by project", html + script)

    def test_decided_by_has_short_labels_for_narrow_windows(self):
        script = (server.STATIC / "app.js").read_text(encoding="utf-8")
        style = (server.STATIC / "app.css").read_text(encoding="utf-8")
        for label in ('"All"', '"Agent (approved)"', '"Agent (not approved)"'):
            self.assertIn(label, script)
        self.assertNotIn("Agent alone", script)
        self.assertIn("max-width:1699px", style, "the short labels show below 1700 px")

    def test_asks_in_its_own_dialog_never_the_browsers(self):
        script = (server.STATIC / "app.js").read_text(encoding="utf-8")
        self.assertNotRegex(script, r"(?<![\w.])(confirm|alert|prompt)\(", "native popups are unstyled and default to OK")
        self.assertIn('data-dlg="keep" autofocus', script)

    def test_views_and_their_actions_are_named(self):
        script = (server.STATIC / "app.js").read_text(encoding="utf-8")
        for label in ('"Decisions"', '"To review"', '"Clean up"', '"In effect"', '"No longer in effect"', "Delete permanently",
                      '"No one"', "Confirm"):
            self.assertIn(label, script)


if __name__ == "__main__":
    unittest.main()
