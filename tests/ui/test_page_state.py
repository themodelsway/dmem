"""decision-browser spec, run in Node: what the page keeps open and selected as filters and content change.

The page script runs unchanged against a stand-in document; the steps below read its state and the record's HTML.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from dmem.ui import server
from tests.cli.support import CliCase
from tests.ui.support import client

HARNESS = r"""
const vm = require("vm"), fs = require("fs");
const [app, viewFile, stepsFile] = process.argv.slice(2);
const element = id => ({ id, innerHTML: "", textContent: "", value: "", hidden: false, open: true, dataset: {},
  style: { setProperty() {} }, classList: { toggle() {}, add() {}, remove() {} }, querySelectorAll: () => [],
  querySelector: () => null, addEventListener() {}, setAttribute() {}, focus() {}, scrollIntoView() {} });
const elements = new Map();
const document = { getElementById: id => elements.get(id) || elements.set(id, element(id)).get(id),
  querySelectorAll: () => [], querySelector: () => null, addEventListener() {}, activeElement: { tagName: "BODY" } };
let view = JSON.parse(fs.readFileSync(viewFile, "utf8"));
const context = vm.createContext({ document, console, setTimeout,
  fetch: async () => ({ ok: true, json: async () => view }), matchMedia: () => ({ matches: false }),
  localStorage: { getItem: () => null, setItem() {} }, serve: next => { view = next; } });
vm.runInContext(fs.readFileSync(app, "utf8"), context);
vm.runInContext(fs.readFileSync(stepsFile, "utf8"), context).then(
  out => console.log(JSON.stringify(out)), err => { console.error(err.stack); process.exit(1); });
"""

STEPS = r"""
(async () => {
  const out = {}, titled = t => ROWS.findIndex(r => r.draft.title === t), open = () => $("record").innerHTML;
  await load();
  state.sel = titled("Alpha kept choice"); render();
  out.open = open().includes("Alpha kept choice") && open().includes("data-act");
  state.q = "zzznomatch"; render();
  out.filteredOut = { sel: state.sel, actions: open().includes("data-act"), title: open().includes("Alpha kept choice") };
  state.q = ""; await go("cleanup");
  ROWS.filter(r => r.draft.status === "retracted").forEach(r => state.picked.add(r.key));
  state.project = ROWS[titled("Alpha retracted choice")].project; render();
  out.chosen = chosen(filtered("")).map(r => r.draft.title);
  state.project = ""; await go("browse");
  state.sel = titled("Beta kept choice"); render();
  const gone = ROWS[state.sel].key;
  serve({ ...VIEW, items: VIEW.items.filter(i => i.id !== gone) });
  await load(gone);
  out.afterDelete = { title: open().includes("Beta kept choice"), rows: ROWS.length };
  return out;
})()
"""


@unittest.skipUnless(shutil.which("node"), "needs Node.js to run the page script")
class PageStateTests(CliCase):
    def run_steps(self) -> dict:
        view = client().get("/api/view?status=any").json()
        with tempfile.TemporaryDirectory() as tmp:
            files = {name: Path(tmp) / name for name in ("harness.js", "view.json", "steps.js")}
            files["harness.js"].write_text(HARNESS, encoding="utf-8")
            files["view.json"].write_text(json.dumps(view), encoding="utf-8")
            files["steps.js"].write_text(f"const VIEW = {json.dumps(view)};\n{STEPS}", encoding="utf-8")
            done = subprocess.run(["node", str(files["harness.js"]), str(server.STATIC / "app.js"),
                                   str(files["view.json"]), str(files["steps.js"])],
                                  capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_selection_and_record_follow_filters_and_content(self):
        self.record(self.a, title="Alpha kept choice")
        self.record(self.b, title="Beta kept choice")
        for folder, title in ((self.a, "Alpha retracted choice"), (self.b, "Beta retracted choice")):
            self.json_of("retract", self.record(folder, title=title)["id"], "--cwd", folder)
        out = self.run_steps()
        self.assertTrue(out["open"])
        self.assertEqual(out["filteredOut"], {"sel": None, "actions": False, "title": False})
        self.assertEqual(out["chosen"], ["Alpha retracted choice"])
        self.assertEqual(out["afterDelete"], {"title": False, "rows": 3})


if __name__ == "__main__":
    unittest.main()
